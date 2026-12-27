# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wozu ein Umsatz gehört: Zahlung eines anderen Moduls oder Umbuchung (Fachkonzept Kap. 4.2,
4.3, 4.5, 8; E-68, E-72).

Ohne Bestätigung ist jeder Umsatz eine Einnahme oder Ausgabe. Gehört er zu einer Buchung eines
anderen Moduls, wird er gegen „Externe Mittel“ gebucht; ist er die eine Seite einer Umbuchung,
gegen „Umbuchungen“. Ändert sich das, wird seine Buchung storniert und neu gebucht. Buchungen
anderer Module entstehen nur über deren Schnittstelle und werden hier nie storniert.

Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.orm import Session, aliased

from app.kern.austausch import (
    ZUORDNUNGEN,
    Blick,
    Teilzuordnung,
    Ziel,
    ZielUnbekanntError,
    Zielvorschlag,
    Zuordnungsquelle,
    ZuordnungUngueltigError,
    uebernimm,
)
from app.kern.import_ import Richtung, Umsatz
from app.kern.ledger import Buchung, storniere
from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte
from app.module.konten.buchung import buche_haushalt, buche_umbuchung, buche_verknuepft
from app.module.konten.db import (
    UMSATZ,
    Bankkonto,
    Umbuchung,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import ohne_kategorie, zugeordnet

ABSTAND: Final = timedelta(days=5)
# So viele Umsätze ohne Kategorie sieht die Liste der Vorschläge durch, die jüngsten zuerst.
HOECHSTENS_VORSCHLAEGE: Final = 500


class Zugehoerigkeit(StrEnum):
    HAUSHALT = "haushalt"
    UMBUCHUNG = "umbuchung"
    VERKNUEPFT = "verknuepft"


@dataclass(frozen=True, slots=True)
class Verknuepft:
    """Buchung eines anderen Moduls an einem Umsatz.

    ``ziel`` fehlt, wenn die Person es nicht sieht oder es nicht mehr zur Wahl steht.
    ``storniert`` heißt: Die Buchung gibt es im anderen Modul nicht mehr.
    """

    quelle: str
    quelle_name: str
    ziel: str | None
    storniert: bool


@dataclass(frozen=True, slots=True)
class Zuordnungsdaten:
    art: Zugehoerigkeit
    verknuepft: tuple[Verknuepft, ...] = ()
    gegenumsatz_id: uuid.UUID | None = None
    gegenkonto_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Quellenvorschlag:
    quelle: str
    quelle_name: str
    vorschlag: Zielvorschlag


@dataclass(frozen=True, slots=True)
class Quellenziele:
    """Alles, was die Person bei einem Modul von Hand wählen kann."""

    quelle: str
    quelle_name: str
    ziele: tuple[Ziel, ...]


@dataclass(frozen=True, slots=True)
class Gegenumsatz:
    """Andere Seite einer möglichen Umbuchung; ``empfohlen``, wenn es nur eine gibt."""

    umsatz_id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    empfohlen: bool


@dataclass(frozen=True, slots=True)
class Vorschlaege:
    umsatz_id: uuid.UUID
    umbuchungen: tuple[Gegenumsatz, ...]
    zahlungen: tuple[Quellenvorschlag, ...]
    ziele: tuple[Quellenziele, ...] = ()


# --- Vorschlagen ------------------------------------------------------------------------------


def _als_kern(bund: Schluesselbund, zeile: UmsatzZeile) -> Umsatz:
    texte = lies_texte(bund, UMSATZ, zeile)

    def text(spalte: str) -> str | None:
        wert = texte[spalte]
        return None if wert is NICHT_LESBAR else wert

    return Umsatz(
        buchungstag=zeile.buchungstag,
        valuta=zeile.valuta,
        betrag=abs(zeile.betrag),
        richtung=_richtung(zeile),
        gegen_name=text("gegenueber"),
        gegen_iban=text("gegen_iban"),
        verwendungszweck=text("verwendungszweck") or "",
    )


def _richtung(zeile: UmsatzZeile) -> Richtung:
    return Richtung.GUTSCHRIFT if zeile.betrag > 0 else Richtung.BELASTUNG


def _freie(blick: Blick) -> Sequence[UmsatzZeile]:
    """Gebuchte Umsätze eigener offener Konten ohne Kategorie, Verknüpfung und Umbuchung."""
    return blick.session.scalars(
        select(UmsatzZeile)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(Bankkonto.eigentuemer_id == blick.person.benutzer_id, ohne_kategorie())
        .order_by(UmsatzZeile.buchungstag.desc(), UmsatzZeile.id)
        .limit(HOECHSTENS_VORSCHLAEGE)
    ).all()


def _gegenumsaetze(
    blick: Blick, zeilen: Sequence[UmsatzZeile]
) -> dict[uuid.UUID, tuple[Gegenumsatz, ...]]:
    """Je Umsatz die möglichen anderen Seiten einer Umbuchung, der nächste Tag zuerst (Kap. 8)."""
    if not zeilen:
        return {}
    tage = [z.buchungstag for z in zeilen]
    nach_betrag: dict[Decimal, list[UmsatzZeile]] = defaultdict(list)
    for kandidat in blick.session.scalars(
        select(UmsatzZeile)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(
            Bankkonto.eigentuemer_id == blick.person.benutzer_id,
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            UmsatzZeile.buchungstag.between(min(tage) - ABSTAND, max(tage) + ABSTAND),
            UmsatzZeile.betrag.in_({-z.betrag for z in zeilen}),
            ~zugeordnet(),
        )
        .order_by(UmsatzZeile.buchungstag, UmsatzZeile.id)
    ):
        nach_betrag[kandidat.betrag].append(kandidat)
    ergebnis: dict[uuid.UUID, tuple[Gegenumsatz, ...]] = {}
    for zeile in zeilen:
        passend = sorted(
            (
                k
                for k in nach_betrag[-zeile.betrag]
                if k.bankkonto_id != zeile.bankkonto_id
                and abs(k.buchungstag - zeile.buchungstag) <= ABSTAND
            ),
            key=lambda k: abs(k.buchungstag - zeile.buchungstag),
        )
        ergebnis[zeile.id] = tuple(
            Gegenumsatz(k.id, k.bankkonto_id, k.buchungstag, empfohlen=len(passend) == 1)
            for k in passend
        )
    return ergebnis


def _zahlungen(
    blick: Blick, zeilen: Sequence[UmsatzZeile]
) -> dict[uuid.UUID, tuple[Quellenvorschlag, ...]]:
    umsaetze = [_als_kern(blick.bund, z) for z in zeilen]
    ergebnis: dict[uuid.UUID, list[Quellenvorschlag]] = {z.id: [] for z in zeilen}
    for quelle in ZUORDNUNGEN.alle():
        for zeile, vorschlaege in zip(zeilen, quelle.schlage_vor(blick, umsaetze), strict=True):
            ergebnis[zeile.id] += [
                Quellenvorschlag(quelle.kennung, quelle.name, v) for v in vorschlaege
            ]
    vergeben = _vergebene(
        blick.session,
        {v.vorschlag.buchung_id for liste in ergebnis.values() for v in liste} - {None},
    )
    return {
        umsatz_id: tuple(v for v in liste if v.vorschlag.buchung_id not in vergeben)
        for umsatz_id, liste in ergebnis.items()
    }


def _vergebene(session: Session, buchung_ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(UmsatzVerknuepfung.buchung_id).where(
                UmsatzVerknuepfung.buchung_id.in_(list(buchung_ids))
            )
        )
    )


