# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Forderungen unter ``/api/forderungen`` (Fachkonzept Kap. 4.5, 5, 9, 11.1;
E-70).

Eine Forderung sieht nur, wer sie anlegt; für alle anderen ergibt sie 404. Antworten mit Daten
landen in keinem Zwischenspeicher.
"""

import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from typing import Annotated, Final, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Response, status

from app.kern.dokumente import (
    HOECHSTGROESSE,
    MEDIENTYP,
    Dateiart,
    DokumentBeschaedigtError,
    DokumentUnbekanntError,
    DokumentUngueltigError,
    PdfError,
    aus_freitext,
)
from app.kern.ledger import LedgerError
from app.kern.texte import TextNichtLesbarError
from app.kern.web import (
    AngemeldetAbh,
    DateinameAbh,
    DokumentAblage,
    OptionaleAblage,
    PdfDienst,
    PostanschriftDaten,
)
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.forderungen import dokumente, schreiben
from app.module.forderungen import forderungen as fach
from app.module.forderungen.angaben import (
    Bestandteilangaben,
    Forderungsangaben,
    Schriftstueckangaben,
    Schuldnerangaben,
    Titelangaben,
    Wiedervorlageangaben,
    geprueft_betrag,
)
from app.module.forderungen.api.schemas import (
    Angelegt,
    ForderungAenderung,
    ForderungAusgabe,
    ForderungEingabe,
    ForderungGeschlossen,
    ForderungKurz,
    ForderungsabschnittAusgabe,
    ForderungsanrechnungAusgabe,
    ForderungsberechnungAusgabe,
    ForderungsbestandteilAenderung,
    ForderungsbestandteilAusgabe,
    ForderungsbestandteilEingabe,
    ForderungsdokumentAusgabe,
    ForderungsereignisAusgabe,
    ForderungsereignisEingabe,
    ForderungsschreibenEingabe,
    ForderungsschreibenVorbelegung,
    ForderungsschriftstueckEingabe,
    ForderungstitelAusgabe,
    ForderungstitelEingabe,
    ForderungsverjaehrungAusgabe,
    ForderungswiedervorlageAusgabe,
    ForderungswiedervorlageEingabe,
    ForderungszahlungEingabe,
    Rechenvorgaben,
    SchuldnerAusgabe,
    SchuldnerEingabe,
    ZinsregelSchema,
)
from app.module.forderungen.fehler import (
    EingabeUngueltigError,
    NichtMoeglichError,
    UnbekanntError,
)
from app.module.forderungen.inhalt import (
    Inhalt,
    Stand,
    lade,
    rechne,
    schuldnerliste,
    titel_der,
    wiedervorlagen_der,
)
from app.rechenwerk import Aktenparameter, Ereignis, Erlassumfang, Zahlung, Zinsregel
from app.rechenwerk.berechnung import Ergebnis
from app.rechenwerk.verjaehrung import PFLICHTHINWEIS, Pruefpunkte
from app.rechenwerk.zahlungsplan import laufende_rate

PFAD: Final = "/api/forderungen"
DOCX_TYP: Final = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOKUMENT_HEADER: Final = "X-Dokument-Id"

Nummer = Annotated[str, Path(pattern=r"^F-0[12]$", examples=["F-01"])]


def _ohne_zwischenspeicher(antwort: Response) -> None:
    antwort.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix=PFAD, tags=["forderungen"], dependencies=[Depends(_ohne_zwischenspeicher)]
)


@contextmanager
def _fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; keine Meldung nennt Namen oder Beträge."""
    try:
        yield
    except (UnbekanntError, DokumentUnbekanntError) as fehler:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Nicht gefunden. Lade die Seite neu.",
        ) from fehler
    except (NichtMoeglichError, TextNichtLesbarError, LedgerError) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except (EingabeUngueltigError, DokumentUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except DokumentBeschaedigtError as fehler:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(fehler)) from fehler


# --- Schuldner ----------------------------------------------------------------------------------


@router.get("/schuldner")
def liste_schuldner(blick: BlickAbh) -> list[SchuldnerAusgabe]:
    """Eigene Schuldner nach Namen."""
    return [
        SchuldnerAusgabe.model_validate(asdict(s))
        for s in schuldnerliste(blick.session, person=blick.person, bund=blick.bund)
    ]


