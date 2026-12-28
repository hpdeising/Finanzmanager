# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschau und Übernahme eines Auszugs mit Vorlage (Fachkonzept Kap. 5.7, E-74).

Die Datei wird nicht gespeichert. Übernommen wird, was die Person auswählt, alles oder nichts.
Keine Meldung nennt einen Wert aus der Datei.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import EURO
from app.kern.import_ import Dateiinhalt, Fehlerzeile, baue_merkmale
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import heute
from app.module.depot.auszug import VORLAGEN
from app.module.depot.auszug.kuerzel import zuordnungen
from app.module.depot.auszug.vorlage import Auszugszeile
from app.module.depot.bestand import (
    NULL,
    BestandUeberschrittenError,
    Vorgang,
    Vorgangsart,
    rechne_bestand,
)
from app.module.depot.buchung import geldfluss
from app.module.depot.db import Auszugsvorlage, DepotVorgang
from app.module.depot.depots import erfasse_vorgaenge, offenes_depot
from app.module.depot.fehler import EingabeUngueltigError, NichtMoeglichError
from app.module.depot.inhalt import Wertpapier, als_vorgang, merkmal_von, wertpapiere
from app.module.depot.merkmal import Platz, ordne, zeitpunkt


class Auszugsstand(StrEnum):
    NEU = "neu"
    MOEGLICHE_DUBLETTE = "moegliche_dublette"
    VORHANDEN = "vorhanden"
    """Schon übernommen, auch wenn der Vorgang danach storniert wurde."""
    OHNE_WERTPAPIER = "ohne_wertpapier"


@dataclass(frozen=True, slots=True)
class Auswahl:
    """Eine Zeile, die übernommen werden soll."""

    nummer: int
    ohne_gebuehr: bool = False
    """Die vermutete Gebühr weglassen; der Gesamtbetrag ist dann der Betrag."""
    nochmal: bool = False
    """Bewusst übernehmen, obwohl die Zeile schon übernommen wurde."""


@dataclass(frozen=True, slots=True)
class Vorschauzeile:
    zeile: Auszugszeile
    stand: Auszugsstand
    wertpapier_id: uuid.UUID | None
    merkmal: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Kuerzelstand:
    kuerzel: str = field(repr=False)
    wertpapier_id: uuid.UUID | None
    zeilen: int
    waehrungen: tuple[str, ...]
    """In denen seine Zeilen stehen (E-81)."""


@dataclass(frozen=True, slots=True)
class Bestandsvergleich:
    """Stückzahl eines Wertpapiers vor und nach dem Import."""

    wertpapier: Wertpapier
    vorher: Decimal = field(repr=False)
    nachher: Decimal | None = field(repr=False)
    """Fehlt, wenn an einem Tag mehr hinausginge, als da ist."""
    ueberschritten_am: date | None


@dataclass(frozen=True, slots=True)
class Vorschau:
    zeilen: tuple[Vorschauzeile, ...]
    fehler: tuple[Fehlerzeile, ...]
    ein_auszahlungen: int
    unbekannt: Mapping[str, int]
    kuerzel: tuple[Kuerzelstand, ...]
    bestand: tuple[Bestandsvergleich, ...]
    """Mit allen neuen Zeilen."""


@dataclass(frozen=True, slots=True)
class _Lage:
    vorschau: Vorschau
    geltend: tuple[DepotVorgang, ...]
    merkmale: Mapping[uuid.UUID, str]
    papiere: tuple[Wertpapier, ...]


def erkenne(daten: Dateiinhalt) -> Auszugsvorlage | None:
    """Vorlage, deren Kopfzeile die Datei hat."""
    return next((name for name, vorlage in VORLAGEN.items() if vorlage.passt(daten)), None)


def vorgaenge_der_datei(
    daten: Dateiinhalt, vorlage: Auszugsvorlage, kuerzel: str
) -> tuple[Vorgang, ...]:
    """Was die lesbaren Zeilen zu einem Kürzel ergäben, in ihrer Reihenfolge und in Euro (E-81).

    Raises:
        ImportUngueltigError: wenn die Datei nicht zur Vorlage passt.
    """
    zeilen, _ = _pruefe_zeilen(
        z for z in VORLAGEN[vorlage].lies(daten).zeilen if z.kuerzel == kuerzel
    )
    return tuple(
        Vorgang(
            uuid.uuid4(),
            z.art,
            z.tag,
            laufnummer,
            stueck=z.stueck or NULL,
            betrag=z.betrag,
            gebuehr=z.gebuehr,
        )
        for laufnummer, z in enumerate(zeilen, start=1)
    )


def _dublettenschluessel(
    papier: uuid.UUID | None, tag: date, art: Vorgangsart, stueck: Decimal | None, fluss: Decimal
) -> tuple[object, ...]:
    """Was der Vorgang auf dem Konto bewegt, zählt; eine Gebühr kann anders aufgeteilt sein."""
    return papier, tag, art, stueck or NULL, fluss