def vorschlaege_fuer(blick: Blick, umsatz_id: uuid.UUID) -> Vorschlaege:
    """Alle Vorschläge für einen eigenen Umsatz und alles, was von Hand wählbar ist.

    Raises:
        UnbekanntError: wenn der Umsatz nicht auf einem eigenen Konto liegt.
        NichtMoeglichError: wenn er nicht gebucht oder schon zugeordnet ist.
    """
    zeile = blick.session.scalar(
        select(UmsatzZeile)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(UmsatzZeile.id == umsatz_id, Bankkonto.eigentuemer_id == blick.person.benutzer_id)
    )
    if zeile is None:
        raise UnbekanntError(str(umsatz_id))
    pruefe_frei(blick.session, zeile)
    return Vorschlaege(
        umsatz_id=zeile.id,
        umbuchungen=_gegenumsaetze(blick, [zeile])[zeile.id],
        zahlungen=_zahlungen(blick, [zeile])[zeile.id],
        ziele=tuple(
            Quellenziele(q.kennung, q.name, q.ziele(blick, _richtung(zeile)))
            for q in ZUORDNUNGEN.alle()
        ),
    )


def offene_vorschlaege(blick: Blick) -> list[Vorschlaege]:
    """Umsätze ohne Kategorie, für die es einen eindeutigen Vorschlag gibt, der jüngste zuerst.

    Eine Umbuchung steht nur bei ihrem Abgang, damit sie nicht zweimal erscheint.
    """
    zeilen = _freie(blick)
    umbuchungen, zahlungen = _gegenumsaetze(blick, zeilen), _zahlungen(blick, zeilen)
    ergebnis: list[Vorschlaege] = []
    for zeile in zeilen:
        gegen = tuple(g for g in umbuchungen[zeile.id] if g.empfohlen and zeile.betrag < 0)
        empfohlen = tuple(v for v in zahlungen[zeile.id] if v.vorschlag.empfohlen)
        if gegen or empfohlen:
            ergebnis.append(Vorschlaege(zeile.id, gegen, empfohlen))
    return ergebnis