@router.post("/schuldner", status_code=status.HTTP_201_CREATED)
def neuer_schuldner(eingabe: SchuldnerEingabe, blick: BlickAbh) -> Angelegt:
    with _fachfehler():
        return Angelegt(
            id=fach.lege_schuldner_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Schuldnerangaben(**dict(eingabe)),
            )
        )


@router.put("/schuldner/{schuldner_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_schuldner(
    schuldner_id: uuid.UUID, eingabe: SchuldnerEingabe, blick: BlickAbh
) -> None:
    """Alle Angaben ersetzen."""
    with _fachfehler():
        fach.aendere_schuldner(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            schuldner_id=schuldner_id,
            angaben=Schuldnerangaben(**dict(eingabe)),
        )


@router.delete("/schuldner/{schuldner_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_schuldner(schuldner_id: uuid.UUID, blick: BlickAbh) -> None:
    """Nur möglich, solange es keine Forderung gegen den Schuldner gibt."""
    with _fachfehler():
        fach.loesche_schuldner(blick.session, person=blick.person, schuldner_id=schuldner_id)


# --- Forderungen --------------------------------------------------------------------------------


def _regeln(eingabe: Sequence[ZinsregelSchema]) -> tuple[Zinsregel, ...]:
    return tuple(
        Zinsregel(r.typ, ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz) for r in eingabe
    )


def _teil(eingabe: ForderungsbestandteilEingabe) -> Bestandteilangaben:
    return Bestandteilangaben(
        art=eingabe.art,
        betrag=eingabe.betrag,
        bezeichnung=eingabe.bezeichnung,
        entstanden_am=eingabe.entstanden_am,
        faellig_am=eingabe.faellig_am,
        kenntnis_am=eingabe.kenntnis_am,
        zinsregeln=_regeln(eingabe.zinsregeln),
    )


def _kopf(
    eingabe: ForderungEingabe | ForderungAenderung, schuldner_id: uuid.UUID
) -> Forderungsangaben:
    v = eingabe.vorgaben
    return Forderungsangaben(
        schuldner_id=schuldner_id,
        bezeichnung=eingabe.bezeichnung,
        rechtsgrund=eingabe.rechtsgrund,
        notiz=eingabe.notiz,
        parameter=Aktenparameter(
            anrechnung=v.anrechnung,
            tageszaehlung=v.tageszaehlung,
            zinsbeginn=v.zinsbeginn,
            zahltag=v.zahltag,
            teilung=v.teilung,
            reihenfolge=None if v.reihenfolge is None else tuple(v.reihenfolge),
        ),
        pruefpunkte=Pruefpunkte(p01=v.p01, p02=v.p02, p17=v.p17),
    )


@router.get("/forderungen")
def liste_forderungen(blick: BlickAbh) -> list[ForderungKurz]:
    """Eigene Forderungen mit offenem Betrag und Verjährung zum heutigen Tag."""
    inhalte = lade(blick.session, person=blick.person, bund=blick.bund)
    termine = wiedervorlagen_der(blick.session, blick.bund, [i.id for i in inhalte])
    zeilen: list[ForderungKurz] = []
    for inhalt in inhalte:
        stand = rechne(inhalt, heute(), blick.stammdaten)
        zeilen.append(
            ForderungKurz(
                id=inhalt.id,
                schuldner_id=inhalt.schuldner.id,
                schuldner_name=inhalt.schuldner.name,
                bezeichnung=inhalt.bezeichnung,
                nicht_lesbar=inhalt.nicht_lesbar or inhalt.schuldner.nicht_lesbar,
                zustand=stand.zustand,
                offen=stand.offen,
                verjaehrt_ab=stand.verjaehrt_ab,
                naechste_wiedervorlage=min(
                    (w.faellig_am for w in termine[inhalt.id] if w.erledigt_am is None),
                    default=None,
                ),
            )
        )
    return zeilen


@router.post("/forderungen", status_code=status.HTTP_201_CREATED)
def neue_forderung(eingabe: ForderungEingabe, blick: BlickAbh) -> Angelegt:
    """Forderung mit ihren Bestandteilen anlegen; sie gehört dem, der sie anlegt."""
    with _fachfehler():
        if (eingabe.schuldner_id is None) == (eingabe.schuldner is None):
            msg = "Wähle einen Schuldner oder lege einen neuen an."
            raise EingabeUngueltigError(msg)
        teile = [_teil(b) for b in eingabe.bestandteile]
        schuldner_id = eingabe.schuldner_id
        if eingabe.schuldner is not None:
            schuldner_id = fach.lege_schuldner_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Schuldnerangaben(**dict(eingabe.schuldner)),
            )
        if schuldner_id is None:  # oben ausgeschlossen
            raise UnbekanntError
        return Angelegt(
            id=fach.lege_forderung_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=_kopf(eingabe, schuldner_id),
                bestandteile=teile,
            )
        )


