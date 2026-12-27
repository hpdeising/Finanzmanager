# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorgänge und Kurse aus CSV- und Excel-Dateien mit frei zuordenbaren Spalten (Fachkonzept
Kap. 8; E-71, E-79).

Die Datei wird nicht gespeichert. Erst eine Vorschau zeigt je Zeile, was daraus würde; übernommen
wird nur, was die Person auswählt. Meldungen nennen Zeile und Spalte, nie den Wert.
"""

import uuid
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import SPEICHER_NACHKOMMASTELLEN, STUECK_NACHKOMMASTELLEN
from app.kern.import_ import (
    Dateiinhalt,
    ImportUngueltigError,
    KodierungError,
    Tabellenzeile,
    lies_tabelle,
    lies_zahl,
    pruefe_schreibweise,
)
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import heute
from app.module.depot.angaben import (
    Kursangaben,
    Vorgangsangaben,
    Wertpapierangaben,
    gepruefte_isin,
)
from app.module.depot.bestand import NULL, Vorgangsart, Wertpapierart
from app.module.depot.db import DepotVorgang, Kursherkunft
from app.module.depot.depots import (
    erfasse_vorgaenge,
    lege_wertpapier_an,
    offenes_depot,
    setze_kurs,
)
from app.module.depot.fehler import EingabeUngueltigError
from app.module.depot.inhalt import Wertpapier, wertpapiere

ZEILEN_HOECHSTENS: Final = 5_000
WERTE_HOECHSTENS: Final = 50
"""So viele verschiedene Werte einer Spalte nennt die Antwort höchstens."""


class Zeilenstand(StrEnum):
    NEU = "neu"
    MOEGLICHE_DUBLETTE = "moegliche_dublette"
    FEHLER = "fehler"


@dataclass(frozen=True, slots=True)
class Dateiformat:
    trennzeichen: str = ";"
    kodierung: str = "utf-8"
    datumsformat: str = "%d.%m.%Y"
    dezimaltrennzeichen: str = ","
    tausendertrennzeichen: str | None = "."
    kopfzeilen_ueberspringen: int = 0

    def __post_init__(self) -> None:
        if self.dezimaltrennzeichen == self.tausendertrennzeichen:
            msg = "Dezimal- und Tausendertrennzeichen sind gleich. Wähle zwei verschiedene."
            raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Vorgangsspalten:
    """Überschrift je Angabe. ``arten`` übersetzt die Werte der Spalte ``art``; Zeilen mit
    anderen Werten bleiben draußen. Ohne Spalte ``art`` sind alle Zeilen ``art_fest``."""

    tag: str
    isin: str
    art: str | None = None
    arten: Mapping[str, Vorgangsart] = field(default_factory=dict[str, Vorgangsart])
    art_fest: Vorgangsart | None = None
    name: str | None = None
    stueck: str | None = None
    betrag: str | None = None
    gebuehr: str | None = None
    steuer: str | None = None
    einstand: str | None = None
    art_neuer_wertpapiere: Wertpapierart = Wertpapierart.SONSTIGES


@dataclass(frozen=True, slots=True)
class Kursspalten:
    """Ohne Spalte ``tag`` gelten alle Kurse für ``tag_fest``."""

    isin: str
    kurs: str
    tag: str | None = None
    tag_fest: date | None = None


@dataclass(frozen=True, slots=True)
class Vorgangszeile:
    nummer: int
    stand: Zeilenstand
    fehler: str | None = None
    isin: str | None = None
    name: str | None = field(default=None, repr=False)
    neues_wertpapier: bool = False
    angaben: Vorgangsangaben | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Kurszeile:
    nummer: int
    stand: Zeilenstand
    fehler: str | None = None
    isin: str | None = None
    name: str | None = field(default=None, repr=False)
    wertpapier_id: uuid.UUID | None = None
    angaben: Kursangaben | None = None


def lies_spalten(
    daten: Dateiinhalt, dateiformat: Dateiformat
) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]], int]:
    """Überschriften, verschiedene Werte je Spalte und Zahl der Zeilen.

    Werte nennt die Antwort nur für Spalten mit höchstens ``WERTE_HOECHSTENS`` verschiedenen;
    aus ihnen wählt die Person die Arten der Vorgänge. Was Excel umgewandelt hat, steht nicht
    darunter.
    """
    spalten, zeilen = _tabelle(daten, dateiformat)
    werte: dict[str, tuple[str, ...]] = {}
    for spalte in spalten:
        gefunden = dict.fromkeys(_text_oder_leer(z, spalte) for z in zeilen)
        gefunden.pop("", None)
        if len(gefunden) <= WERTE_HOECHSTENS:
            werte[spalte] = tuple(gefunden)
    return spalten, werte, len(zeilen)


def _text_oder_leer(zeile: Tabellenzeile, spalte: str) -> str:
    try:
        return zeile.text(spalte)
    except ImportUngueltigError:
        return ""


def _tabelle(
    daten: Dateiinhalt,
    dateiformat: Dateiformat,
    erwartet: Collection[str | None] = (),
    zahlen: Collection[str | None] = (),
) -> tuple[tuple[str, ...], list[Tabellenzeile]]:
    """Raises:
    EingabeUngueltigError: wenn sich die Datei so nicht lesen lässt oder eine Spalte fehlt.
    """
    namen = tuple(spalte for spalte in (*erwartet, *zahlen) if spalte is not None)
    try:
        spalten, zeilen = lies_tabelle(
            daten,
            kodierung=dateiformat.kodierung,
            trennzeichen=dateiformat.trennzeichen,
            kopfzeilen_ueberspringen=dateiformat.kopfzeilen_ueberspringen,
            erwartet=namen,
        )
    except KodierungError as fehler:
        msg = "Die Datei passt nicht zur gewählten Kodierung. Wähle eine andere."
        raise EingabeUngueltigError(msg) from fehler
    except ImportUngueltigError as fehler:
        raise EingabeUngueltigError(str(fehler)) from fehler
    if not zeilen:
        msg = (
            "Die Datei hat keine Zeilen unter den Überschriften. Wähle beim Export einen "
            "längeren Zeitraum."
        )
        raise EingabeUngueltigError(msg)
    if len(zeilen) > ZEILEN_HOECHSTENS:
        msg = f"Die Datei hat mehr als {ZEILEN_HOECHSTENS} Zeilen. Teile sie auf."
        raise EingabeUngueltigError(msg)
    if not set(namen) <= set(spalten):
        msg = "Eine gewählte Spalte steht nicht in der Datei. Wähle die Spalten noch einmal."
        raise EingabeUngueltigError(msg)
    return spalten, pruefe_schreibweise(zeilen, zahlen, dateiformat.dezimaltrennzeichen)


def _wert(zeile: Tabellenzeile, spalte: str | None) -> str:
    return zeile.text(spalte) if spalte else ""


def _tag(zeile: Tabellenzeile, spalte: str | None, dateiformat: Dateiformat) -> date:
    text = zeile.datum(spalte, dateiformat.datumsformat) if spalte else ""
    try:
        return datetime.strptime(text, dateiformat.datumsformat).date()  # noqa: DTZ007
    except ValueError:
        msg = (
            "Der Tag passt nicht zum Datumsformat. Wähle ein anderes Format, oder prüfe die Zeile."
        )
        raise EingabeUngueltigError(msg) from None


def _zahl(
    zeile: Tabellenzeile,
    spalte: str | None,
    dateiformat: Dateiformat,
    stellen: int = SPEICHER_NACHKOMMASTELLEN,
) -> Decimal | None:
    if spalte is None:
        return None
    text = zeile.zahl(spalte, stellen=stellen, dezimaltrennzeichen=dateiformat.dezimaltrennzeichen)
    if not text:
        return None
    try:
        return lies_zahl(
            text,
            dezimaltrennzeichen=dateiformat.dezimaltrennzeichen,
            tausendertrennzeichen=dateiformat.tausendertrennzeichen,
        )
    except ValueError:
        msg = (
            f"Die Zahl in der Spalte „{spalte}“ ist nicht lesbar. Prüfe Dezimal- und "
            "Tausendertrennzeichen."
        )
        raise EingabeUngueltigError(msg) from None


def _ohne_vorzeichen(wert: Decimal | None) -> Decimal | None:
    """Viele Banken schreiben Abgänge mit Minus; die Richtung steht schon in der Art."""
    return None if wert is None else wert.copy_abs()


# --- Vorgänge -----------------------------------------------------------------------------------


def _angaben(
    zeile: Tabellenzeile,
    art: Vorgangsart,
    papier: uuid.UUID,
    spalten: Vorgangsspalten,
    dateiformat: Dateiformat,
) -> Vorgangsangaben:
    """Aus einer Zeile nur, was zur Art gehört (Kap. 5.7)."""

    def zahl(spalte: str | None, stellen: int = SPEICHER_NACHKOMMASTELLEN) -> Decimal | None:
        return _ohne_vorzeichen(_zahl(zeile, spalte, dateiformat, stellen))

    tag = _tag(zeile, spalten.tag, dateiformat)
    bewegt_stueck = art in (
        Vorgangsart.KAUF,
        Vorgangsart.VERKAUF,
        Vorgangsart.EINBUCHUNG,
        Vorgangsart.AUSBUCHUNG,
    )
    mit_betrag = art in (Vorgangsart.KAUF, Vorgangsart.VERKAUF, Vorgangsart.AUSSCHUETTUNG)
    gebuehr = zahl(spalten.gebuehr)
    steuer = zahl(spalten.steuer)
    betrag = zahl(spalten.betrag)
    # Eine reine Gebühr oder Steuer steht oft in der Spalte des Betrags.
    if art is Vorgangsart.GEBUEHR:
        gebuehr = gebuehr or betrag
    if art is Vorgangsart.STEUER:
        steuer = steuer or betrag
    return Vorgangsangaben(
        art,
        tag,
        papier,
        stueck=zahl(spalten.stueck, STUECK_NACHKOMMASTELLEN) if bewegt_stueck else None,
        betrag=betrag if mit_betrag else None,
        gebuehr=gebuehr if mit_betrag or art is Vorgangsart.GEBUEHR else None,
        steuer=steuer if mit_betrag or art is Vorgangsart.STEUER else None,
        einstand=zahl(spalten.einstand) if art is Vorgangsart.EINBUCHUNG else None,
    )


def _schluessel(
    papier: uuid.UUID | None, angaben: DepotVorgang | Vorgangsangaben
) -> tuple[object, ...]:
    """Gleich sind zwei Vorgänge mit gleichem Wertpapier, Tag, Art, Stück und Geld."""
    art = Vorgangsart(angaben.art)
    return (
        papier,
        angaben.tag,
        art,
        angaben.stueck or NULL,
        angaben.betrag or NULL,
        angaben.gebuehr or NULL,
        angaben.steuer or NULL,
    )


def vorschau_vorgaenge(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    dateiformat: Dateiformat,
    spalten: Vorgangsspalten,
) -> tuple[list[Vorgangszeile], int]:
    """Was aus jeder Zeile würde, und wie viele Zeilen wegen ihrer Art draußen bleiben.

    Ein unbekanntes Wertpapier würde angelegt. Eine Zeile, die einem geltenden Vorgang gleicht,
    ist eine mögliche Dublette; verworfen wird sie nicht.

    Raises:
        UnbekanntError, NichtMoeglichError: siehe ``offenes_depot``.
        EingabeUngueltigError: wenn Datei und Zuordnung nicht zusammenpassen.
    """
    depot = offenes_depot(session, person, depot_id)
    _, zeilen = _tabelle(
        daten,
        dateiformat,
        [spalten.tag, spalten.isin, spalten.art, spalten.name],
        [
            spalten.stueck,
            spalten.betrag,
            spalten.gebuehr,
            spalten.steuer,
            spalten.einstand,
        ],
    )
    if (spalten.art is None) == (spalten.art_fest is None):
        msg = "Wähle eine Spalte für die Art oder eine Art für alle Zeilen."
        raise EingabeUngueltigError(msg)
    papiere = {w.isin: w for w in wertpapiere(session, person=person, bund=bund, stichtag=heute())}
    offen = Counter(
        _schluessel(z.wertpapier_id, z)
        for z in session.scalars(
            select(DepotVorgang).where(
                DepotVorgang.depot_id == depot.id, DepotVorgang.storniert_am.is_(None)
            )
        )
    )
    ergebnis: list[Vorgangszeile] = []
    uebergangen = 0
    for zeile in zeilen:
        nummer = zeile.nummer
        isin: str | None = None
        try:
            art = spalten.art_fest or spalten.arten.get(_wert(zeile, spalten.art))
            if art is None:
                uebergangen += 1
                continue
            if art is Vorgangsart.TEILUNG:
                msg = "Eine Teilung erfasst du von Hand."
                raise EingabeUngueltigError(msg)
            isin = gepruefte_isin(_wert(zeile, spalten.isin))
            papier = papiere.get(isin)
            name = papier.anzeige if papier else _wert(zeile, spalten.name)[:300] or isin
            angaben = _angaben(
                zeile, art, papier.id if papier else uuid.UUID(int=0), spalten, dateiformat
            )
        except (EingabeUngueltigError, ImportUngueltigError) as fehler:
            ergebnis.append(Vorgangszeile(nummer, Zeilenstand.FEHLER, str(fehler), isin))
            continue
        schluessel = _schluessel(papier.id if papier else None, angaben)
        gleicht = papier is not None and offen[schluessel] > 0
        if gleicht:
            offen[schluessel] -= 1
        ergebnis.append(
            Vorgangszeile(
                nummer,
                Zeilenstand.MOEGLICHE_DUBLETTE if gleicht else Zeilenstand.NEU,
                isin=isin,
                name=name,
                neues_wertpapier=papier is None,
                angaben=angaben,
            )
        )
    return ergebnis, uebergangen


def uebernimm_vorgaenge(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    dateiformat: Dateiformat,
    spalten: Vorgangsspalten,
    nummern: Collection[int],
) -> int:
    """Die gewählten Zeilen erfassen, alle oder keine; liefert ihre Zahl.

    Steht die neueste Zeile oben, gilt an einem Tag die Reihenfolge von unten nach oben.

    Raises:
        UnbekanntError, NichtMoeglichError, EingabeUngueltigError: siehe ``vorschau_vorgaenge``
            und ``erfasse_vorgaenge``.
    """
    zeilen, _ = vorschau_vorgaenge(
        session,
        person=person,
        bund=bund,
        depot_id=depot_id,
        daten=daten,
        dateiformat=dateiformat,
        spalten=spalten,
    )
    gewaehlt = [z for z in zeilen if z.nummer in nummern]
    if not gewaehlt or len(gewaehlt) != len(set(nummern)):
        msg = "Wähle mindestens eine Zeile; jede gewählte Zeile gehört zur Vorschau."
        raise EingabeUngueltigError(msg)
    papiere = {
        w.isin: w.id for w in wertpapiere(session, person=person, bund=bund, stichtag=heute())
    }
    angaben: list[Vorgangsangaben] = []
    for zeile in gewaehlt:
        if zeile.angaben is None or zeile.isin is None:
            msg = f"Zeile {zeile.nummer}: {zeile.fehler}"
            raise EingabeUngueltigError(msg)
        if zeile.isin not in papiere:
            papiere[zeile.isin] = lege_wertpapier_an(
                session,
                person=person,
                bund=bund,
                angaben=Wertpapierangaben(
                    zeile.isin, zeile.name or zeile.isin, spalten.art_neuer_wertpapiere
                ),
            )
        angaben.append(replace(zeile.angaben, wertpapier_id=papiere[zeile.isin]))
    if angaben[0].tag > angaben[-1].tag:
        angaben.reverse()
    return len(
        erfasse_vorgaenge(session, person=person, bund=bund, depot_id=depot_id, angaben=angaben)
    )


# --- Kurse --------------------------------------------------------------------------------------


def vorschau_kurse(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    daten: Dateiinhalt,
    dateiformat: Dateiformat,
    spalten: Kursspalten,
) -> tuple[list[Kurszeile], int]:
    """Kurse zu eigenen Wertpapieren und die Zahl der Zeilen mit anderen Wertpapieren.

    Raises:
        EingabeUngueltigError: wenn Datei und Zuordnung nicht zusammenpassen.
    """
    _, zeilen = _tabelle(daten, dateiformat, [spalten.isin, spalten.tag], [spalten.kurs])
    if (spalten.tag is None) == (spalten.tag_fest is None):
        msg = "Wähle eine Spalte für den Tag oder einen Tag für alle Kurse."
        raise EingabeUngueltigError(msg)
    papiere = {w.isin: w for w in wertpapiere(session, person=person, bund=bund, stichtag=heute())}
    ergebnis: list[Kurszeile] = []
    uebergangen = 0
    for zeile in zeilen:
        nummer = zeile.nummer
        papier: Wertpapier | None = None
        try:
            papier = papiere.get("".join(_wert(zeile, spalten.isin).split()).upper())
            if papier is None:
                uebergangen += 1
                continue
            kurs = _zahl(zeile, spalten.kurs, dateiformat, STUECK_NACHKOMMASTELLEN)
            if kurs is None:
                msg = "Der Kurs fehlt. Ergänze ihn in der Datei, oder lass die Zeile weg."
                raise EingabeUngueltigError(msg)
            tag = spalten.tag_fest or _tag(zeile, spalten.tag, dateiformat)
            angaben = Kursangaben(tag, kurs)
        except (EingabeUngueltigError, ImportUngueltigError) as fehler:
            ergebnis.append(
                Kurszeile(
                    nummer,
                    Zeilenstand.FEHLER,
                    str(fehler),
                    isin=papier.isin if papier else None,
                    name=papier.anzeige if papier else None,
                )
            )
            continue
        ergebnis.append(
            Kurszeile(
                nummer,
                Zeilenstand.NEU,
                isin=papier.isin,
                name=papier.anzeige,
                wertpapier_id=papier.id,
                angaben=angaben,
            )
        )
    return ergebnis, uebergangen


def uebernimm_kurse(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    daten: Dateiinhalt,
    dateiformat: Dateiformat,
    spalten: Kursspalten,
) -> int:
    """Alle lesbaren Kurse setzen; ein vorhandener desselben Tages wird ersetzt.

    Raises:
        EingabeUngueltigError: siehe ``vorschau_kurse``.
    """
    zeilen, _ = vorschau_kurse(
        session, person=person, bund=bund, daten=daten, dateiformat=dateiformat, spalten=spalten
    )
    anzahl = 0
    for zeile in zeilen:
        if zeile.wertpapier_id is not None and zeile.angaben is not None:
            setze_kurs(
                session,
                person=person,
                wertpapier_id=zeile.wertpapier_id,
                angaben=zeile.angaben,
                herkunft=Kursherkunft.DATEI,
            )
            anzahl += 1
    return anzahl