# --- Zuordnen und lösen -----------------------------------------------------------------------


def pruefe_frei(session: Session, zeile: UmsatzZeile) -> None:
    """Raises:
    NichtMoeglichError: wenn der Umsatz nicht gebucht oder schon zugeordnet ist.
    """
    if zeile.stand != Umsatzstand.GEBUCHT.value:
        msg = (
            "Dieser Umsatz ist nicht gebucht und lässt sich nicht zuordnen. Ist er vielleicht "
            "doppelt, entscheide zuerst darüber."
        )
        raise NichtMoeglichError(msg)
    if session.scalar(select(exists().where(UmsatzZeile.id == zeile.id, zugeordnet()))):
        msg = "Der Umsatz ist schon zugeordnet. Löse zuerst die Zuordnung."
        raise NichtMoeglichError(msg)


def verknuepfe_zeile(
    blick: Blick, konto: Bankkonto, zeile: UmsatzZeile, quelle: str, teile: Sequence[Teilzuordnung]
) -> None:
    """Umsatz einer oder mehreren Zahlungen eines Moduls zuordnen; ``konto`` ist gesperrt.

    Nennt ein Teil eine schon erfasste Zahlung, wird sie nur verknüpft. Kategorien des Umsatzes
    entfallen, weil er keine Einnahme oder Ausgabe mehr ist.

    Raises:
        UnbekanntError: wenn die Person das Ziel nicht bearbeiten darf.
        NichtMoeglichError: wenn der Umsatz schon zugeordnet ist oder eine Zahlung schon zu einem
            anderen Umsatz gehört.
        EingabeUngueltigError: wenn die Teile nicht zum Umsatz passen.
    """
    session = blick.session
    pruefe_frei(session, zeile)
    eintrag = _quelle(quelle)
    if _vergebene(session, [t.buchung_id for t in teile if t.buchung_id is not None]):
        msg = (
            "Eine dieser Zahlungen gehört schon zu einem anderen Umsatz. Löse zuerst dort die "
            "Zuordnung."
        )
        raise NichtMoeglichError(msg)
    try:
        buchungen = uebernimm(blick, eintrag, _als_kern(blick.bund, zeile), teile)
    except ZielUnbekanntError as fehler:
        raise UnbekanntError(quelle) from fehler
    except ZuordnungUngueltigError as fehler:
        raise EingabeUngueltigError(str(fehler)) from fehler
    _buche_neu(session, zeile, buche_verknuepft(session, konto, zeile.buchungstag, zeile.betrag))
    session.add_all(
        UmsatzVerknuepfung(umsatz_id=zeile.id, buchung_id=b, quelle=quelle, ziel=t.ziel)
        for t, b in zip(teile, buchungen, strict=True)
    )
    session.flush()


def _quelle(kennung: str) -> Zuordnungsquelle:
    eintrag = ZUORDNUNGEN.finde(kennung)
    if eintrag is None:
        raise UnbekanntError(kennung)
    return eintrag


def _buche_neu(session: Session, zeile: UmsatzZeile, neu: Buchung) -> None:
    """Bisherige Buchung des Umsatzes stornieren und durch ``neu`` ersetzen (Kap. 4.3)."""
    if zeile.buchung_id is not None:
        storniere(session, buchung_id=zeile.buchung_id)
    zeile.buchung_id = neu.id
    session.execute(delete(UmsatzKategorie).where(UmsatzKategorie.umsatz_id == zeile.id))


def verbinde(
    session: Session,
    eins: tuple[Bankkonto, UmsatzZeile],
    zwei: tuple[Bankkonto, UmsatzZeile],
) -> None:
    """Zwei Umsätze eigener Konten als Umbuchung verknüpfen; beide Konten sind gesperrt.

    Raises:
        NichtMoeglichError: wenn einer nicht gebucht oder schon zugeordnet ist.
        EingabeUngueltigError: wenn sie auf demselben Konto liegen oder sich nicht ausgleichen.
    """
    for _, zeile in (eins, zwei):
        pruefe_frei(session, zeile)
    if eins[0].id == zwei[0].id:
        msg = (
            "Beide Umsätze stehen auf demselben Konto. Wähle für eine Umbuchung einen Umsatz "
            "eines anderen Kontos."
        )
        raise EingabeUngueltigError(msg)
    if eins[1].betrag != -zwei[1].betrag:
        msg = (
            "Die beiden Umsätze gleichen sich nicht aus. Wähle für eine Umbuchung einen Umsatz "
            "mit dem gleichen Betrag in der anderen Richtung."
        )
        raise EingabeUngueltigError(msg)
    for konto, zeile in (eins, zwei):
        buchung = buche_umbuchung(session, konto, zeile.buchungstag, zeile.betrag)
        _buche_neu(session, zeile, buchung)
    abgang, zugang = (eins, zwei) if eins[1].betrag < 0 else (zwei, eins)
    session.add(Umbuchung(abgang_id=abgang[1].id, zugang_id=zugang[1].id))
    session.flush()