def _eine(blick: BlickAbh, forderung_id: uuid.UUID) -> Inhalt:
    gefunden = lade(blick.session, person=blick.person, bund=blick.bund, forderung_id=forderung_id)
    if not gefunden:
        raise UnbekanntError(str(forderung_id))
    return gefunden[0]


def _zinsregel(r: Zinsregel) -> ZinsregelSchema:
    return ZinsregelSchema(typ=r.typ, ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz)


def _vorgaben(inhalt: Inhalt) -> Rechenvorgaben:
    p, punkte = inhalt.parameter, inhalt.pruefpunkte
    return Rechenvorgaben(
        anrechnung=p.anrechnung,
        reihenfolge=None if p.reihenfolge is None else list(p.reihenfolge),
        tageszaehlung=p.tageszaehlung,
        zinsbeginn=p.zinsbeginn,
        zahltag=p.zahltag,
        teilung=p.teilung,
        p01=punkte.p01,
        p02=punkte.p02,
        p17=punkte.p17,
    )


def _berechnung(ergebnis: Ergebnis) -> ForderungsberechnungAusgabe:
    zeilen = [
        ForderungsanrechnungAusgabe(
            datum=z.zahlung.datum,
            verzicht=False,
            bestandteil=z.bestandteil,
            gruppe=z.gruppe,
            betrag=z.angerechnet,
            offen_danach=z.offen_danach,
        )
        for z in ergebnis.anrechnungen
    ]
    zeilen += [
        ForderungsanrechnungAusgabe(
            datum=z.erlass.datum,
            verzicht=True,
            bestandteil=z.bestandteil,
            gruppe=z.gruppe,
            betrag=z.erlassen,
            offen_danach=z.offen_danach,
        )
        for z in ergebnis.erlasse
    ]
    zeilen.sort(key=lambda z: z.datum)  # Am selben Tag steht die Zahlung vor dem Verzicht.
    return ForderungsberechnungAusgabe(
        hauptforderung=ergebnis.hauptforderung,
        zinsen=ergebnis.zinsen,
        kosten=ergebnis.kosten,
        offen=ergebnis.gesamt,
        ueberzahlung=ergebnis.ueberzahlung,
        abschnitte=[
            ForderungsabschnittAusgabe(
                bestandteil=a.bestandteil,
                von=a.von,
                bis=a.bis,
                gruende=[g.value for g in a.gruende],
                tage=a.tage,
                tagesbasis=a.tagesbasis,
                basis=a.basis,
                basiszins=a.basiszins,
                satz=a.satz,
                zins=a.zins,
            )
            for a in ergebnis.abschnitte
        ],
        anrechnungen=zeilen,
    )


