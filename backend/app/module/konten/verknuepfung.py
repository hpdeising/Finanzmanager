# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wozu ein Umsatz gehört: Zahlung eines anderen Moduls, Umbuchung oder Umtausch (Fachkonzept
Kap. 4.2, 4.3, 4.5, 5.9, 8; E-68, E-72, E-77).

Ohne Bestätigung ist jeder Umsatz eine Einnahme oder Ausgabe. Gehört er zu einer Buchung eines
anderen Moduls, wird er gegen „Externe Mittel“ gebucht; ist er die eine Seite einer Umbuchung,
gegen „Umbuchungen“. Ging er auf ein Konto, das nicht im Programm steht, ist er eine Umschichtung
(Kap. 5.10, E-78). Sind die beiden Konten in verschiedenen Währungen, ist es ein Umtausch, und
jede Seite geht gegen „Umtausch“ in ihrer Währung. Ändert sich das, wird seine Buchung storniert
und neu gebucht. Buchungen anderer Module entstehen nur über deren Schnittstelle, immer in Euro,
und werden hier nie storniert.

Alle Funktionen schreiben ohne Commit.
"""

import uuid
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import ColumnElement, and_, case, exists, or_, select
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
from app.kern.ledger import Buchung
from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte
from app.kern.wechselkurse import Kursbuch, aelteste_tage, lade_kursbuch
from app.module.konten.buchung import Weise
from app.module.konten.db import (
    UMSATZ,
    Bankkonto,
    Gegenseite,
    Kontotyp,
    Umbuchung,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import namen, ohne_kategorie, zugeordnet
from app.module.konten.konten import geprueft_betrag, konto_sichtbar
from app.module.konten.zeilen import Buchungsauftrag, buche_zeilen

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
    UMSCHICHTUNG = "umschichtung"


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
    wieder_umschichtung: bool = False
    """Gelöst wird eine Seite dieser Umbuchung wieder Umschichtung mit Ziel (E-80)."""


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
    passt: bool
    """Gleicher Betrag, oder ein Umtausch mit höchstens 5 % Abweichung oder ohne Kurs."""
    mit_ziel: bool = False
    """Eine Umschichtung, zu deren Ziel dieser Umsatz gehört (Kap. 5.10, E-80)."""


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


@dataclass(frozen=True, slots=True)
class Kontozeile:
    """Umsatz mit seinem Konto, wie die Bank es führt, und bei einer Umschichtung deren Ziel."""

    umsatz: UmsatzZeile
    waehrung: str
    konto_id: uuid.UUID
    """Bei einem Topf das Konto darüber."""
    ziel: uuid.UUID | None

    def kann_zu(self, andere: "Kontozeile") -> bool:
        """Eine Umschichtung mit Ziel passt nur zu einem Umsatz dieses Ziels (Kap. 5.10,
        Nummer 23)."""
        return self.ziel in (None, andere.konto_id) and andere.ziel in (None, self.konto_id)


def _kontozeilen(
    session: Session, *bedingungen: ColumnElement[bool], juengste: int | None = None
) -> list[Kontozeile]:
    """Umsätze, der älteste zuerst; mit ``juengste`` nur so viele, der jüngste zuerst."""
    tag = UmsatzZeile.buchungstag
    return [
        Kontozeile(*zeile)
        for zeile in session.execute(
            select(
                UmsatzZeile,
                Bankkonto.waehrung,
                case((Bankkonto.topf, Bankkonto.hauptkonto_id), else_=Bankkonto.id),
                case((UmsatzZeile.umgeschichtet, Gegenseite.bankkonto_id)),
            )
            .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
            .outerjoin(Gegenseite, Gegenseite.id == UmsatzZeile.gegenseite_id)
            .where(*bedingungen)
            .order_by(tag if juengste is None else tag.desc(), UmsatzZeile.id)
            .limit(juengste)
        )
    ]


def _mit_ziel() -> ColumnElement[bool]:
    """Bedingung mit ``Gegenseite``: Umschichtung, die ein eigenes Konto als Ziel nennt."""
    return and_(UmsatzZeile.umgeschichtet, Gegenseite.bankkonto_id.is_not(None))


def _paarweise() -> ColumnElement[bool]:
    """Ein Konto, dessen Umsätze einzeln zu denen anderer Konten passen. Beim Geldmarktfonds bündelt
    die Bank mehrere Bewegungen zu einer Order (Kap. 5.11, E-84)."""
    return Bankkonto.art != Kontotyp.GELDMARKTFONDS.value


def _freie(blick: Blick) -> list[Kontozeile]:
    """Gebuchte Umsätze eigener offener Konten ohne Kategorie, Verknüpfung und Umbuchung, dazu
    Umschichtungen, deren Ziel schon Umsätze hat."""
    eigene = Bankkonto.eigentuemer_id == blick.person.benutzer_id
    freie = _kontozeilen(blick.session, eigene, ohne_kategorie(), juengste=HOECHSTENS_VORSCHLAEGE)
    # Zuerst die Ziele, dann ihre Umschichtungen: Beides in einer Abfrage prüfte jede Umschichtung
    # gegen jeden Umsatz, solange die Statistik der Datenbank nach einem großen Auszug veraltet ist.
    darin, topf = aliased(UmsatzZeile), aliased(Bankkonto)
    ziele = blick.session.scalars(
        select(Bankkonto.id).where(
            eigene,
            _paarweise(),
            exists().where(Gegenseite.bankkonto_id == Bankkonto.id),
            exists()
            .where(darin.stand == Umsatzstand.GEBUCHT.value, topf.id == darin.bankkonto_id)
            .where(
                or_(topf.id == Bankkonto.id, and_(topf.topf, topf.hauptkonto_id == Bankkonto.id))
            ),
        )
    ).all()
    if not ziele:
        return freie
    mit_ziel = _kontozeilen(
        blick.session,
        eigene,
        _mit_ziel(),
        Gegenseite.bankkonto_id.in_(ziele),
        juengste=HOECHSTENS_VORSCHLAEGE,
    )
    return sorted(
        [*freie, *mit_ziel], key=lambda k: (-k.umsatz.buchungstag.toordinal(), k.umsatz.id)
    )


def _gegenumsaetze(
    blick: Blick, zeilen: Sequence[Kontozeile]
) -> dict[uuid.UUID, tuple[Gegenumsatz, ...]]:
    """Je Umsatz die möglichen anderen Seiten einer Umbuchung, der nächste Tag zuerst (Kap. 8),
    danach die eines Umtauschs, die ähnlichste zuerst (Kap. 5.9, Nummer 13)."""
    fonds = set(
        blick.session.scalars(
            select(Bankkonto.id).where(
                ~_paarweise(), Bankkonto.id.in_({z.konto_id for z in zeilen})
            )
        )
    )
    alle, zeilen = zeilen, [z for z in zeilen if z.konto_id not in fonds]
    ohne: dict[uuid.UUID, tuple[Gegenumsatz, ...]] = {z.umsatz.id: () for z in alle}
    if not zeilen:
        return ohne
    tage = [z.umsatz.buchungstag for z in zeilen]
    eigene = Bankkonto.eigentuemer_id == blick.person.benutzer_id
    waehrungen = set(blick.session.scalars(select(Bankkonto.waehrung).where(eigene)))
    gleich = UmsatzZeile.betrag.in_({-z.umsatz.betrag for z in zeilen})
    # In anderer Währung zählt nur die Richtung; nötig ist das erst mit einer zweiten.
    anders = or_(*(Bankkonto.waehrung != w for w in {z.waehrung for z in zeilen}))
    kandidaten = _kontozeilen(
        blick.session,
        eigene,
        _paarweise(),
        UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        UmsatzZeile.buchungstag.between(min(tage) - ABSTAND, max(tage) + ABSTAND),
        gleich if len(waehrungen) == 1 else or_(gleich, anders),
        or_(~zugeordnet(), _mit_ziel()),
    )
    kursbuch = _kursbuch(blick, [*zeilen, *kandidaten] if len(waehrungen) > 1 else [])
    return ohne | {z.umsatz.id: _gegenseiten(z, kandidaten, kursbuch) for z in zeilen}


def _kursbuch(blick: Blick, zeilen: Iterable[Kontozeile]) -> Kursbuch:
    return lade_kursbuch(
        blick.session,
        blick.person.benutzer_id,
        aelteste_tage((z.waehrung, z.umsatz.buchungstag) for z in zeilen),
    )


def _gegenseiten(
    zeile: Kontozeile, kandidaten: Sequence[Kontozeile], kursbuch: Kursbuch
) -> tuple[Gegenumsatz, ...]:
    umsatz, waehrung = zeile.umsatz, zeile.waehrung

    def abstand(k: Kontozeile) -> timedelta:
        return abs(k.umsatz.buchungstag - umsatz.buchungstag)

    def gegenumsatz(k: Kontozeile, *, empfohlen: bool, passt: bool) -> Gegenumsatz:
        z = k.umsatz
        return Gegenumsatz(
            z.id,
            z.bankkonto_id,
            z.buchungstag,
            z.betrag,
            k.waehrung,
            empfohlen,
            passt,
            k.ziel is not None,
        )

    def tag(k: Kontozeile) -> date:
        return k.umsatz.buchungstag

    von = bisect_left(kandidaten, umsatz.buchungstag - ABSTAND, key=tag)
    bis = bisect_right(kandidaten, umsatz.buchungstag + ABSTAND, key=tag)
    nahe = [
        k
        for k in kandidaten[von:bis]
        if k.umsatz.bankkonto_id != umsatz.bankkonto_id
        and (k.umsatz.betrag > 0) != (umsatz.betrag > 0)
        and zeile.kann_zu(k)
    ]
    umbuchungen = sorted(
        (k for k in nahe if k.waehrung == waehrung and k.umsatz.betrag == -umsatz.betrag),
        key=abstand,
    )
    wert = kursbuch.in_euro(abs(umsatz.betrag), waehrung, umsatz.buchungstag)
    bewertet: list[tuple[bool, Decimal, timedelta, Kontozeile]] = []
    passend: list[Kontozeile] = []
    for k in nahe:
        if k.waehrung == waehrung:
            continue
        gegenwert = kursbuch.in_euro(abs(k.umsatz.betrag), k.waehrung, k.umsatz.buchungstag)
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
        *(gegenumsatz(k, empfohlen=len(umbuchungen) == 1, passt=True) for k in umbuchungen),
        *(
            gegenumsatz(k, empfohlen=k is empfohlen, passt=ohne_kurs or k in passend)
            for ohne_kurs, _, _, k in bewertet[:HOECHSTENS_UMTAUSCH]
        ),
    )


def _zahlungen(
    blick: Blick, zeilen: Sequence[Kontozeile], euro_betrag: Decimal | None = None
) -> dict[uuid.UUID, tuple[Quellenvorschlag, ...]]:
    """Umsätze in fremder Währung gehen mit ``euro_betrag`` an die Module, sonst mit dem Betrag
    zum Kurs des Buchungstags. Ohne Kurs gibt es für sie keine Vorschläge."""
    kursbuch = _kursbuch(blick, zeilen)
    umsaetze: list[Umsatz] = []
    gefragt: list[UmsatzZeile] = []
    for zeile, waehrung in ((z.umsatz, z.waehrung) for z in zeilen):
        euro = kursbuch.in_euro(abs(zeile.betrag), waehrung, zeile.buchungstag)
        if waehrung != EURO and euro_betrag is not None:
            euro = euro_betrag
        if euro:
            umsaetze.append(_als_kern(blick.bund, zeile, euro))
            gefragt.append(zeile)
    ergebnis: dict[uuid.UUID, list[Quellenvorschlag]] = {z.umsatz.id: [] for z in zeilen}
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
    gefunden = _kontozeilen(
        blick.session,
        UmsatzZeile.id == umsatz_id,
        Bankkonto.eigentuemer_id == blick.person.benutzer_id,
    )
    if not gefunden:
        raise UnbekanntError(str(umsatz_id))
    zeile, waehrung = gefunden[0].umsatz, gefunden[0].waehrung
    pruefe_frei(blick.session, zeile)
    if euro_betrag is not None:
        _pruefe_euro_betrag(waehrung, euro_betrag)
    return Vorschlaege(
        umsatz_id=zeile.id,
        umbuchungen=_gegenumsaetze(blick, gefunden)[zeile.id],
        zahlungen=_zahlungen(blick, gefunden, euro_betrag)[zeile.id],
        ziele=tuple(
            Quellenziele(q.kennung, q.name, q.ziele(blick, _richtung(zeile)))
            for q in ZUORDNUNGEN.alle()
        ),
    )


def offene_vorschlaege(blick: Blick) -> list[Vorschlaege]:
    """Umsätze ohne Kategorie, für die es einen eindeutigen Vorschlag gibt, der jüngste zuerst.

    Eine Umbuchung oder ein Umtausch steht nur beim Abgang, damit sie nicht zweimal erscheinen.
    Bei einer Umschichtung mit Ziel stehen sie immer dort, auch wenn mehrere infrage kommen
    (Kap. 5.10, Nummer 23).
    """
    zeilen = _freie(blick)
    umbuchungen = _gegenumsaetze(blick, zeilen)
    zahlungen = _zahlungen(blick, [z for z in zeilen if z.ziel is None])
    ergebnis: list[Vorschlaege] = []
    for zeile, ziel in ((z.umsatz, z.ziel) for z in zeilen):
        if ziel is not None:
            gegen = tuple(
                g for g in umbuchungen[zeile.id] if g.passt and (not g.mit_ziel or zeile.betrag < 0)
            )
            if gegen:
                ergebnis.append(Vorschlaege(zeile.id, gegen, ()))
            continue
        gegen = tuple(
            g for g in umbuchungen[zeile.id] if g.empfohlen and zeile.betrag < 0 and not g.mit_ziel
        )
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
    buche_zeilen(session, [Buchungsauftrag(konto, zeile, Weise.VERKNUEPFT)])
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
    for (_, zeile), (gegenkonto, _) in ((eins, zwei), (zwei, eins)):
        if not _geht_zu(session, zeile, gegenkonto):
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
    buche_zeilen(session, [Buchungsauftrag(*seite, Weise.UMBUCHUNG) for seite in (eins, zwei)])
    session.add(Umbuchung(abgang_id=abgang[1].id, zugang_id=zugang[1].id))
    session.flush()


def _geht_zu(session: Session, zeile: UmsatzZeile, konto: Bankkonto) -> bool:
    """Umschichtung, deren Ziel dieses Konto oder das Konto dieses Topfs ist (E-80)."""
    if not zeile.umgeschichtet or zeile.gegenseite_id is None:
        return False
    ziel = session.get_one(Gegenseite, zeile.gegenseite_id).bankkonto_id
    return ziel is not None and ziel == (konto.hauptkonto_id if konto.topf else konto.id)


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
    enthalten = None if gebuehr is None else gebuehr.betrag
    buche_zeilen(
        session,
        [
            Buchungsauftrag(*abgang, Weise.UMTAUSCH, enthalten),
            Buchungsauftrag(*zugang, Weise.UMTAUSCH),
        ],
    )
    session.add(
        Umbuchung(
            abgang_id=abgang[1].id,
            zugang_id=zugang[1].id,
            gebuehr=None if gebuehr is None else gebuehr.betrag,
            gebuehr_kategorie_id=None if gebuehr is None else gebuehr.kategorie_id,
        )
    )
    session.flush()


# --- Lesen ------------------------------------------------------------------------------------


def zuordnungen(
    blick: Blick, umsaetze: Collection[tuple[uuid.UUID, Decimal]]
) -> dict[uuid.UUID, Zuordnungsdaten]:
    """Verknüpfungen, Umbuchungen und Umschichtungen der genannten Umsätze (ID, Betrag); wer fehlt,
    hat keine."""
    session = blick.session
    ids = [umsatz_id for umsatz_id, _ in umsaetze]
    ergebnis = _umbuchungen(blick, ids)
    # Das Ziel einer Umschichtung nur, wenn die Person dieses Konto sieht (E-80).
    for umsatz_id, ziel in session.execute(
        select(UmsatzZeile.id, Bankkonto.id)
        .outerjoin(Gegenseite, Gegenseite.id == UmsatzZeile.gegenseite_id)
        .outerjoin(
            Bankkonto,
            and_(Bankkonto.id == Gegenseite.bankkonto_id, konto_sichtbar(blick.person)),
        )
        .where(UmsatzZeile.id.in_(ids), UmsatzZeile.umgeschichtet.is_(True))
    ):
        ergebnis[umsatz_id] = Zuordnungsdaten(Zugehoerigkeit.UMSCHICHTUNG, gegenkonto_id=ziel)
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
                wieder_umschichtung=not (abgang.gegenseite_id is zugang.gegenseite_id is None),
            )
    return ergebnis
