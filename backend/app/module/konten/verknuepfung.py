# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wozu ein Umsatz gehört: Zahlung eines anderen Moduls, Umbuchung oder Umtausch (Fachkonzept
Kap. 4.2, 4.3, 4.5, 5.9, 8; E-68, E-72, E-77).

Ohne Bestätigung ist jeder Umsatz eine Einnahme oder Ausgabe. Gehört er zu einer Buchung eines
anderen Moduls, wird er gegen „Externe Mittel“ gebucht; ist er die eine Seite einer Umbuchung,
gegen „Umbuchungen“. Sind die beiden Konten in verschiedenen Währungen, ist es ein Umtausch, und
jede Seite geht gegen „Umtausch“ in ihrer Währung. Ändert sich das, wird seine Buchung storniert
und neu gebucht. Buchungen anderer Module entstehen nur über deren Schnittstelle, immer in Euro,
und werden hier nie storniert.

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

from sqlalchemy import and_, delete, exists, or_, select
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
from app.kern.geld import EURO
from app.kern.import_ import Richtung, Umsatz
from app.kern.ledger import Buchung, storniere
from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte
from app.kern.wechselkurse import Kursbuch, aelteste_tage, lade_kursbuch
from app.module.konten.buchung import (
    buche_haushalt,
    buche_umbuchung,
    buche_umtausch,
    buche_verknuepft,
)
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
from app.module.konten.kategorien import namen, ohne_kategorie, zugeordnet
from app.module.konten.konten import geprueft_betrag, konto_sichtbar

ABSTAND: Final = timedelta(days=5)
# So viele Umsätze ohne Kategorie sieht die Liste der Vorschläge durch, die jüngsten zuerst.
HOECHSTENS_VORSCHLAEGE: Final = 500
# So viele andere Seiten eines Umtauschs stehen zur Wahl, die ähnlichsten zuerst.
HOECHSTENS_UMTAUSCH: Final = 10
# Vorausgewählt wird ein Umtausch bis zu einem Zwanzigstel Abweichung, also 5 %, gemessen am
# größeren der beiden Werte (Kap. 5.9).
ABWEICHUNG_TEILER: Final = 20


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
class Gebuehr:
    """Gebühr eines Umtauschs in der Währung des Abgangs, in dessen Betrag sie enthalten ist."""

    betrag: Decimal
    kategorie_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class Umtauschdaten:
    """Beide Seiten eines Umtauschs; nur für Personen, die beide Konten sehen."""

    abgang: Decimal
    abgang_waehrung: str
    zugang: Decimal
    zugang_waehrung: str
    gebuehr: Decimal | None
    gebuehr_kategorie: str | None


@dataclass(frozen=True, slots=True)
class Zuordnungsdaten:
    art: Zugehoerigkeit
    verknuepft: tuple[Verknuepft, ...] = ()
    euro_betrag: Decimal | None = None
    """Betrag laut Abrechnung bei einer Zahlung von einem Konto in fremder Währung; positiv."""
    gegenumsatz_id: uuid.UUID | None = None
    gegenkonto_id: uuid.UUID | None = None
    ist_umtausch: bool = False
    umtausch: Umtauschdaten | None = None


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
    """Andere Seite einer möglichen Umbuchung; ``empfohlen``, wenn es nur eine gibt. Hat ihr Konto
    eine andere Währung, ist es ein Umtausch."""

    umsatz_id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    betrag: Decimal
    waehrung: str
    empfohlen: bool


@dataclass(frozen=True, slots=True)
class Vorschlaege:
    umsatz_id: uuid.UUID
    umbuchungen: tuple[Gegenumsatz, ...]
    zahlungen: tuple[Quellenvorschlag, ...]
    ziele: tuple[Quellenziele, ...] = ()


# --- Vorschlagen ------------------------------------------------------------------------------


def _als_kern(bund: Schluesselbund, zeile: UmsatzZeile, euro: Decimal) -> Umsatz:
    """Umsatz für ein anderes Modul; ``euro`` ist sein Betrag in Euro, ohne Vorzeichen."""
    texte = lies_texte(bund, UMSATZ, zeile)

    def text(spalte: str) -> str | None:
        wert = texte[spalte]
        return None if wert is NICHT_LESBAR else wert

    return Umsatz(
        buchungstag=zeile.buchungstag,
        valuta=zeile.valuta,
        betrag=euro,
        richtung=_richtung(zeile),
        gegen_name=text("gegenueber"),
        gegen_iban=text("gegen_iban"),
        verwendungszweck=text("verwendungszweck") or "",
    )