def _verjaehrung(stand: Stand) -> list[ForderungsverjaehrungAusgabe] | None:
    """Offene Gegenstände zuerst; die übrigen am Ende ohne Daten und Gründe."""
    if stand.verjaehrung is None:
        return None
    offene = [v for v in stand.verjaehrung if v.eintrag.gegenstand not in stand.erledigt]
    return [
        ForderungsverjaehrungAusgabe(
            gegenstand=v.eintrag.gegenstand,
            bestandteil=v.eintrag.bestandteil,
            norm=v.eintrag.norm,
            beginn=v.eintrag.beginn,
            ende=v.eintrag.ende,
            hemmungstage=v.eintrag.hemmungstage,
            neubeginn=v.eintrag.neubeginn,
            warnen_ab=min(v.eintrag.warnstufen, default=None),
            fehlt=v.eintrag.fehlt,
            hinweise=list(v.eintrag.hinweise),
            gruende=list(v.gruende),
            erledigung=None,
        )
        for v in offene
    ] + [
        ForderungsverjaehrungAusgabe(
            gegenstand=v.eintrag.gegenstand,
            bestandteil=v.eintrag.bestandteil,
            norm=v.eintrag.norm,
            beginn=None,
            ende=None,
            hemmungstage=0,
            neubeginn=None,
            warnen_ab=None,
            fehlt=None,
            hinweise=[],
            gruende=[],
            erledigung=stand.erledigt[v.eintrag.gegenstand],
        )
        for v in stand.verjaehrung
        if v not in offene
    ]


def _ausgabe(blick: BlickAbh, inhalt: Inhalt, stand: Stand, stichtag: date) -> ForderungAusgabe:
    session, bund = blick.session, blick.bund
    return ForderungAusgabe(
        id=inhalt.id,
        stichtag=stichtag,
        schuldner=SchuldnerAusgabe.model_validate(asdict(inhalt.schuldner)),
        bezeichnung=inhalt.bezeichnung,
        rechtsgrund=inhalt.rechtsgrund,
        notiz=inhalt.notiz,
        nicht_lesbar=inhalt.nicht_lesbar,
        vorgaben=_vorgaben(inhalt),
        eroeffnet_am=inhalt.eroeffnet_am,
        irrtuemlich_am=inhalt.irrtuemlich_am,
        zustand=stand.zustand,
        laufende_rate=laufende_rate(inhalt.geltende_ereignisse, stichtag),
        berechnung=None if stand.ergebnis is None else _berechnung(stand.ergebnis),
        verjaehrung=_verjaehrung(stand),
        verjaehrung_hinweis=PFLICHTHINWEIS,
        hinweise=list(stand.hinweise),
        bestandteile=[
            ForderungsbestandteilAusgabe(
                id=b.id,
                kennung=b.kennung,
                bezeichnung=b.bezeichnung,
                nicht_lesbar=b.nicht_lesbar,
                art=b.teil.art,
                betrag=b.teil.betrag,
                entstanden_am=b.teil.entstanden_am,
                faellig_am=b.teil.faellig_am,
                kenntnis_am=b.teil.kenntnis_am,
                zinsregeln=[_zinsregel(r) for r in b.teil.zinsregeln],
                storniert_am=b.storniert_am,
            )
            for b in inhalt.bestandteile
        ],
        ereignisse=[
            ForderungsereignisAusgabe(
                id=e.id,
                typ=e.typ,
                datum=e.datum,
                storniert=e.storniert,
                betrag=e.betrag,
                rate=e.ereignis.rate,
                umfang=e.ereignis.umfang if isinstance(e.ereignis.umfang, Erlassumfang) else None,
                bestandteile=list(e.ereignis.bestandteile),
                versaeumnisurteil=e.ereignis.versaeumnisurteil,
                gericht_land=e.ereignis.gericht_land,
                titel_id=e.ereignis.titel_id,
            )
            for e in inhalt.ereignisse
        ],
        titel=[
            ForderungstitelAusgabe.model_validate(asdict(t))
            for t in titel_der(session, bund, inhalt.id)
        ],
        wiedervorlagen=[
            ForderungswiedervorlageAusgabe.model_validate(asdict(w))
            for w in wiedervorlagen_der(session, bund, [inhalt.id])[inhalt.id]
        ],
        dokumente=[
            ForderungsdokumentAusgabe.model_validate(asdict(d))
            for d in dokumente.dokumente_der(session, bund, inhalt.id)
        ],
    )


