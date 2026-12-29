# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Depot unter ``/api/depot`` (Fachkonzept Kap. 4.5, 5.7, 8, 11.1; E-71).

Ein Depot sieht nur, wer es anlegt; für alle anderen ergibt es 404. Antworten mit Daten landen in
keinem Zwischenspeicher.
"""

import uuid
from collections.abc import Iterable
from dataclasses import asdict, fields
from datetime import date
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.kern.austausch import Blick
from app.kern.import_ import Importdatei, oeffne
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.depot import csv_import as datei
from app.module.depot import depots as fach
from app.module.depot.angaben import (
    Depotangaben,
    Kursangaben,
    Sparplanangaben,
    Vorgangsangaben,
    Wertpapierangaben,
)
from app.module.depot.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.depot.api.schemas import (
    DATEI_HOECHSTENS,
    AbgerufeneKurseAusgabe,
    AbgerufeneKurseEntfernen,
    AbgerufeneKurseEntfernt,
    AusschuettungenAusgabe,
    DepotabgangAusgabe,
    DepotAenderung,
    DepotAngelegt,
    DepotAusgabe,
    DepotauswertungAusgabe,
    DepotDatei,
    DepotDateispalte,
    DepotDateispalten,
    DepotEingabe,
    DepotgrenzeEingabe,
    DepotKurz,
    DepotpositionAusgabe,
    DepotpostenAusgabe,
    DepotsummeAusgabe,
    DepotsummeEingabe,
    DepotUebernommen,
    DepotvorgangAusgabe,
    DepotvorgangEingabe,
    DepotzielEingabe,
    KursAusgabe,
    Kursdatei,
    KursdateiAusgabe,
    KursEingabe,
    KurszeileAusgabe,
    SparplanAusgabe,
    SparplanEingabe,
    VorgangsdateiAusgabe,
    VorgangsdateiUebernahme,
    VorgangsdateiVorschau,
    VorgangszeileAusgabe,
    WertpapierAenderung,
    WertpapierAusgabe,
    WertpapierEingabe,
    WertpapierGeaendert,
)
from app.module.depot.auswertung import Auswertung, Zeile, summiere, werte_aus
from app.module.depot.bestand import Posten, Verbrauch, Vorgangsart
from app.module.depot.inhalt import Depot, Wertpapier, kurse_von, lade, wertpapiere
from app.module.depot.kurslinie import aeltere_kurse_fehlen, lade_linien
from app.module.depot.verlauf import erster_vorgang

PFAD: Final = "/api/depot"

Stichtag = Annotated[date | None, Query(description="Ohne Angabe heute.")]


router = APIRouter(prefix=PFAD, tags=["depot"], dependencies=[Depends(ohne_zwischenspeicher)])


# --- Wertpapiere und Kurse ----------------------------------------------------------------------


def _wertpapier(papier: Wertpapier) -> WertpapierAusgabe:
    return WertpapierAusgabe(
        id=papier.id,
        isin=papier.isin,
        name=papier.name,
        art=papier.art,
        nicht_lesbar=papier.nicht_lesbar,
        kurs=None if papier.kurs is None else KursAusgabe(**asdict(papier.kurs)),
    )


@router.get("/wertpapiere")
def liste_wertpapiere(blick: BlickAbh, stichtag: Stichtag = None) -> list[WertpapierAusgabe]:
    """Eigene Wertpapiere nach Namen, mit dem letzten Kurs."""
    return [
        _wertpapier(w)
        for w in wertpapiere(
            blick.session, person=blick.person, bund=blick.bund, stichtag=stichtag or heute()
        )
    ]


@router.post("/wertpapiere", status_code=status.HTTP_201_CREATED)
def neues_wertpapier(eingabe: WertpapierEingabe, blick: BlickAbh) -> DepotAngelegt:
    with fachfehler():
        return DepotAngelegt(
            id=fach.lege_wertpapier_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Wertpapierangaben(**dict(eingabe)),
            )
        )


@router.put("/wertpapiere/{wertpapier_id}")
def aendere_ein_wertpapier(
    wertpapier_id: uuid.UUID, eingabe: WertpapierAenderung, blick: BlickAbh
) -> WertpapierGeaendert:
    """Alle Angaben ersetzen. Mit einer neuen ISIN fragt die Antwort zuerst, was mit Kennungen und
    abgerufenen Kursen der bisherigen geschieht."""
    with fachfehler():
        offen = fach.aendere_wertpapier(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            wertpapier_id=wertpapier_id,
            angaben=Wertpapierangaben(eingabe.isin, eingabe.name, eingabe.art),
            abgerufenes_entfernen=eingabe.abgerufenes_entfernen,
        )
    return WertpapierGeaendert(
        gespeichert=offen is None,
        kennungen=0 if offen is None else offen.kennungen,
        kurse=0 if offen is None else offen.kurse,
    )


@router.delete("/wertpapiere/{wertpapier_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_ein_wertpapier(wertpapier_id: uuid.UUID, blick: BlickAbh) -> None:
    """Nur möglich, solange es keine Vorgänge und Sparpläne dazu gibt."""
    with fachfehler():
        fach.loesche_wertpapier(blick.session, person=blick.person, wertpapier_id=wertpapier_id)


@router.get("/wertpapiere/{wertpapier_id}/kurse")
def liste_kurse(wertpapier_id: uuid.UUID, blick: BlickAbh) -> list[KursAusgabe]:
    """Alle Kurse eines Wertpapiers, der neueste zuerst."""
    with fachfehler():
        papier = fach.eigenes_wertpapier(blick.session, blick.person, wertpapier_id)
        return [KursAusgabe(**asdict(k)) for k in kurse_von(blick.session, papier.id)]


@router.post("/wertpapiere/{wertpapier_id}/kurse", status_code=status.HTTP_204_NO_CONTENT)
def setze_einen_kurs(wertpapier_id: uuid.UUID, eingabe: KursEingabe, blick: BlickAbh) -> None:
    """Kurs eines Tages setzen; ein vorhandener desselben Tages wird ersetzt."""
    with fachfehler():
        fach.setze_kurs(
            blick.session,
            person=blick.person,
            wertpapier_id=wertpapier_id,
            angaben=Kursangaben(**dict(eingabe)),
        )


@router.delete("/kurse/{kurs_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_kurs(kurs_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
        fach.loesche_kurs(blick.session, person=blick.person, kurs_id=kurs_id)


@router.get("/wertpapiere/{wertpapier_id}/abgerufene-kurse")
def zaehle_abgerufene_kurse(wertpapier_id: uuid.UUID, blick: BlickAbh) -> AbgerufeneKurseAusgabe:
    """Wie viele Kurse der Quelle es gibt und aus welchem Zeitraum."""
    with fachfehler():
        papier = fach.eigenes_wertpapier(blick.session, blick.person, wertpapier_id)
        return AbgerufeneKurseAusgabe(**asdict(fach.abgerufene_kurse(blick.session, papier.id)))


@router.post("/wertpapiere/{wertpapier_id}/abgerufene-kurse/entfernen")
def entferne_abgerufene_kurse(
    wertpapier_id: uuid.UUID, eingabe: AbgerufeneKurseEntfernen, blick: BlickAbh
) -> AbgerufeneKurseEntfernt:
    """Nur die Kurse der Quelle; Kurse von Hand und aus Dateien und die Kennung bleiben."""
    with fachfehler():
        offen = fach.loesche_abgerufene_kurse(
            blick.session, person=blick.person, wertpapier_id=wertpapier_id, erwartet=eingabe.kurse
        )
        stand = offen or fach.abgerufene_kurse(blick.session, wertpapier_id)
    return AbgerufeneKurseEntfernt(
        entfernt=offen is None, abgerufen=AbgerufeneKurseAusgabe(**asdict(stand))
    )


# --- Depots -------------------------------------------------------------------------------------


def _kurz(depot: Depot, stichtag: date) -> DepotKurz:
    return DepotKurz(
        id=depot.id,
        name=depot.name,
        bank=depot.bank,
        nicht_lesbar=depot.nicht_lesbar,
        geschlossen_am=depot.geschlossen_am,
        kurswert=depot.kurswert,
        wertpapiere=len(depot.bestaende),
        ohne_kurs=depot.ohne_kurs,
        hat_vorgang=erster_vorgang([depot], stichtag) is not None,
    )


def _posten(posten: Iterable[Posten | Verbrauch]) -> list[DepotpostenAusgabe]:
    return [DepotpostenAusgabe(**asdict(p)) for p in posten]


def _depot(depot: Depot, stichtag: date) -> DepotAusgabe:
    return DepotAusgabe(
        **dict(_kurz(depot, stichtag)),
        stichtag=stichtag,
        positionen=[
            DepotpositionAusgabe(
                wertpapier_id=p.wertpapier.id,
                stueck=p.bestand.stueck,
                stueck_ohne_einstand=p.bestand.stueck_ohne_einstand,
                einstand=p.bestand.einstand,
                kurswert=p.kurswert,
                kurs_vor_teilung=p.kurs_vor_teilung,
                gewinn=p.gewinn,
                posten=_posten(p.bestand.posten),
            )
            for p in depot.bestaende
        ],
        abgaenge=[
            DepotabgangAusgabe(
                vorgang_id=a.vorgang_id,
                wertpapier_id=papier.id,
                art=a.art,
                tag=a.tag,
                stueck=a.stueck,
                erloes=a.erloes if a.art is Vorgangsart.VERKAUF else None,
                einstand=a.einstand,
                gewinn=a.gewinn,
                verbrauch=_posten(a.verbrauch),
            )
            for papier, a in depot.abgaenge
        ],
        ausschuettungen=[
            AusschuettungenAusgabe(**asdict(a), netto=a.netto) for a in depot.ausschuettungen
        ],
        ausschuettungen_je_jahr=[
            AusschuettungenAusgabe(**asdict(a), netto=a.netto)
            for a in depot.ausschuettungen_je_jahr
        ],
        vorgaenge=[
            DepotvorgangAusgabe.model_validate(asdict(v) | {"geldfluss": v.geldfluss})
            for v in depot.vorgaenge
        ],
        sparplaene=[
            SparplanAusgabe(
                id=s.id,
                wertpapier_id=s.wertpapier.id,
                betrag=s.betrag,
                rhythmus=s.rhythmus,
                beginn=s.beginn,
                ende=s.ende,
            )
            for s in depot.sparplaene
        ],
    )


@router.get("/depots")
def liste_depots(blick: BlickAbh, stichtag: Stichtag = None) -> list[DepotKurz]:
    """Eigene Depots, offene zuerst."""
    tag = stichtag or heute()
    return [
        _kurz(d, tag)
        for d in lade(blick.session, person=blick.person, bund=blick.bund, stichtag=tag)
    ]


@router.post("/depots", status_code=status.HTTP_201_CREATED)
def neues_depot(eingabe: DepotEingabe, blick: BlickAbh) -> DepotAngelegt:
    with fachfehler():
        return DepotAngelegt(
            id=fach.lege_depot_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Depotangaben(**dict(eingabe)),
            )
        )


@router.get("/depots/{depot_id}")
def lies_depot(depot_id: uuid.UUID, blick: BlickAbh, stichtag: Stichtag = None) -> DepotAusgabe:
    """Ein Depot mit Bestand, Gewinnen, Ausschüttungen und allen Vorgängen."""
    tag = stichtag or heute()
    return _depot(_geladen(blick, depot_id, tag), tag)


@router.put("/depots/{depot_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_ein_depot(depot_id: uuid.UUID, eingabe: DepotAenderung, blick: BlickAbh) -> None:
    """Alle Angaben ersetzen; mit ``geschlossen_am`` schließen, ohne wieder öffnen."""
    with fachfehler():
        fach.aendere_depot(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            depot_id=depot_id,
            angaben=Depotangaben(**dict(eingabe)),
        )


def _geladen(blick: Blick, depot_id: uuid.UUID, stichtag: date) -> Depot:
    gefunden = lade(
        blick.session, person=blick.person, bund=blick.bund, stichtag=stichtag, nur=depot_id
    )
    if not gefunden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden. Lade die Seite neu.")
    return gefunden[0]


# --- Auswertung -----------------------------------------------------------------------------------


def _felder(ergebnis: Auswertung | Zeile) -> dict[str, object]:
    """Wie ``asdict``, aber ohne Kopie der enthaltenen Ergebnisse."""
    return {f.name: getattr(ergebnis, f.name) for f in fields(ergebnis)}


@router.get("/depots/{depot_id}/auswertung")
def lies_auswertung(
    depot_id: uuid.UUID, blick: BlickAbh, stichtag: Stichtag = None
) -> DepotauswertungAusgabe:
    """Kennzahlen, Anteile, Erträge und Kurslinien; löst keinen Abruf aus."""
    tag = stichtag or heute()
    depot = _geladen(blick, depot_id, tag)
    a = werte_aus(depot, tag)
    linien = lade_linien(blick.session, [z.wertpapier_id for z in a.zeilen], tag)
    return DepotauswertungAusgabe.model_validate(
        _felder(a)
        | {
            "stichtag": tag,
            "zeilen": [
                _felder(z)
                | {"wertpapier_id": z.wertpapier_id, "kurse": linien.get(z.wertpapier_id, ())}
                for z in a.zeilen
            ],
            "groesstes": None if a.groesster is None else a.groesster.wertpapier_id,
            "im_monat": a.ausschuettungen.im_monat,
            "im_monat_vorjahr": None if a.vorjahr is None else a.vorjahr.im_monat,
            "nicht_mehr": {"anzahl": a.nicht_mehr_anzahl, "ausschuettungen": a.nicht_mehr},
            "ueber_grenze": sum(z.ueber_grenze for z in a.zeilen),
            "aeltere_kurse_fehlen": aeltere_kurse_fehlen(depot, linien, tag),
        },
        from_attributes=True,
    )


@router.post("/depots/{depot_id}/auswertung/summe")
def summiere_zeilen(
    depot_id: uuid.UUID, eingabe: DepotsummeEingabe, blick: BlickAbh, stichtag: Stichtag = None
) -> DepotsummeAusgabe:
    """Summe über die gezeigten Wertpapiere; andere als die im Bestand zählen nicht."""
    tag = stichtag or heute()
    depot = _geladen(blick, depot_id, tag)
    gewaehlt = set(eingabe.wertpapiere)
    zeilen = [z for z in werte_aus(depot, tag).zeilen if z.wertpapier_id in gewaehlt]
    return DepotsummeAusgabe.model_validate(summiere(zeilen, depot.kurswert), from_attributes=True)


@router.put("/depots/{depot_id}/ziel", status_code=status.HTTP_204_NO_CONTENT)
def setze_das_ziel(depot_id: uuid.UUID, eingabe: DepotzielEingabe, blick: BlickAbh) -> None:
    with fachfehler():
        fach.setze_ziel(
            blick.session, person=blick.person, depot_id=depot_id, betrag=eingabe.betrag
        )


@router.put("/depots/{depot_id}/grenze", status_code=status.HTTP_204_NO_CONTENT)
def setze_die_grenze(depot_id: uuid.UUID, eingabe: DepotgrenzeEingabe, blick: BlickAbh) -> None:
    with fachfehler():
        fach.setze_grenze(
            blick.session, person=blick.person, depot_id=depot_id, prozent=eingabe.prozent
        )


# --- Vorgänge -----------------------------------------------------------------------------------


@router.post("/depots/{depot_id}/vorgaenge", status_code=status.HTTP_201_CREATED)
def neuer_vorgang(
    depot_id: uuid.UUID, eingabe: DepotvorgangEingabe, blick: BlickAbh
) -> DepotAngelegt:
    with fachfehler():
        [vorgang_id] = fach.erfasse_vorgaenge(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            depot_id=depot_id,
            angaben=[Vorgangsangaben(**dict(eingabe))],
        )
        return DepotAngelegt(id=vorgang_id)


@router.put("/vorgaenge/{vorgang_id}")
def korrigiere_einen_vorgang(
    vorgang_id: uuid.UUID, eingabe: DepotvorgangEingabe, blick: BlickAbh
) -> DepotAngelegt:
    """Vorgang stornieren und mit neuen Angaben erfassen; die Antwort nennt die neue ID."""
    with fachfehler():
        return DepotAngelegt(
            id=fach.korrigiere_vorgang(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                vorgang_id=vorgang_id,
                angaben=Vorgangsangaben(**dict(eingabe)),
            )
        )


@router.post("/vorgaenge/{vorgang_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def storniere_einen_vorgang(vorgang_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
        fach.storniere_vorgang(
            blick.session, person=blick.person, bund=blick.bund, vorgang_id=vorgang_id
        )


# --- Sparpläne ----------------------------------------------------------------------------------


@router.post("/depots/{depot_id}/sparplaene", status_code=status.HTTP_201_CREATED)
def neuer_sparplan(depot_id: uuid.UUID, eingabe: SparplanEingabe, blick: BlickAbh) -> DepotAngelegt:
    with fachfehler():
        return DepotAngelegt(
            id=fach.lege_sparplan_an(
                blick.session,
                person=blick.person,
                depot_id=depot_id,
                angaben=Sparplanangaben(**dict(eingabe)),
            )
        )


@router.put("/sparplaene/{sparplan_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_sparplan(
    sparplan_id: uuid.UUID, eingabe: SparplanEingabe, blick: BlickAbh
) -> None:
    """Alle Angaben ersetzen."""
    with fachfehler():
        fach.aendere_sparplan(
            blick.session,
            person=blick.person,
            sparplan_id=sparplan_id,
            angaben=Sparplanangaben(**dict(eingabe)),
        )


@router.delete("/sparplaene/{sparplan_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_sparplan(sparplan_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
        fach.loesche_sparplan(blick.session, person=blick.person, sparplan_id=sparplan_id)


# --- CSV ----------------------------------------------------------------------------------------


def _geoeffnet(eingabe: DepotDatei) -> Importdatei:
    """Raises:
    ImportUngueltigError: bei einer Excel-Datei, die sich nicht lesen lässt.
    """
    if len(eingabe.datei) > DATEI_HOECHSTENS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            ("Die Datei ist größer als 5 MiB. Teile den Zeitraum auf mehrere Dateien auf."),
        )
    return oeffne(eingabe.datei, eingabe.blatt)


def _format(eingabe: DepotDatei) -> datei.Dateiformat:
    return datei.Dateiformat(**dict(eingabe.dateiformat))


@router.post("/csv/spalten")
def lies_spalten_einer_datei(eingabe: DepotDatei, blick: BlickAbh) -> DepotDateispalten:
    """Überschriften einer Datei zum Zuordnen; nichts wird gespeichert."""
    del blick  # nur für Angemeldete
    with fachfehler():
        spalten, werte, zeilen = datei.lies_spalten(_geoeffnet(eingabe), _format(eingabe))
    return DepotDateispalten(
        spalten=[
            DepotDateispalte(name=s, werte=list(werte[s]) if s in werte else None)
            for s in dict.fromkeys(spalten)
        ],
        zeilen=zeilen,
    )


@router.post("/depots/{depot_id}/csv/vorschau")
def vorschau_einer_vorgangsdatei(
    depot_id: uuid.UUID, eingabe: VorgangsdateiVorschau, blick: BlickAbh
) -> VorgangsdateiAusgabe:
    """Was aus den Zeilen würde; nichts wird gespeichert."""
    with fachfehler():
        zeilen, uebergangen = datei.vorschau_vorgaenge(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            depot_id=depot_id,
            daten=_geoeffnet(eingabe),
            dateiformat=_format(eingabe),
            spalten=datei.Vorgangsspalten(**dict(eingabe.spalten)),
        )
    return VorgangsdateiAusgabe(
        zeilen=[
            VorgangszeileAusgabe(
                nummer=z.nummer,
                stand=z.stand,
                fehler=z.fehler,
                isin=z.isin,
                name=z.name,
                neues_wertpapier=z.neues_wertpapier,
                art=z.angaben.art if z.angaben else None,
                tag=z.angaben.tag if z.angaben else None,
                stueck=z.angaben.stueck if z.angaben else None,
                betrag=z.angaben.betrag if z.angaben else None,
                gebuehr=z.angaben.gebuehr if z.angaben else None,
                steuer=z.angaben.steuer if z.angaben else None,
            )
            for z in zeilen
        ],
        uebergangen=uebergangen,
    )


@router.post("/depots/{depot_id}/csv", status_code=status.HTTP_201_CREATED)
def uebernimm_eine_vorgangsdatei(
    depot_id: uuid.UUID, eingabe: VorgangsdateiUebernahme, blick: BlickAbh
) -> DepotUebernommen:
    """Die gewählten Zeilen erfassen, alle oder keine."""
    with fachfehler():
        return DepotUebernommen(
            anzahl=datei.uebernimm_vorgaenge(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                depot_id=depot_id,
                daten=_geoeffnet(eingabe),
                dateiformat=_format(eingabe),
                spalten=datei.Vorgangsspalten(**dict(eingabe.spalten)),
                nummern=eingabe.zeilen,
            )
        )


@router.post("/kurse/csv/vorschau")
def vorschau_einer_kursdatei(eingabe: Kursdatei, blick: BlickAbh) -> KursdateiAusgabe:
    """Welche Kurse die Datei enthält; nichts wird gespeichert."""
    with fachfehler():
        zeilen, uebergangen = datei.vorschau_kurse(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            daten=_geoeffnet(eingabe),
            dateiformat=_format(eingabe),
            spalten=datei.Kursspalten(**dict(eingabe.spalten)),
        )
    return KursdateiAusgabe(
        zeilen=[
            KurszeileAusgabe(
                nummer=z.nummer,
                stand=z.stand,
                fehler=z.fehler,
                isin=z.isin,
                name=z.name,
                tag=z.angaben.tag if z.angaben else None,
                kurs=z.angaben.kurs if z.angaben else None,
            )
            for z in zeilen
        ],
        uebergangen=uebergangen,
    )


@router.post("/kurse/csv", status_code=status.HTTP_201_CREATED)
def uebernimm_eine_kursdatei(eingabe: Kursdatei, blick: BlickAbh) -> DepotUebernommen:
    """Alle lesbaren Kurse setzen."""
    with fachfehler():
        return DepotUebernommen(
            anzahl=datei.uebernimm_kurse(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                daten=_geoeffnet(eingabe),
                dateiformat=_format(eingabe),
                spalten=datei.Kursspalten(**dict(eingabe.spalten)),
            )
        )