def _richtung(zeile: UmsatzZeile) -> Richtung:
    return Richtung.GUTSCHRIFT if zeile.betrag > 0 else Richtung.BELASTUNG


Kontozeile = tuple[UmsatzZeile, str]
"""Umsatz mit der Währung seines Kontos."""


def _freie(blick: Blick) -> Sequence[Kontozeile]:
    """Gebuchte Umsätze eigener offener Konten ohne Kategorie, Verknüpfung und Umbuchung."""
    return blick.session.execute(
        select(UmsatzZeile, Bankkonto.waehrung)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(Bankkonto.eigentuemer_id == blick.person.benutzer_id, ohne_kategorie())
        .order_by(UmsatzZeile.buchungstag.desc(), UmsatzZeile.id)
        .limit(HOECHSTENS_VORSCHLAEGE)
    ).all()


def _gegenumsaetze(
    blick: Blick, zeilen: Sequence[Kontozeile]
) -> dict[uuid.UUID, tuple[Gegenumsatz, ...]]:
    """Je Umsatz die möglichen anderen Seiten einer Umbuchung, der nächste Tag zuerst (Kap. 8),
    danach die eines Umtauschs, die ähnlichste zuerst (Kap. 5.9, Nummer 13)."""
    if not zeilen:
        return {}
    tage = [z.buchungstag for z, _ in zeilen]
    eigene = Bankkonto.eigentuemer_id == blick.person.benutzer_id
    waehrungen = set(blick.session.scalars(select(Bankkonto.waehrung).where(eigene)))
    gleich = UmsatzZeile.betrag.in_({-z.betrag for z, _ in zeilen})
    # In anderer Währung zählt nur die Richtung; nötig ist das erst mit einer zweiten.
    anders = or_(*(Bankkonto.waehrung != w for w in {w for _, w in zeilen}))
    kandidaten = blick.session.execute(
        select(UmsatzZeile, Bankkonto.waehrung)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(
            eigene,
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            UmsatzZeile.buchungstag.between(min(tage) - ABSTAND, max(tage) + ABSTAND),
            gleich if len(waehrungen) == 1 else or_(gleich, anders),
            ~zugeordnet(),
        )
        .order_by(UmsatzZeile.buchungstag, UmsatzZeile.id)
    ).all()
    kursbuch = _kursbuch(blick, [*zeilen, *kandidaten] if len(waehrungen) > 1 else [])
    return {zeile[0].id: _gegenseiten(zeile, kandidaten, kursbuch) for zeile in zeilen}


def _kursbuch(blick: Blick, zeilen: Iterable[Kontozeile]) -> Kursbuch:
    return lade_kursbuch(
        blick.session,
        blick.person.benutzer_id,
        aelteste_tage((w, z.buchungstag) for z, w in zeilen),
    )


def _gegenseiten(
    zeile: Kontozeile, kandidaten: Sequence[Kontozeile], kursbuch: Kursbuch
) -> tuple[Gegenumsatz, ...]:
    umsatz, waehrung = zeile

    def abstand(k: Kontozeile) -> timedelta:
        return abs(k[0].buchungstag - umsatz.buchungstag)

    def gegenumsatz(k: Kontozeile, *, empfohlen: bool) -> Gegenumsatz:
        z, w = k
        return Gegenumsatz(z.id, z.bankkonto_id, z.buchungstag, z.betrag, w, empfohlen)

    nahe = [
        k
        for k in kandidaten
        if k[0].bankkonto_id != umsatz.bankkonto_id
        and (k[0].betrag > 0) != (umsatz.betrag > 0)
        and abstand(k) <= ABSTAND
    ]
    umbuchungen = sorted(
        (k for k in nahe if k[1] == waehrung and k[0].betrag == -umsatz.betrag), key=abstand
    )
    wert = kursbuch.in_euro(abs(umsatz.betrag), waehrung, umsatz.buchungstag)
    bewertet: list[tuple[bool, Decimal, timedelta, Kontozeile]] = []
    passend: list[Kontozeile] = []
    for k in nahe:
        if k[1] == waehrung:
            continue
        gegenwert = kursbuch.in_euro(abs(k[0].betrag), k[1], k[0].buchungstag)
        if wert is None or gegenwert is None:
            bewertet.append((True, Decimal(0), abstand(k), k))
            continue
        abweichung = abs(wert - gegenwert)
        bewertet.append((False, abweichung, abstand(k), k))
        if abweichung * ABWEICHUNG_TEILER <= max(wert, gegenwert):
            passend.append(k)
    bewertet.sort(key=lambda b: b[:3])
    empfohlen = passend[0] if len(passend) == 1 and not umbuchungen else None
    return (
        *(gegenumsatz(k, empfohlen=len(umbuchungen) == 1) for k in umbuchungen),
        *(gegenumsatz(k, empfohlen=k is empfohlen) for *_, k in bewertet[:HOECHSTENS_UMTAUSCH]),
    )