@router.get("/forderungen/{forderung_id}")
def lies_forderung(
    forderung_id: uuid.UUID,
    blick: BlickAbh,
    stichtag: Annotated[date | None, Query(description="Ohne Angabe der heutige Tag.")] = None,
) -> ForderungAusgabe:
    """Die Forderung mit offenem Betrag, Rechenweg und Verjährung zum Stichtag."""
    with _fachfehler():
        inhalt = _eine(blick, forderung_id)
        tag = stichtag or heute()
        return _ausgabe(blick, inhalt, rechne(inhalt, tag, blick.stammdaten), tag)


@router.put("/forderungen/{forderung_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_eine_forderung(
    forderung_id: uuid.UUID, eingabe: ForderungAenderung, blick: BlickAbh
) -> None:
    """Schuldner, Texte und Rechenvorgaben ersetzen."""
    with _fachfehler():
        fach.aendere_forderung(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            forderung_id=forderung_id,
            angaben=_kopf(eingabe, eingabe.schuldner_id),
        )


@router.post("/forderungen/{forderung_id}/irrtuemlich")
def schliesse_als_irrtuemlich(forderung_id: uuid.UUID, blick: BlickAbh) -> ForderungGeschlossen:
    """Für eine Forderung, die es nie gab: alle Buchungen stornieren und schließen."""
    with _fachfehler():
        return ForderungGeschlossen(
            stornos=fach.schliesse_irrtuemlich(
                blick.session, person=blick.person, forderung_id=forderung_id
            )
        )


# --- Bestandteile -------------------------------------------------------------------------------


@router.post("/forderungen/{forderung_id}/bestandteile", status_code=status.HTTP_201_CREATED)
def neuer_bestandteil(
    forderung_id: uuid.UUID, eingabe: ForderungsbestandteilEingabe, blick: BlickAbh
) -> Angelegt:
    with _fachfehler():
        return Angelegt(
            id=fach.lege_bestandteil_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                forderung_id=forderung_id,
                angaben=_teil(eingabe),
            )
        )


@router.put(
    "/forderungen/{forderung_id}/bestandteile/{bestandteil_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_einen_bestandteil(
    forderung_id: uuid.UUID,
    bestandteil_id: uuid.UUID,
    eingabe: ForderungsbestandteilAenderung,
    blick: BlickAbh,
) -> None:
    """Bezeichnung, Fälligkeit, Kenntnis und Zinsregeln ersetzen."""
    with _fachfehler():
        fach.aendere_bestandteil(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            forderung_id=forderung_id,
            bestandteil_id=bestandteil_id,
            bezeichnung=eingabe.bezeichnung,
            faellig_am=eingabe.faellig_am,
            kenntnis_am=eingabe.kenntnis_am,
            zinsregeln=_regeln(eingabe.zinsregeln),
        )


@router.post(
    "/forderungen/{forderung_id}/bestandteile/{bestandteil_id}/storno",
    status_code=status.HTTP_204_NO_CONTENT,
)
def storniere_einen_bestandteil(
    forderung_id: uuid.UUID, bestandteil_id: uuid.UUID, blick: BlickAbh
) -> None:
    """Falsch erfassten Bestandteil stornieren; er gilt dann als nie entstanden."""
    with _fachfehler():
        fach.storniere_bestandteil(
            blick.session,
            person=blick.person,
            forderung_id=forderung_id,
            bestandteil_id=bestandteil_id,
        )


# --- Zahlungen und Ereignisse -----------------------------------------------------------------


@router.post("/forderungen/{forderung_id}/zahlungen", status_code=status.HTTP_201_CREATED)
def neue_zahlung(
    forderung_id: uuid.UUID, eingabe: ForderungszahlungEingabe, blick: BlickAbh
) -> Angelegt:
    """Zahlungseingang von Hand erfassen und buchen."""
    with _fachfehler():
        ereignis_id, _ = fach.erfasse_zahlung(
            blick.session,
            person=blick.person,
            forderung_id=forderung_id,
            zahlung=Zahlung(eingabe.datum, geprueft_betrag(eingabe.betrag)),
        )
        return Angelegt(id=ereignis_id)


