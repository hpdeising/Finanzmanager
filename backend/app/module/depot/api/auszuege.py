# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen der Auszüge mit Vorlage unter ``/api/depot`` (Fachkonzept Kap. 5.7, 8, 11.1; E-74).

Datei und Kürzel stehen im Inhalt der Anfrage, nie in ihrer URL, damit sie in keinem Protokoll
landen. Die Datei wird nicht gespeichert.
"""

import uuid
from collections.abc import Iterable
from typing import Final

from fastapi import APIRouter, Depends, HTTPException, status

from app.kern.import_ import Importdatei, oeffne
from app.kern.web.abhaengigkeiten import BlickAbh
from app.module.depot.angaben import Wertpapierangaben
from app.module.depot.api.auszuege_schemas import (
    AuszugAuswahl,
    AuszugDatei,
    AuszugErkannt,
    AuszugErkennen,
    AuszugsbestandAusgabe,
    AuszugsfehlerAusgabe,
    AuszugskuerzelAusgabe,
    AuszugszeileAusgabe,
    AuszugVorschau,
    KuerzelEingabe,
    KuerzelZugeordnet,
    UnbekannteArtAusgabe,
)
from app.module.depot.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.depot.api.schemas import DATEI_HOECHSTENS, DepotUebernommen
from app.module.depot.auszug import einlesen, kuerzel

PFAD: Final = "/api/depot"

router = APIRouter(prefix=PFAD, tags=["depot"], dependencies=[Depends(ohne_zwischenspeicher)])


def oeffne_auszug(eingabe: AuszugDatei | AuszugErkennen) -> Importdatei:
    """Raises:
    ImportUngueltigError: bei einer Excel-Datei, die sich nicht lesen lässt.
    """
    if len(eingabe.datei) > DATEI_HOECHSTENS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            ("Die Datei ist größer als 5 MiB. Teile den Zeitraum auf mehrere Dateien auf."),
        )
    return oeffne(eingabe.datei, eingabe.blatt)


def _auswahl(eingabe: AuszugAuswahl) -> list[einlesen.Auswahl]:
    return [einlesen.Auswahl(z.nummer, z.ohne_gebuehr, z.nochmal) for z in eingabe.zeilen]


def _bestand(vergleiche: Iterable[einlesen.Bestandsvergleich]) -> list[AuszugsbestandAusgabe]:
    return [
        AuszugsbestandAusgabe(
            wertpapier_id=v.wertpapier.id,
            vorher=v.vorher,
            nachher=v.nachher,
            ueberschritten_am=v.ueberschritten_am,
        )
        for v in vergleiche
    ]


def _zeile(z: einlesen.Vorschauzeile) -> AuszugszeileAusgabe:
    zeile = z.zeile
    return AuszugszeileAusgabe(
        nummer=zeile.nummer,
        stand=z.stand,
        zeitpunkt=zeile.zeitpunkt,
        tag=zeile.tag,
        kuerzel=zeile.kuerzel,
        wertpapier_id=z.wertpapier_id,
        art=zeile.art,
        stueck=zeile.stueck,
        gesamt=zeile.gesamt,
        betrag=zeile.betrag,
        gebuehr=zeile.gebuehr or None,
        fremdwaehrung=zeile.waehrung,
        umrechnungskurs=zeile.kurs,
        abweichung=zeile.abweichung,
    )


@router.post("/auszuege/erkennen")
def erkenne_einen_auszug(eingabe: AuszugErkennen, blick: BlickAbh) -> AuszugErkannt:
    """Welche Vorlage zur Datei passt; nichts wird gespeichert."""
    del blick  # nur für Angemeldete
    with fachfehler():
        return AuszugErkannt(vorlage=einlesen.erkenne(oeffne_auszug(eingabe)))


@router.put("/auszuege/kuerzel")
def ordne_ein_kuerzel_zu(eingabe: KuerzelEingabe, blick: BlickAbh) -> KuerzelZugeordnet:
    """Kürzel im Auszug einem eigenen Wertpapier zuordnen; gilt auch für spätere Auszüge."""
    with fachfehler():
        neu = None if eingabe.neu is None else Wertpapierangaben(**dict(eingabe.neu))
        return KuerzelZugeordnet(
            wertpapier_id=kuerzel.ordne_zu(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                vorlage=eingabe.vorlage,
                kuerzel=eingabe.kuerzel,
                papier=neu or eingabe.wertpapier_id,
            )
        )


@router.post("/depots/{depot_id}/auszug/vorschau")
def vorschau_eines_auszugs(
    depot_id: uuid.UUID, eingabe: AuszugDatei, blick: BlickAbh
) -> AuszugVorschau:
    """Was aus den Zeilen würde; nichts wird gespeichert."""
    with fachfehler():
        ergebnis = einlesen.vorschau(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            depot_id=depot_id,
            daten=oeffne_auszug(eingabe),
            vorlage=eingabe.vorlage,
        )
    return AuszugVorschau(
        zeilen=[_zeile(z) for z in ergebnis.zeilen],
        fehler=[AuszugsfehlerAusgabe(nummer=f.nummer, fehler=f.fehler) for f in ergebnis.fehler],
        ein_auszahlungen=ergebnis.ein_auszahlungen,
        unbekannt=[
            UnbekannteArtAusgabe(art=art, anzahl=anzahl)
            for art, anzahl in sorted(ergebnis.unbekannt.items())
        ],
        kuerzel=[
            AuszugskuerzelAusgabe(
                kuerzel=k.kuerzel,
                wertpapier_id=k.wertpapier_id,
                zeilen=k.zeilen,
                waehrungen=list(k.waehrungen),
            )
            for k in ergebnis.kuerzel
        ],
        bestand=_bestand(ergebnis.bestand),
    )


@router.post("/depots/{depot_id}/auszug/bestand")
def bestand_nach_einem_auszug(
    depot_id: uuid.UUID, eingabe: AuszugAuswahl, blick: BlickAbh
) -> list[AuszugsbestandAusgabe]:
    """Bestand je Wertpapier, wenn genau die gewählten Zeilen dazukämen."""
    with fachfehler():
        return _bestand(
            einlesen.bestand_danach(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                depot_id=depot_id,
                daten=oeffne_auszug(eingabe),
                vorlage=eingabe.vorlage,
                auswahl=_auswahl(eingabe),
            )
        )


@router.post("/depots/{depot_id}/auszug", status_code=status.HTTP_201_CREATED)
def uebernimm_einen_auszug(
    depot_id: uuid.UUID, eingabe: AuszugAuswahl, blick: BlickAbh
) -> DepotUebernommen:
    """Die gewählten Zeilen übernehmen, alle oder keine."""
    with fachfehler():
        return DepotUebernommen(
            anzahl=einlesen.uebernimm(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                depot_id=depot_id,
                daten=oeffne_auszug(eingabe),
                vorlage=eingabe.vorlage,
                auswahl=_auswahl(eingabe),
            )
        )