def _pruefe_zeilen(
    zeilen: Iterable[Auszugszeile],
) -> tuple[list[Auszugszeile], list[Fehlerzeile]]:
    """Was sich nicht speichern ließe, etwa ein Betrag mit zu vielen Stellen, ist ein Fehler."""
    gut: list[Auszugszeile] = []
    fehler: list[Fehlerzeile] = []
    for zeile in zeilen:
        try:
            zeile.angaben(uuid.UUID(int=0))
        except EingabeUngueltigError as grund:
            fehler.append(Fehlerzeile(zeile.nummer, str(grund)))
        else:
            gut.append(zeile)
    return gut, fehler


def _lies(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    vorlage: Auszugsvorlage,
) -> _Lage:
    depot = offenes_depot(session, person, depot_id)
    auszug = VORLAGEN[vorlage].lies(daten)
    gelesen, zusatz = _pruefe_zeilen(auszug.zeilen)
    zugeordnet = zuordnungen(session, person=person, bund=bund, vorlage=vorlage)
    vorgaenge = session.scalars(select(DepotVorgang).where(DepotVorgang.depot_id == depot.id)).all()
    merkmale = {v.id: m for v in vorgaenge if (m := merkmal_von(bund, v)) is not None}
    bekannt = set(merkmale.values())
    geltend = tuple(v for v in vorgaenge if v.storniert_am is None)
    offen = Counter(
        _dublettenschluessel(
            v.wertpapier_id,
            v.tag,
            Vorgangsart(v.art),
            v.stueck,
            geldfluss(Vorgangsart(v.art), v.betrag or NULL, v.gebuehr, v.steuer),
        )
        for v in geltend
        if v.id not in merkmale
    )
    zeilen: list[Vorschauzeile] = []
    for zeile, merkmal in zip(
        gelesen, baue_merkmale(vorlage.value, (z.merkmal for z in gelesen)), strict=True
    ):
        papier = zugeordnet.get(zeile.kuerzel)
        schluessel = _dublettenschluessel(
            papier,
            zeile.tag,
            zeile.art,
            zeile.stueck,
            geldfluss(zeile.art, zeile.gesamt, NULL, NULL),
        )
        if merkmal in bekannt:
            stand = Auszugsstand.VORHANDEN
        elif papier is None:
            stand = Auszugsstand.OHNE_WERTPAPIER
        elif offen[schluessel] > 0:
            offen[schluessel] -= 1
            stand = Auszugsstand.MOEGLICHE_DUBLETTE
        else:
            stand = Auszugsstand.NEU
        zeilen.append(Vorschauzeile(zeile, stand, papier, merkmal))
    je_kuerzel: defaultdict[str, list[str]] = defaultdict(list)
    for z in zeilen:
        je_kuerzel[z.zeile.kuerzel].append(z.zeile.waehrung or EURO)
    papiere = tuple(wertpapiere(session, person=person, bund=bund, stichtag=heute()))
    return _Lage(
        Vorschau(
            zeilen=tuple(zeilen),
            fehler=tuple(sorted((*auszug.fehler, *zusatz), key=lambda f: f.nummer)),
            ein_auszahlungen=auszug.ein_auszahlungen,
            unbekannt=auszug.unbekannt,
            kuerzel=tuple(
                Kuerzelstand(k, zugeordnet.get(k), len(alle), tuple(sorted(set(alle))))
                for k, alle in sorted(je_kuerzel.items())
            ),
            bestand=_vergleiche(
                geltend, merkmale, papiere, [z for z in zeilen if z.stand is Auszugsstand.NEU]
            ),
        ),
        geltend,
        merkmale,
        papiere,
    )


def _stueck(vorgaenge: Iterable[Vorgang]) -> Decimal:
    return rechne_bestand(vorgaenge).stueck