@router.post(
    "/forderungen/{forderung_id}/zahlungen/{zahlung_id}/storno",
    status_code=status.HTTP_204_NO_CONTENT,
)
def storniere_eine_zahlung(forderung_id: uuid.UUID, zahlung_id: uuid.UUID, blick: BlickAbh) -> None:
    """Falsch erfasste Zahlung stornieren; sie gilt dann als nie geschehen."""
    with _fachfehler():
        fach.storniere_zahlung(
            blick.session, person=blick.person, forderung_id=forderung_id, ereignis_id=zahlung_id
        )


@router.post("/forderungen/{forderung_id}/ereignisse", status_code=status.HTTP_201_CREATED)
def neues_ereignis(
    forderung_id: uuid.UUID, eingabe: ForderungsereignisEingabe, blick: BlickAbh
) -> Angelegt:
    """Ereignis ohne Buchung erfassen, etwa Verzicht, Ratenplan oder Anerkenntnis."""
    with _fachfehler():
        ereignis = Ereignis(
            eingabe.typ,
            eingabe.datum,
            zurueckgegeben=eingabe.zurueckgegeben,
            rate=eingabe.rate,
            umfang=eingabe.umfang,
            betrag=eingabe.betrag,
            bestandteile=tuple(eingabe.bestandteile),
            versaeumnisurteil=eingabe.versaeumnisurteil,
            gericht_land=eingabe.gericht_land,
            titel_id=eingabe.titel_id,
        )
        return Angelegt(
            id=fach.erfasse_ereignis(
                blick.session, person=blick.person, forderung_id=forderung_id, ereignis=ereignis
            )
        )


@router.delete(
    "/forderungen/{forderung_id}/ereignisse/{ereignis_id}", status_code=status.HTTP_204_NO_CONTENT
)
def loesche_ein_ereignis(forderung_id: uuid.UUID, ereignis_id: uuid.UUID, blick: BlickAbh) -> None:
    """Falsch erfasstes Ereignis löschen; eine Zahlung wird stattdessen storniert."""
    with _fachfehler():
        fach.loesche_ereignis(
            blick.session, person=blick.person, forderung_id=forderung_id, ereignis_id=ereignis_id
        )


# --- Titel --------------------------------------------------------------------------------------


@router.post("/forderungen/{forderung_id}/titel", status_code=status.HTTP_201_CREATED)
def neuer_titel(
    forderung_id: uuid.UUID, eingabe: ForderungstitelEingabe, blick: BlickAbh
) -> Angelegt:
    with _fachfehler():
        return Angelegt(
            id=fach.lege_titel_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                forderung_id=forderung_id,
                angaben=Titelangaben(**dict(eingabe)),
            )
        )


@router.put("/forderungen/{forderung_id}/titel/{titel_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_titel(
    forderung_id: uuid.UUID, titel_id: uuid.UUID, eingabe: ForderungstitelEingabe, blick: BlickAbh
) -> None:
    with _fachfehler():
        fach.aendere_titel(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            forderung_id=forderung_id,
            titel_id=titel_id,
            angaben=Titelangaben(**dict(eingabe)),
        )


@router.delete(
    "/forderungen/{forderung_id}/titel/{titel_id}", status_code=status.HTTP_204_NO_CONTENT
)
def loesche_einen_titel(forderung_id: uuid.UUID, titel_id: uuid.UUID, blick: BlickAbh) -> None:
    with _fachfehler():
        fach.loesche_titel(
            blick.session, person=blick.person, forderung_id=forderung_id, titel_id=titel_id
        )


# --- Wiedervorlagen -----------------------------------------------------------------------------


@router.post("/forderungen/{forderung_id}/wiedervorlagen", status_code=status.HTTP_201_CREATED)
def neue_wiedervorlage(
    forderung_id: uuid.UUID, eingabe: ForderungswiedervorlageEingabe, blick: BlickAbh
) -> Angelegt:
    with _fachfehler():
        return Angelegt(
            id=fach.lege_wiedervorlage_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                forderung_id=forderung_id,
                angaben=Wiedervorlageangaben(**dict(eingabe)),
            )
        )


