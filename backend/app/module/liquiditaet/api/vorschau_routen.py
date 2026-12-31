# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen der Liquiditätsvorschau unter ``/api/liquiditaet`` (Fachkonzept Kap. 4.5, 5.6; E-69).

Posten, Einstellung, Vorschau und „Was wäre, wenn“. Jede Person sieht nur das Eigene, in jeder
Betriebsart. Der MCP-Server und der Chat haben hierauf keinen Zugriff.
"""

import uuid
from collections.abc import Generator
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Response, status

from app.kern.austausch import ZAHLUNGSPLAENE, Zahlungsrichtung
from app.kern.web import BlickAbh
from app.kern.zeit import heute
from app.module.liquiditaet.api.schemas import (
    Angelegt,
    DoppelungAusgabe,
    EinstellungAusgabe,
    EinstellungEingabe,
    GeldbestandAusgabe,
    MonatAusgabe,
    PostenAusgabe,
    PostenEingabe,
    PostenvorschlagAusgabe,
    QuelleAusgabe,
    SchrittAusgabe,
    Tiefpunkt,
    UnklarerStartbestand,
    VorschauAusgabe,
    ZusatzEingabe,
)
from app.module.liquiditaet.db import BEZEICHNUNG_LAENGE, Postenrichtung
from app.module.liquiditaet.posten import (
    Postenangaben,
    PostenUnbekanntError,
    PostenUngueltigError,
    aendere_posten,
    lege_posten_an,
    loesche_posten,
    posten,
)
from app.module.liquiditaet.rechnung import (
    RICHTUNG,
    Einstellung,
    Ergebnis,
    Zusatz,
    berechne,
    geldbestaende,
    lies_einstellung,
    setze_einstellung,
)
from app.module.liquiditaet.vorschau import fasse_zusammen
from app.module.liquiditaet.vorschlaege import postenvorschlaege

router = APIRouter(prefix="/api/liquiditaet", tags=["liquiditaet"])


@contextmanager
def _fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; keine Meldung nennt Werte."""
    try:
        yield
    except PostenUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except PostenUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler


def _angaben(eingabe: PostenEingabe) -> Postenangaben:
    return Postenangaben(
        bezeichnung=eingabe.bezeichnung,
        richtung=eingabe.richtung,
        betrag=eingabe.betrag,
        rhythmus=eingabe.rhythmus,
        beginn=eingabe.beginn,
        ende=eingabe.ende,
    )


@router.get("/posten")
def liste_posten(blick: BlickAbh, antwort: Response) -> list[PostenAusgabe]:
    """Die eigenen regelmäßigen Einnahmen und Ausgaben, Einnahmen zuerst."""
    antwort.headers["Cache-Control"] = "no-store"
    return [
        PostenAusgabe(
            id=p.id,
            bezeichnung=p.bezeichnung,
            nicht_lesbar=p.nicht_lesbar,
            richtung=p.richtung,
            betrag=p.betrag,
            rhythmus=p.rhythmus,
            beginn=p.beginn,
            ende=p.ende,
        )
        for p in posten(blick.session, person=blick.person, bund=blick.bund)
    ]


@router.get("/posten/vorschlaege")
def liste_postenvorschlaege(blick: BlickAbh, antwort: Response) -> list[PostenvorschlagAusgabe]:
    """Was sich in den eigenen Umsätzen wiederholt und in der Vorschau noch fehlt."""
    antwort.headers["Cache-Control"] = "no-store"
    return [
        PostenvorschlagAusgabe(
            bezeichnung=v.zahlung.bezeichnung[:BEZEICHNUNG_LAENGE],
            richtung=RICHTUNG[v.zahlung.richtung],
            betrag=v.zahlung.betrag,
            schwankt=v.zahlung.schwankt,
            rhythmus=v.zahlung.rhythmus,
            beginn=v.zahlung.zuletzt,
            quelle=v.quelle_name,
        )
        for v in postenvorschlaege(blick)
    ]


@router.post("/posten", status_code=status.HTTP_201_CREATED)
def neuer_posten(eingabe: PostenEingabe, blick: BlickAbh) -> Angelegt:
    """Einen Posten anlegen; nur die anlegende Person sieht ihn."""
    with _fachfehler():
        return Angelegt(
            id=lege_posten_an(
                blick.session, person=blick.person, bund=blick.bund, angaben=_angaben(eingabe)
            )
        )