def _zahlungen(
    blick: Blick, zeilen: Sequence[Kontozeile], euro_betrag: Decimal | None = None
) -> dict[uuid.UUID, tuple[Quellenvorschlag, ...]]:
    """Umsätze in fremder Währung gehen mit ``euro_betrag`` an die Module, sonst mit dem Betrag
    zum Kurs des Buchungstags. Ohne Kurs gibt es für sie keine Vorschläge."""
    kursbuch = _kursbuch(blick, zeilen)
    umsaetze: list[Umsatz] = []
    gefragt: list[UmsatzZeile] = []
    for zeile, waehrung in zeilen:
        euro = kursbuch.in_euro(abs(zeile.betrag), waehrung, zeile.buchungstag)
        if waehrung != EURO and euro_betrag is not None:
            euro = euro_betrag
        if euro:
            umsaetze.append(_als_kern(blick.bund, zeile, euro))
            gefragt.append(zeile)
    ergebnis: dict[uuid.UUID, list[Quellenvorschlag]] = {z.id: [] for z, _ in zeilen}
    for quelle in ZUORDNUNGEN.alle():
        for zeile, vorschlaege in zip(gefragt, quelle.schlage_vor(blick, umsaetze), strict=True):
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


def vorschlaege_fuer(
    blick: Blick, umsatz_id: uuid.UUID, euro_betrag: Decimal | None = None
) -> Vorschlaege:
    """Alle Vorschläge für einen eigenen Umsatz und alles, was von Hand wählbar ist.

    ``euro_betrag`` ist bei einem Konto in fremder Währung der Betrag laut Abrechnung. Damit
    findet das andere Modul auch eine Zahlung, die dort schon erfasst ist.

    Raises:
        EingabeUngueltigError: wenn der Euro-Betrag nicht passt.
        UnbekanntError: wenn der Umsatz nicht auf einem eigenen Konto liegt.
        NichtMoeglichError: wenn er nicht gebucht oder schon zugeordnet ist.
    """
    gefunden = blick.session.execute(
        select(UmsatzZeile, Bankkonto.waehrung)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(UmsatzZeile.id == umsatz_id, Bankkonto.eigentuemer_id == blick.person.benutzer_id)
    ).one_or_none()
    if gefunden is None:
        raise UnbekanntError(str(umsatz_id))
    zeile, waehrung = gefunden
    pruefe_frei(blick.session, zeile)
    if euro_betrag is not None:
        _pruefe_euro_betrag(waehrung, euro_betrag)
    return Vorschlaege(
        umsatz_id=zeile.id,
        umbuchungen=_gegenumsaetze(blick, [gefunden])[zeile.id],
        zahlungen=_zahlungen(blick, [gefunden], euro_betrag)[zeile.id],
        ziele=tuple(
            Quellenziele(q.kennung, q.name, q.ziele(blick, _richtung(zeile)))
            for q in ZUORDNUNGEN.alle()
        ),
    )


def offene_vorschlaege(blick: Blick) -> list[Vorschlaege]:
    """Umsätze ohne Kategorie, für die es einen eindeutigen Vorschlag gibt, der jüngste zuerst.

    Eine Umbuchung oder ein Umtausch steht nur beim Abgang, damit sie nicht zweimal erscheinen.
    """
    zeilen = _freie(blick)
    umbuchungen, zahlungen = _gegenumsaetze(blick, zeilen), _zahlungen(blick, zeilen)
    ergebnis: list[Vorschlaege] = []
    for zeile, _ in zeilen:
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