@router.put(
    "/forderungen/{forderung_id}/wiedervorlagen/{wiedervorlage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_eine_wiedervorlage(
    forderung_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    eingabe: ForderungswiedervorlageEingabe,
    blick: BlickAbh,
) -> None:
    """Alle Angaben ersetzen; mit ``erledigt_am`` ist sie erledigt."""
    with _fachfehler():
        fach.aendere_wiedervorlage(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            forderung_id=forderung_id,
            wiedervorlage_id=wiedervorlage_id,
            angaben=Wiedervorlageangaben(**dict(eingabe)),
        )


@router.delete(
    "/forderungen/{forderung_id}/wiedervorlagen/{wiedervorlage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def loesche_eine_wiedervorlage(
    forderung_id: uuid.UUID, wiedervorlage_id: uuid.UUID, blick: BlickAbh
) -> None:
    with _fachfehler():
        fach.loesche_wiedervorlage(
            blick.session,
            person=blick.person,
            forderung_id=forderung_id,
            wiedervorlage_id=wiedervorlage_id,
        )


# --- Dokumente ----------------------------------------------------------------------------------


@router.post("/forderungen/{forderung_id}/dokumente", status_code=status.HTTP_201_CREATED)
def lade_hoch(
    forderung_id: uuid.UUID,
    daten: Annotated[bytes, Body(media_type="application/octet-stream")],
    dateiname: DateinameAbh,
    blick: BlickAbh,
    anmeldung: AngemeldetAbh,
    ablage: DokumentAblage,
) -> Angelegt:
    """PDF, JPEG oder PNG ablegen. Den Namen trägt der Header ``X-Dateiname``, nie die URL."""
    if len(daten) > HOECHSTGROESSE:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "Die Datei ist größer als 20 MiB. Wähle eine kleinere, oder teile sie auf.",
        )
    with _fachfehler():
        return Angelegt(
            id=dokumente.lege_ab(
                blick.session,
                ablage,
                person=blick.person,
                dek=anmeldung.dek,
                forderung_id=forderung_id,
                dateiname=dateiname,
                daten=daten,
            )
        )