def loese_zeile(session: Session, zeile: UmsatzZeile, *, neu_buchen: bool) -> bool:
    """Verknüpfung oder Umbuchung eines Umsatzes entfernen; ``False``, wenn er keine hat.

    Danach ist er wieder Einnahme oder Ausgabe; ohne ``neu_buchen`` bleibt seine Buchung, weil
    der Aufrufer sie storniert. Der andere Umsatz einer Umbuchung wird immer neu gebucht. Eine
    Zahlung im anderen Modul bleibt, wie sie ist.
    """
    betroffen = [zeile] if neu_buchen else []
    umbuchung = session.scalar(
        select(Umbuchung).where(
            or_(Umbuchung.abgang_id == zeile.id, Umbuchung.zugang_id == zeile.id)
        )
    )
    if umbuchung is not None:
        gegen_id = umbuchung.zugang_id if umbuchung.abgang_id == zeile.id else umbuchung.abgang_id
        betroffen.append(session.get_one(UmsatzZeile, gegen_id))
        session.delete(umbuchung)
    else:
        verknuepft = session.scalars(
            select(UmsatzVerknuepfung).where(UmsatzVerknuepfung.umsatz_id == zeile.id)
        ).all()
        if not verknuepft:
            return False
        for eintrag in verknuepft:
            session.delete(eintrag)
    session.flush()
    for z in betroffen:
        konto = session.get_one(Bankkonto, z.bankkonto_id)
        _buche_neu(session, z, buche_haushalt(session, konto, z.buchungstag, z.betrag))
    session.flush()
    return True


# --- Lesen ------------------------------------------------------------------------------------


def zuordnungen(
    blick: Blick, umsaetze: Collection[tuple[uuid.UUID, Decimal]]
) -> dict[uuid.UUID, Zuordnungsdaten]:
    """Verknüpfungen und Umbuchungen der genannten Umsätze (ID, Betrag); wer fehlt, hat keine."""
    session = blick.session
    ids = [umsatz_id for umsatz_id, _ in umsaetze]
    ergebnis: dict[uuid.UUID, Zuordnungsdaten] = {}
    gegen = aliased(UmsatzZeile)
    for eigen, andere in (
        (Umbuchung.abgang_id, Umbuchung.zugang_id),
        (Umbuchung.zugang_id, Umbuchung.abgang_id),
    ):
        for umsatz_id, gegen_id, konto_id in session.execute(
            select(eigen, gegen.id, gegen.bankkonto_id)
            .join(gegen, gegen.id == andere)
            .where(eigen.in_(ids))
        ):
            ergebnis[umsatz_id] = Zuordnungsdaten(
                Zugehoerigkeit.UMBUCHUNG, gegenumsatz_id=gegen_id, gegenkonto_id=konto_id
            )
    storno = aliased(Buchung)
    zeilen = session.execute(
        select(
            UmsatzVerknuepfung,
            exists().where(storno.storno_von == UmsatzVerknuepfung.buchung_id),
        )
        .where(UmsatzVerknuepfung.umsatz_id.in_(ids))
        .order_by(UmsatzVerknuepfung.umsatz_id, UmsatzVerknuepfung.buchung_id)
    ).all()
    if not zeilen:
        return ergebnis
    betraege = dict(umsaetze)
    bezeichnungen: dict[tuple[str, Richtung], Mapping[str, str]] = {}
    je_umsatz: dict[uuid.UUID, list[Verknuepft]] = defaultdict(list)
    for eintrag, storniert in zeilen:
        quelle = ZUORDNUNGEN.finde(eintrag.quelle)
        richtung = Richtung.GUTSCHRIFT if betraege[eintrag.umsatz_id] > 0 else Richtung.BELASTUNG
        if (eintrag.quelle, richtung) not in bezeichnungen:
            bezeichnungen[eintrag.quelle, richtung] = (
                {} if quelle is None else quelle.bezeichnungen(blick, richtung)
            )
        je_umsatz[eintrag.umsatz_id].append(
            Verknuepft(
                quelle=eintrag.quelle,
                quelle_name=eintrag.quelle if quelle is None else quelle.name,
                ziel=bezeichnungen[eintrag.quelle, richtung].get(eintrag.ziel),
                storniert=storniert,
            )
        )
    for umsatz_id, liste in je_umsatz.items():
        ergebnis[umsatz_id] = Zuordnungsdaten(Zugehoerigkeit.VERKNUEPFT, tuple(liste))
    return ergebnis