@router.put("/posten/{posten_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_posten(posten_id: uuid.UUID, eingabe: PostenEingabe, blick: BlickAbh) -> None:
    """Alle Angaben eines eigenen Postens ersetzen."""
    with _fachfehler():
        aendere_posten(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            posten_id=posten_id,
            angaben=_angaben(eingabe),
        )


@router.delete("/posten/{posten_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_posten(posten_id: uuid.UUID, blick: BlickAbh) -> None:
    """Einen eigenen Posten löschen."""
    with _fachfehler():
        loesche_posten(blick.session, person=blick.person, posten_id=posten_id)


@router.get("/einstellung")
def zeige_einstellung(blick: BlickAbh, antwort: Response) -> EinstellungAusgabe:
    """Puffer, Startbestand und Quellen, dazu alle wählbaren Konten mit ihrem Stand von heute."""
    antwort.headers["Cache-Control"] = "no-store"
    einstellung = lies_einstellung(blick.session, blick.person)
    return EinstellungAusgabe(
        puffer=einstellung.puffer,
        startbestand=einstellung.startbestand,
        startbestand_am=einstellung.startbestand_am,
        geldbestaende=[
            GeldbestandAusgabe(
                kennung=b.kennung,
                quelle_name=b.quelle_name,
                bezeichnung=b.bezeichnung,
                betrag=b.betrag,
                unklar=b.unklar,
                teil_von=b.teil_von,
                gewaehlt=b.kennung in einstellung.geldbestaende,
            )
            for b in geldbestaende(blick, heute(), einstellung.geldbestaende)
        ],
        quellen=[
            QuelleAusgabe(
                kennung=q.kennung,
                name=q.name,
                richtung=Postenrichtung.EINNAHME
                if q.richtung is Zahlungsrichtung.EINGANG
                else Postenrichtung.AUSGABE,
                eingeschaltet=einstellung.nutzt(q),
            )
            for q in ZAHLUNGSPLAENE.alle()
        ],
    )


@router.put("/einstellung", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einstellung(eingabe: EinstellungEingabe, blick: BlickAbh) -> None:
    """Die eigene Einstellung ersetzen."""
    with _fachfehler():
        setze_einstellung(
            blick,
            Einstellung(
                puffer=eingabe.puffer,
                startbestand=eingabe.startbestand,
                startbestand_am=eingabe.startbestand_am,
                geldbestaende=tuple(eingabe.geldbestaende),
                quellen_ein=tuple(eingabe.quellen_ein),
                quellen_aus=tuple(eingabe.quellen_aus),
            ),
        )


@router.get("/vorschau")
def zeige_vorschau(blick: BlickAbh, antwort: Response) -> VorschauAusgabe:
    """Die eigene Vorschau ab heute über zwölf volle Monate mit Rechenweg."""
    antwort.headers["Cache-Control"] = "no-store"
    return _ausgabe(berechne(blick))


@router.post("/vorschau/was-waere-wenn")
def was_waere_wenn(eingabe: ZusatzEingabe, blick: BlickAbh, antwort: Response) -> VorschauAusgabe:
    """Dieselbe Vorschau mit einer zusätzlichen Zahlung. Gespeichert wird nichts."""
    antwort.headers["Cache-Control"] = "no-store"
    with _fachfehler():
        zusatz = Zusatz(
            richtung=eingabe.richtung,
            betrag=eingabe.betrag,
            rhythmus=eingabe.rhythmus,
            beginn=eingabe.beginn,
            ende=eingabe.ende,
        )
        ergebnis = berechne(blick, zusatz=zusatz)
    return _ausgabe(ergebnis)


def _ausgabe(e: Ergebnis) -> VorschauAusgabe:
    v = e.vorschau
    start = e.startbestand
    namen = {q.kennung: q.name for q in ZAHLUNGSPLAENE.alle()}
    return VorschauAusgabe(
        leer=e.leer,
        stichtag=v.stichtag,
        startbestand=v.startbestand,
        ohne_startbestand=e.ohne_startbestand,
        fehlende_bestaende=start.fehlend,
        bestaende_ohne_kurs=start.ohne_kurs,
        startbestand_unklar=UnklarerStartbestand(
            namen=[b.bezeichnung for b in start.unklar], betrag=start.unklarer_betrag
        )
        if start.unklar
        else None,
        puffer=e.puffer,
        frei_je_monat=v.frei_je_monat,
        niedrigster=Tiefpunkt(betrag=v.niedrigster, tag=v.niedrigster_am),
        niedrigster_ohne_puffer=v.niedrigster_ohne_puffer,
        monate=[
            MonatAusgabe(
                von=m.von,
                bis=m.bis,
                voll=m.voll,
                einnahmen=m.einnahmen,
                ausgaben=m.ausgaben,
                ueberschuss=m.ueberschuss,
                stand=m.stand,
            )
            for m in v.monate
        ],
        schritte=[
            SchrittAusgabe(
                von=z.von,
                bis=z.bis,
                anzahl=z.anzahl,
                richtung=z.richtung,
                betrag=z.summe,
                herkunft=z.herkunft,
                quelle=None if z.quelle is None else namen[z.quelle],
                stand=z.stand,
            )
            for z in fasse_zusammen(v.schritte)
        ],
        hinweis=e.hinweis,
        doppelungen=[
            DoppelungAusgabe(posten=d.posten, quelle=d.quelle_name, herkunft=d.herkunft)
            for d in e.doppelungen
        ],
    )