def _pruefe_euro_betrag(waehrung: str, euro_betrag: Decimal | None) -> None:
    """Raises:
    EingabeUngueltigError: wenn er bei einem Konto in fremder Währung fehlt oder nicht positiv
        ist, oder wenn ihn ein Konto in Euro bekommt.
    """
    if waehrung == EURO:
        if euro_betrag is not None:
            msg = "Das Konto ist in Euro. Ein eigener Betrag in Euro ist hier nicht möglich."
            raise EingabeUngueltigError(msg)
        return
    if euro_betrag is None:
        msg = "Gib den Betrag in Euro an, wie er in der Abrechnung steht."
        raise EingabeUngueltigError(msg)
    if euro_betrag <= 0:
        msg = "Der Betrag in Euro muss größer als null sein."
        raise EingabeUngueltigError(msg)
    geprueft_betrag(euro_betrag)


def verknuepfe_zeile(
    blick: Blick,
    konto: Bankkonto,
    zeile: UmsatzZeile,
    quelle: str,
    teile: Sequence[Teilzuordnung],
    euro_betrag: Decimal | None = None,
) -> None:
    """Umsatz einer oder mehreren Zahlungen eines Moduls zuordnen; ``konto`` ist gesperrt.

    Die Teile stehen in Euro. Bei einem Konto in fremder Währung ergeben sie ``euro_betrag``, den
    Betrag laut Abrechnung; damit bucht das andere Modul, das Bankkonto bucht seinen eigenen
    (Kap. 5.9, Nummer 15).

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
    _pruefe_euro_betrag(konto.waehrung, euro_betrag)
    betrag = abs(zeile.betrag) if euro_betrag is None else euro_betrag
    eintrag = _quelle(quelle)
    if _vergebene(session, [t.buchung_id for t in teile if t.buchung_id is not None]):
        msg = (
            "Eine dieser Zahlungen gehört schon zu einem anderen Umsatz. Löse zuerst dort die "
            "Zuordnung."
        )
        raise NichtMoeglichError(msg)
    try:
        buchungen = uebernimm(blick, eintrag, _als_kern(blick.bund, zeile, betrag), teile)
    except ZielUnbekanntError as fehler:
        raise UnbekanntError(quelle) from fehler
    except ZuordnungUngueltigError as fehler:
        raise EingabeUngueltigError(str(fehler)) from fehler
    _buche_neu(session, zeile, buche_verknuepft(session, konto, zeile.buchungstag, zeile.betrag))
    session.add_all(
        UmsatzVerknuepfung(
            umsatz_id=zeile.id,
            buchung_id=b,
            quelle=quelle,
            ziel=t.ziel,
            euro_betrag=None if euro_betrag is None else t.betrag,
        )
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
    gebuehr: Gebuehr | None = None,
) -> None:
    """Zwei Umsätze eigener Konten als Umbuchung verknüpfen; beide Konten sind gesperrt.

    Bei verschiedenen Währungen ist es ein Umtausch: Gebucht werden beide Beträge der Bank, ein
    Kurs spielt keine Rolle. ``gebuehr`` ist dann im Abgang enthalten.

    Raises:
        NichtMoeglichError: wenn einer nicht gebucht oder schon zugeordnet ist.
        EingabeUngueltigError: wenn sie auf demselben Konto liegen, sich nicht ausgleichen oder
            die Gebühr nicht passt.
    """
    for _, zeile in (eins, zwei):
        pruefe_frei(session, zeile)
    if eins[0].id == zwei[0].id:
        msg = (
            "Beide Umsätze stehen auf demselben Konto. Wähle für eine Umbuchung einen Umsatz "
            "eines anderen Kontos."
        )
        raise EingabeUngueltigError(msg)
    abgang, zugang = (eins, zwei) if eins[1].betrag < 0 else (zwei, eins)
    if eins[0].waehrung != zwei[0].waehrung:
        _tausche(session, abgang, zugang, gebuehr)
        return
    if gebuehr is not None:
        msg = "Eine Gebühr gibt es hier nur, wenn die Konten verschiedene Währungen haben."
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
    session.add(Umbuchung(abgang_id=abgang[1].id, zugang_id=zugang[1].id))
    session.flush()


def _tausche(
    session: Session,
    abgang: tuple[Bankkonto, UmsatzZeile],
    zugang: tuple[Bankkonto, UmsatzZeile],
    gebuehr: Gebuehr | None,
) -> None:
    """Zwei verknüpfte Buchungen, je Währung eine (Kap. 5.9, Nummern 11 und 12)."""
    if abgang[1].betrag > 0 or zugang[1].betrag < 0:
        msg = (
            "Ein Umtausch braucht einen Abgang und einen Zugang. Wähle einen Umsatz in der "
            "anderen Richtung."
        )
        raise EingabeUngueltigError(msg)
    if gebuehr is not None:
        geprueft_betrag(gebuehr.betrag, abgang[0].waehrung)
        if not 0 < gebuehr.betrag < -abgang[1].betrag:
            msg = "Die Gebühr muss größer als null und kleiner als der Abgang sein."
            raise EingabeUngueltigError(msg)
    for (konto, zeile), enthalten in (
        (abgang, Decimal(0) if gebuehr is None else gebuehr.betrag),
        (zugang, Decimal(0)),
    ):
        buchung = buche_umtausch(session, konto, zeile.buchungstag, zeile.betrag, enthalten)
        _buche_neu(session, zeile, buchung)
    session.add(
        Umbuchung(
            abgang_id=abgang[1].id,
            zugang_id=zugang[1].id,
            gebuehr=None if gebuehr is None else gebuehr.betrag,
            gebuehr_kategorie_id=None if gebuehr is None else gebuehr.kategorie_id,
        )
    )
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
    ergebnis = _umbuchungen(blick, ids)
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
    euro: dict[uuid.UUID, Decimal] = {}
    for eintrag, storniert in zeilen:
        quelle = ZUORDNUNGEN.finde(eintrag.quelle)
        richtung = Richtung.GUTSCHRIFT if betraege[eintrag.umsatz_id] > 0 else Richtung.BELASTUNG
        if eintrag.euro_betrag is not None:
            euro[eintrag.umsatz_id] = euro.get(eintrag.umsatz_id, Decimal(0)) + eintrag.euro_betrag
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
        ergebnis[umsatz_id] = Zuordnungsdaten(
            Zugehoerigkeit.VERKNUEPFT, tuple(liste), euro_betrag=euro.get(umsatz_id)
        )
    return ergebnis


def _umbuchungen(blick: Blick, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Zuordnungsdaten]:
    """Umbuchungen und Umtausche; die Beträge beider Seiten nur, wenn die Person beide sieht."""
    session = blick.session
    ab, zu = aliased(UmsatzZeile), aliased(UmsatzZeile)
    ab_konto, zu_konto = aliased(Bankkonto), aliased(Bankkonto)
    sichtbar = select(Bankkonto.id).where(konto_sichtbar(blick.person)).scalar_subquery()
    zeilen = session.execute(
        select(
            Umbuchung,
            ab,
            ab_konto.waehrung,
            zu,
            zu_konto.waehrung,
            and_(ab.bankkonto_id.in_(sichtbar), zu.bankkonto_id.in_(sichtbar)),
        )
        .join(ab, ab.id == Umbuchung.abgang_id)
        .join(ab_konto, ab_konto.id == ab.bankkonto_id)
        .join(zu, zu.id == Umbuchung.zugang_id)
        .join(zu_konto, zu_konto.id == zu.bankkonto_id)
        .where(or_(Umbuchung.abgang_id.in_(ids), Umbuchung.zugang_id.in_(ids)))
    ).all()
    name = namen(
        session, blick.bund, [u.gebuehr_kategorie_id for u, *_ in zeilen if u.gebuehr_kategorie_id]
    )
    ergebnis: dict[uuid.UUID, Zuordnungsdaten] = {}
    for umbuchung, abgang, von, zugang, nach, beide_sichtbar in zeilen:
        umtausch = None
        if von != nach and beide_sichtbar:
            umtausch = Umtauschdaten(
                abgang=abgang.betrag,
                abgang_waehrung=von,
                zugang=zugang.betrag,
                zugang_waehrung=nach,
                gebuehr=umbuchung.gebuehr,
                gebuehr_kategorie=(
                    name.get(umbuchung.gebuehr_kategorie_id)
                    if umbuchung.gebuehr_kategorie_id
                    else None
                ),
            )
        for gegen, umsatz_id in ((zugang, abgang.id), (abgang, zugang.id)):
            ergebnis[umsatz_id] = Zuordnungsdaten(
                Zugehoerigkeit.UMBUCHUNG,
                gegenumsatz_id=gegen.id,
                gegenkonto_id=gegen.bankkonto_id,
                ist_umtausch=von != nach,
                umtausch=umtausch,
            )
    return ergebnis