def _vergleiche(
    geltend: Sequence[DepotVorgang],
    merkmale: Mapping[uuid.UUID, str],
    papiere: Iterable[Wertpapier],
    dazu: Iterable[Vorschauzeile],
) -> tuple[Bestandsvergleich, ...]:
    """Je Wertpapier mit Bestand oder neuer Zeile, mit der Reihenfolge nach der Übernahme."""
    vorher: defaultdict[uuid.UUID | None, list[Vorgang]] = defaultdict(list)
    alle: list[tuple[uuid.UUID | None, Vorgang, Platz]] = []
    for v in geltend:
        merkmal = merkmale.get(v.id)
        platz = Platz(v.tag, v.laufnummer, None if merkmal is None else zeitpunkt(merkmal))
        alle.append((v.wertpapier_id, als_vorgang(v, v.laufnummer), platz))
    plaetze = ordne(platz for _, _, platz in alle)
    for papier, vorgang, platz in alle:
        vorher[papier].append(replace(vorgang, laufnummer=plaetze[platz.laufnummer]))
    naechste = max((p.laufnummer for _, _, p in alle), default=0) + 1
    for nummer, z in enumerate(dazu, start=naechste):
        zeile = z.zeile
        vorgang = Vorgang(
            id=uuid.uuid4(),
            art=zeile.art,
            tag=zeile.tag,
            laufnummer=nummer,
            stueck=zeile.stueck or NULL,
            betrag=zeile.gesamt,
        )
        alle.append((z.wertpapier_id, vorgang, Platz(zeile.tag, nummer, zeile.zeitpunkt)))
    plaetze = ordne(platz for _, _, platz in alle)
    nachher: defaultdict[uuid.UUID | None, list[Vorgang]] = defaultdict(list)
    for papier, vorgang, platz in alle:
        nachher[papier].append(replace(vorgang, laufnummer=plaetze[platz.laufnummer]))
    ergebnis: list[Bestandsvergleich] = []
    for w in papiere:
        if w.id not in nachher:
            continue
        davor = _stueck(vorher[w.id])
        danach: Decimal | None = None
        ueberschritten: date | None = None
        try:
            danach = _stueck(nachher[w.id])
        except BestandUeberschrittenError as fehler:
            ueberschritten = fehler.tag
        if davor or danach != 0 or len(nachher[w.id]) > len(vorher[w.id]):
            ergebnis.append(Bestandsvergleich(w, davor, danach, ueberschritten))
    return tuple(ergebnis)


def vorschau(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    vorlage: Auszugsvorlage,
) -> Vorschau:
    """Was aus jeder Zeile würde; nichts wird gespeichert.

    Raises:
        UnbekanntError, NichtMoeglichError: siehe ``offenes_depot``.
        EingabeUngueltigError: wenn die Datei kein Auszug dieser Vorlage ist.
    """
    return _lies(
        session, person=person, bund=bund, depot_id=depot_id, daten=daten, vorlage=vorlage
    ).vorschau


def _gewaehlte(
    vorschau: Vorschau, auswahl: Sequence[Auswahl]
) -> list[tuple[Vorschauzeile, Auswahl]]:
    """In der Reihenfolge der Zeitpunkte.

    Raises:
        EingabeUngueltigError: wenn eine Zeile doppelt gewählt ist oder sich nicht übernehmen
            lässt.
    """
    wahl = {a.nummer: a for a in auswahl}
    ergebnis = [
        (z, wahl[z.zeile.nummer])
        for z in vorschau.zeilen
        if z.zeile.nummer in wahl and z.wertpapier_id is not None
    ]
    if len(ergebnis) != len(auswahl):
        msg = (
            "Eine gewählte Zeile hat kein Wertpapier oder steht nicht mehr in der Vorschau. Sieh "
            "dir die Vorschau noch einmal an."
        )
        raise EingabeUngueltigError(msg)
    return ergebnis


def bestand_danach(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    vorlage: Auszugsvorlage,
    auswahl: Sequence[Auswahl],
) -> tuple[Bestandsvergleich, ...]:
    """Bestand je Wertpapier, wenn genau die gewählten Zeilen dazukämen; auch ohne eine.

    Raises:
        UnbekanntError, NichtMoeglichError, EingabeUngueltigError: siehe ``vorschau``.
    """
    lage = _lies(session, person=person, bund=bund, depot_id=depot_id, daten=daten, vorlage=vorlage)
    gewaehlt = _gewaehlte(lage.vorschau, auswahl)
    return _vergleiche(lage.geltend, lage.merkmale, lage.papiere, [z for z, _ in gewaehlt])


def uebernimm(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    daten: Dateiinhalt,
    vorlage: Auszugsvorlage,
    auswahl: Sequence[Auswahl],
) -> int:
    """Die gewählten Zeilen erfassen, alle oder keine; liefert ihre Zahl.

    Raises:
        UnbekanntError, NichtMoeglichError, EingabeUngueltigError: siehe ``vorschau`` und
            ``erfasse_vorgaenge``. ``NichtMoeglichError`` auch, wenn eine Zeile seit der Vorschau
            schon übernommen wurde.
    """
    if not auswahl:
        msg = "Wähle mindestens eine Zeile."
        raise EingabeUngueltigError(msg)
    lage = _lies(session, person=person, bund=bund, depot_id=depot_id, daten=daten, vorlage=vorlage)
    gewaehlt = _gewaehlte(lage.vorschau, auswahl)
    if any(z.stand is Auszugsstand.VORHANDEN and not a.nochmal for z, a in gewaehlt):
        msg = (
            "Ein Teil der Zeilen ist inzwischen schon übernommen. Sieh dir die Vorschau noch"
            " einmal an."
        )
        raise NichtMoeglichError(msg)
    angaben = [
        z.zeile.angaben(z.wertpapier_id, mit_gebuehr=not a.ohne_gebuehr)
        for z, a in gewaehlt
        if z.wertpapier_id is not None
    ]
    return len(
        erfasse_vorgaenge(
            session,
            person=person,
            bund=bund,
            depot_id=depot_id,
            angaben=angaben,
            merkmale=[z.merkmal for z, _ in gewaehlt],
        )
    )