@router.put(
    "/forderungen/{forderung_id}/dokumente/{dokument_id}/schriftstueck",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_ein_schriftstueck(
    forderung_id: uuid.UUID,
    dokument_id: uuid.UUID,
    eingabe: ForderungsschriftstueckEingabe,
    blick: BlickAbh,
) -> None:
    """Bezeichnung, Datum des Schreibens und Tag des Versands ersetzen."""
    with _fachfehler():
        dokumente.aendere_schriftstueck(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            forderung_id=forderung_id,
            dokument_id=dokument_id,
            angaben=Schriftstueckangaben(**dict(eingabe)),
        )


@router.get(
    "/forderungen/{forderung_id}/dokumente/{dokument_id}/inhalt",
    response_class=Response,
    responses={200: {"content": {typ: {} for typ in MEDIENTYP.values()}}},
)
def lade_herunter(
    forderung_id: uuid.UUID,
    dokument_id: uuid.UUID,
    blick: BlickAbh,
    anmeldung: AngemeldetAbh,
    ablage: DokumentAblage,
) -> Response:
    """Entschlüsselter Inhalt zum Herunterladen."""
    with _fachfehler():
        dokument, inhalt = dokumente.lies(
            blick.session,
            ablage,
            person=blick.person,
            dek=anmeldung.dek,
            forderung_id=forderung_id,
            dokument_id=dokument_id,
        )
    ersatz = "".join(
        z if 32 <= ord(z) < 127 and z not in '"\\' else "_" for z in dokument.dateiname
    )
    name = quote(dokument.dateiname, safe="")
    return Response(
        content=inhalt,
        media_type=MEDIENTYP[Dateiart(dokument.art)],
        headers={
            "Content-Disposition": f"attachment; filename=\"{ersatz}\"; filename*=UTF-8''{name}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/forderungen/{forderung_id}/dokumente/{dokument_id}", status_code=status.HTTP_204_NO_CONTENT
)
def loesche_ein_dokument(
    forderung_id: uuid.UUID, dokument_id: uuid.UUID, blick: BlickAbh, ablage: DokumentAblage
) -> None:
    """Dokument endgültig löschen; ältere Sicherungen enthalten es bis zu ihrem Ablauf."""
    with _fachfehler():
        dokumente.loesche(
            blick.session,
            ablage,
            person=blick.person,
            forderung_id=forderung_id,
            dokument_id=dokument_id,
        )


# --- Schreiben ----------------------------------------------------------------------------------


@router.get("/forderungen/{forderung_id}/schreiben")
def lies_vorbelegung(forderung_id: uuid.UUID, blick: BlickAbh) -> ForderungsschreibenVorbelegung:
    """Anschrift des Schuldners als Empfänger; änderbar."""
    with _fachfehler():
        schuldner = _eine(blick, forderung_id).schuldner
    return ForderungsschreibenVorbelegung(
        empfaenger=PostanschriftDaten.von(aus_freitext(schuldner.name or "", schuldner.anschrift))
    )


@router.post(
    "/forderungen/{forderung_id}/schreiben/{nummer}",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}, DOCX_TYP: {}},
            "description": "Das Schreiben als PDF oder Word-Dokument zum Herunterladen.",
            "headers": {
                DOKUMENT_HEADER: {
                    "description": "Nur mit ``ablegen``: ID des abgelegten Entwurfs.",
                    "schema": {"type": "string", "format": "uuid"},
                }
            },
        }
    },
)
def erzeuge_schreiben(
    forderung_id: uuid.UUID,
    nummer: Nummer,
    eingabe: ForderungsschreibenEingabe,
    blick: BlickAbh,
    anmeldung: AngemeldetAbh,
    pdf: PdfDienst,
    ablage: OptionaleAblage,
    format: Annotated[Literal["pdf", "docx"], Query()] = "pdf",  # noqa: A002
    ablegen: Annotated[
        bool, Query(description="Das PDF als Entwurf bei den Dokumenten ablegen.")
    ] = False,
) -> Response:
    """Zahlungserinnerung oder Forderungsaufstellung zum Stichtag; auf Wunsch abgelegt."""
    if ablegen and format != "pdf":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Abgelegt wird nur das PDF. Wähle PDF, oder lade das Word-Dokument herunter.",
        )
    tag = eingabe.stichtag or heute()
    with _fachfehler():
        inhalt = _eine(blick, forderung_id)
        stand = rechne(inhalt, tag, blick.stammdaten)
        if stand.ergebnis is None:
            raise NichtMoeglichError(" ".join(stand.hinweise) or fach.GESCHLOSSEN)
        inhalt_word = schreiben.als_word(
            nummer,
            schreiben.kontext(
                nummer,
                inhalt=inhalt,
                ergebnis=stand.ergebnis,
                stichtag=tag,
                heute=heute(),
                angaben=schreiben.Schreibenangaben(
                    absender=eingabe.absender.als_anschrift(),
                    empfaenger=eingabe.empfaenger.als_anschrift(),
                    zahlbar_bis=eingabe.zahlbar_bis,
                    zahlungsweg=eingabe.zahlungsweg,
                ),
            ),
        )
    kopf = {
        "Content-Disposition": f'attachment; filename="{nummer}.{format}"',
        "Cache-Control": "no-store",
    }
    if format == "docx":
        return Response(content=inhalt_word, media_type=DOCX_TYP, headers=kopf)
    if pdf is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "PDF ist nicht eingerichtet. Lade das Schreiben als Word-Dokument herunter.",
        )
    if ablegen and ablage is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            (
                "Für Dokumente ist kein Speicherort eingerichtet. Lade das Schreiben stattdessen "
                "herunter."
            ),
        )
    try:
        ausgabe = pdf.docx_zu_pdf(inhalt_word)
    except PdfError as fehler:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(fehler)) from fehler
    if ablegen and ablage is not None:
        with _fachfehler():
            kopf[DOKUMENT_HEADER] = str(
                dokumente.lege_ab(
                    blick.session,
                    ablage,
                    person=blick.person,
                    dek=anmeldung.dek,
                    forderung_id=forderung_id,
                    dateiname=f"{nummer} Entwurf {heute().isoformat()}.pdf",
                    daten=ausgabe,
                    entwurf=True,
                )
            )
    return Response(content=ausgabe, media_type="application/pdf", headers=kopf)
