# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Kursabrufs unter ``/api/depot/kursabruf`` (Fachkonzept Kap. 5.7, 11.1; E-73, E-75).

Jede Person richtet den Abruf nur für sich ein; einen Weg für andere gibt es nicht, auch nicht
für Verwalter. Einschalten und jede neue Quelle, Adresse oder jeder neue Schlüssel verlangen das
Passwort erneut. ISIN und Suchbegriffe stehen im Inhalt der Anfrage, nie in ihrer URL, damit sie
in keinem Protokoll landen.

Suche, „Kurs testen“ und Abruf geben ihre Datenbankverbindung zurück, bevor sie warten.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.kern.sicherheit import jetzt, pruefe_passwort, schluesselbund_des_benutzers
from app.kern.sprachmodell import Leitung
from app.kern.web.abhaengigkeiten import (
    AngemeldetAbh,
    BlickAbh,
    GeraetAbh,
    PasswortHasherAbh,
    Sitzung,
)
from app.kern.web.chat import AusgangAbh
from app.kern.web.zugang import falsches_passwort
from app.kern.wechselkurse import ADRESSE as EZB_ADRESSE
from app.kern.wechselkurse import hat_zugestimmt
from app.kern.zeit import heute
from app.module.depot import handelsvergleich
from app.module.depot.api.auszuege import oeffne_auszug
from app.module.depot.api.auszuege_schemas import AuszugMitKuerzel
from app.module.depot.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.depot.api.kursabruf_schemas import (
    AbrufAusgabe,
    AbrufPapierAusgabe,
    KursabrufAusgabe,
    KursabrufEingabe,
    KursabrufPapier,
    KursabrufStart,
    KursFundstellen,
    KurskennungEingabe,
    KurskennungGespeichert,
    KursquelleAdresse,
    KurssucheEingabe,
    KurstestAusgabe,
    KurstestEingabe,
    KurstrefferAusgabe,
    KursvergleichAusgabe,
    LetzterAbruf,
)
from app.module.depot.api.schemas import AbgerufeneKurseAusgabe, UmrechnungAusgabe
from app.module.depot.auszug.einlesen import vorgaenge_der_datei
from app.module.depot.auszug.kuerzel import waehrungen
from app.module.depot.bestand import Vorgang, Wertpapierart
from app.module.depot.db import KursquelleZeile, Quellenart
from app.module.depot.fehler import NichtMoeglichError
from app.module.depot.inhalt import lade
from app.module.depot.kursabruf import (
    QUELLEN,
    einrichtung,
    eodhd,
    gemerkt,
    lauf,
)
from app.module.depot.kursabruf.fehler import MELDUNGEN, Abrufart, KursabrufError
from app.module.depot.kursabruf.quelle import Fundstellen, Quellenzugang
from app.module.depot.kursabruf.treffer import ordne

PFAD: Final = "/api/depot/kursabruf"
KENNUNG_FEHLT: Final = "Bitte eine Kennung angeben."
_logger = logging.getLogger(__name__)

router = APIRouter(prefix=PFAD, tags=["depot"], dependencies=[Depends(ohne_zwischenspeicher)])


# --- Stand und Einrichtung ----------------------------------------------------------------------


def _letzter(zeile: KursquelleZeile) -> LetzterAbruf | None:
    if zeile.abruf_am is None or zeile.abruf_ergebnis is None:
        return None
    meldung = None
    if zeile.abruf_ergebnis == Abrufart.WECHSELKURS.value:
        meldung = (
            "Die Wechselkurse der Europäischen Zentralbank (EZB) waren nicht abrufbar. Geholte"
            " Kurse in fremder Währung rechnet der nächste Abruf um."
        )
    elif zeile.abruf_ergebnis in set(Abrufart):
        meldung = MELDUNGEN[Abrufart(zeile.abruf_ergebnis)]
    elif zeile.abruf_offen:
        meldung = "Nicht alle Kurse ließen sich abrufen."
    return LetzterAbruf(am=zeile.abruf_am, offen=zeile.abruf_offen, meldung=meldung)


def _papiere(blick: BlickAbh, quelle: Quellenart) -> list[KursabrufPapier]:
    papiere = lauf.mit_bestand(
        lade(blick.session, person=blick.person, bund=blick.bund, stichtag=heute())
    )
    zugeordnet = einrichtung.kennungen(
        blick.session, bund=blick.bund, quelle=quelle, wertpapier_ids=[p.id for p in papiere]
    )
    ergebnis: list[KursabrufPapier] = []
    for papier in papiere:
        eintrag = zugeordnet.get(papier.id)
        ergebnis.append(
            KursabrufPapier(
                wertpapier_id=papier.id,
                isin=papier.isin,
                name=papier.name,
                anleihe=papier.art is Wertpapierart.ANLEIHE,
                kennung=eintrag.kennung if eintrag else None,
                kennung_name=eintrag.name if eintrag else None,
                boersenplatz=eintrag.boersenplatz if eintrag else None,
                waehrung=eintrag.waehrung if eintrag else None,
            )
        )
    return ergebnis


def _stand(blick: BlickAbh) -> KursabrufAusgabe:
    feste = [KursquelleAdresse(quelle=Quellenart.EODHD, adresse=eodhd.ADRESSE)]
    zeile = blick.session.get(KursquelleZeile, blick.person.benutzer_id)
    if zeile is None:
        return KursabrufAusgabe(
            eingeschaltet=False,
            feste_adressen=feste,
            ezb_adresse=EZB_ADRESSE,
            papiere=[],
        )
    quelle = Quellenart(zeile.quelle)
    try:
        zugang = einrichtung.zugang_der_person(blick.session, blick.person.benutzer_id, blick.bund)
    except NichtMoeglichError:
        zugang = None
    stellen = einrichtung.fundstellen_von(zeile)
    return KursabrufAusgabe(
        eingeschaltet=True,
        feste_adressen=feste,
        ezb_adresse=EZB_ADRESSE,
        quelle=quelle,
        adresse=zugang.adresse if zugang and quelle is Quellenart.EIGENE else None,
        nicht_lesbar=zugang is None,
        schluessel_gespeichert=zeile.schluessel is not None,
        fundstellen=None if stellen is None else KursFundstellen(**asdict(stellen)),
        kann_suchen=QUELLEN[quelle].kann_suchen,
        braucht_kennung=zugang is None or QUELLEN[quelle].braucht_kennung(zugang),
        seit=zeile.angelegt_am,
        faellig=zugang is not None and zeile.abruf_tag != heute(),
        letzter=_letzter(zeile),
        ezb_zugestimmt=hat_zugestimmt(blick.session, blick.person.benutzer_id),
        papiere=_papiere(blick, quelle),
    )


@router.get("")
def stand_des_kursabrufs(blick: BlickAbh) -> KursabrufAusgabe:
    """Eigener Kursabruf und Wertpapiere mit Bestand; ohne Verbindung nach außen."""
    return _stand(blick)


@router.put("")
def schalte_kursabruf_ein(
    eingabe: KursabrufEingabe, blick: BlickAbh, hasher: PasswortHasherAbh, geraet: GeraetAbh
) -> KursabrufAusgabe:
    """Für sich selbst einschalten oder Quelle, Adresse und Schlüssel ersetzen."""
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        blick.session,
        benutzer_id=blick.person.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    if benutzer is None:
        raise falsches_passwort(blick.session)
    stellen = eingabe.fundstellen
    with fachfehler():
        einrichtung.schalte_ein(
            blick.session,
            benutzer_id=benutzer.id,
            bund=blick.bund,
            angaben=einrichtung.Quellenangaben(
                eingabe.quelle,
                eingabe.adresse,
                eingabe.schluessel,
                None if stellen is None else Fundstellen(**stellen.model_dump()),
            ),
            zeitpunkt=zeitpunkt,
        )
    gemerkt.vergiss(benutzer.id)
    return _stand(blick)


@router.put("/fundstellen")
def aendere_fundstellen(eingabe: KursFundstellen, blick: BlickAbh) -> KursabrufAusgabe:
    """Wo Datum, Kurs und Währung stehen; ohne Passwort, weil keine neue Adresse dazukommt."""
    with fachfehler():
        einrichtung.aendere_fundstellen(
            blick.session,
            benutzer_id=blick.person.benutzer_id,
            fundstellen=Fundstellen(**eingabe.model_dump()),
            zeitpunkt=jetzt(),
        )
    return _stand(blick)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def entferne_kursabruf(blick: BlickAbh) -> None:
    """Schlüssel und Einstellungen löschen; Kurse und Zuordnungen bleiben."""
    einrichtung.entferne(blick.session, blick.person.benutzer_id)
    gemerkt.vergiss(blick.person.benutzer_id)


# --- Zuordnung ----------------------------------------------------------------------------------


def _quelle(blick: BlickAbh) -> Quellenart:
    zeile = blick.session.get(KursquelleZeile, blick.person.benutzer_id)
    if zeile is None:
        raise HTTPException(status.HTTP_409_CONFLICT, einrichtung.NICHT_EINGERICHTET)
    return Quellenart(zeile.quelle)


@router.put("/kennungen/{wertpapier_id}")
def ordne_wertpapier_zu(
    wertpapier_id: uuid.UUID, eingabe: KurskennungEingabe, blick: BlickAbh
) -> KurskennungGespeichert:
    """Kennung und Währung eines Wertpapiers bei der eingeschalteten Quelle speichern. Ändern sie
    sich, fragt die Antwort zuerst, was mit den abgerufenen Kursen geschieht."""
    quelle = _quelle(blick)
    bekannt = gemerkt.gemerkter(blick.person.benutzer_id, quelle, eingabe.kennung)
    if bekannt is not None and (bekannt.waehrung or "").upper() != eingabe.waehrung.upper():
        msg = "Die Quelle nennt zu dieser Kennung eine andere Währung. Teste den Kurs noch einmal."
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, msg)
    with fachfehler():
        if eingabe.kennung is None and QUELLEN[quelle].braucht_kennung(
            einrichtung.zugang_der_person(blick.session, blick.person.benutzer_id, blick.bund)
        ):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, KENNUNG_FEHLT)
        antwort = eingabe.abgerufene
        offen = einrichtung.ordne_zu(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            wertpapier_id=wertpapier_id,
            quelle=quelle,
            angaben=einrichtung.Kennungsangaben(**eingabe.model_dump(exclude={"abgerufene"})),
            antwort=(
                None if antwort is None else einrichtung.AntwortZuKursen(**antwort.model_dump())
            ),
        )
    return KurskennungGespeichert(
        gespeichert=offen is None,
        abgerufen=None if offen is None else AbgerufeneKurseAusgabe(**asdict(offen)),
    )


@router.delete("/kennungen/{wertpapier_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_zuordnung(wertpapier_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
        einrichtung.loesche_zuordnung(
            blick.session,
            person=blick.person,
            wertpapier_id=wertpapier_id,
            quelle=_quelle(blick),
        )


# --- Verbindungen nach außen --------------------------------------------------------------------


def eigener_kontext(request: Request, anmeldung: AngemeldetAbh, session: Sitzung) -> lauf.Kontext:
    """Zugang aus der eigenen Einrichtung. Die Datenbankverbindung gibt die Route zurück, bevor
    sie auf die Quelle wartet."""
    bund = schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)
    with fachfehler():
        zugang = einrichtung.zugang_der_person(session, anmeldung.benutzer_id, bund)
    session.commit()
    return lauf.Kontext(
        fabrik=request.app.state.sitzungen,
        benutzer_id=anmeldung.benutzer_id,
        token=anmeldung.token,
        zugang=zugang,
    )


KontextAbh = Annotated[lauf.Kontext, Depends(eigener_kontext)]


@asynccontextmanager
async def _kurze_leitung(
    ausgang: AusgangAbh, zugang: Quellenzugang, was: str
) -> AsyncGenerator[Leitung]:
    """Verbindung für eine Handlung; ein Fehler wird zur Antwort 502 (gesperrte Adresse: 422).

    Das Protokoll nennt nur Art der Quelle, Dauer und Ergebnis (Fachkonzept 11.1).
    """
    beginn = time.monotonic_ns()
    ergebnis = "abgebrochen"
    try:
        async with ausgang.verbinde(lauf.GRENZEN) as leitung:
            yield leitung
        ergebnis = "ok"
    except KursabrufError as fehler:
        ergebnis = fehler.art.value
        code = (
            status.HTTP_422_UNPROCESSABLE_CONTENT
            if fehler.art is Abrufart.ADRESSE
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(code, str(fehler)) from None
    finally:
        dauer = (time.monotonic_ns() - beginn) // 1_000_000
        _logger.info("%s: Quelle %s, Dauer %d ms, Ergebnis %s", was, zugang.quelle, dauer, ergebnis)


@router.post("/suche")
async def suche_kennung(
    eingabe: KurssucheEingabe, kontext: KontextAbh, ausgang: AusgangAbh
) -> list[KurstrefferAusgabe]:
    """Alle Treffer der Quelle zu ISIN, Börsenkürzel oder Name: zuerst die mit Kürzel und Währung
    wie im Auszug, ohne Auszug die in Euro. Gewählt wird nichts."""
    quelle = QUELLEN[kontext.zugang.quelle]
    if not quelle.kann_suchen:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            ("Diese Quelle bietet keine Suche. Gib die Kennung von Hand ein."),
        )
    papier = eingabe.wertpapier_id
    with fachfehler():
        begriff = einrichtung.gepruefter_begriff(eingabe.begriff)
        if papier is not None:
            auszug = await kontext.tue(
                lambda session, wer, bund: waehrungen(
                    session, person=wer, bund=bund, wertpapier_id=papier
                )
            )
        else:
            genannt = set(eingabe.auszug_waehrungen)
            auszug = {begriff: genannt} if genannt else {}
    async with _kurze_leitung(ausgang, kontext.zugang, "Kurssuche") as leitung:
        treffer = await quelle.suche(leitung, kontext.zugang, begriff)
    gemerkt.merke(kontext.benutzer_id, kontext.zugang.quelle, treffer)
    return [
        KurstrefferAusgabe(
            kennung=g.treffer.kennung,
            name=g.treffer.name,
            boersenplatz=g.treffer.boersenplatz,
            waehrung=g.treffer.waehrung,
            isin=g.treffer.isin,
            art=g.treffer.art,
            kuerzel_wie_im_auszug=g.kuerzel_passt,
            waehrung_wie_im_auszug=g.waehrung_passt,
        )
        for g in ordne(treffer, auszug)
    ]


def _handel_im_auszug(auszug: AuszugMitKuerzel) -> tuple[Vorgang, ...]:
    """Raises:
    ImportUngueltigError: wenn sich die Datei nicht lesen lässt.
    """
    return vorgaenge_der_datei(oeffne_auszug(auszug), auszug.vorlage, auszug.kuerzel)


@router.post("/test")
async def teste_kurs(
    eingabe: KurstestEingabe, kontext: KontextAbh, ausgang: AusgangAbh
) -> KurstestAusgabe:
    """Name, Börsenplatz und letzten Kurs zur Kennung zeigen; gespeichert wird davon nichts.

    Nach einer Suche genügt eine Abfrage: Die Währung kommt dann aus dem gemerkten Treffer. Einen
    Kurs in fremder Währung gibt es erst, wenn die Person dem Laden der Wechselkurse zugestimmt hat.
    Weicht der Kurs auffällig vom letzten Kauf oder Verkauf ab, steht das dabei (E-81); mit
    ``auszug`` zählen die Zeilen der Datei mit. Lässt sie sich nicht lesen, wird nichts abgefragt.
    """
    with fachfehler():
        aus_datei = (
            ()
            if eingabe.auszug is None
            else await asyncio.to_thread(_handel_im_auszug, eingabe.auszug)
        )
        kennung = einrichtung.gepruefte_kennung(eingabe.kennung) if eingabe.kennung else None
        if kennung is None and QUELLEN[kontext.zugang.quelle].braucht_kennung(kontext.zugang):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, KENNUNG_FEHLT)
        papier = await kontext.tue(
            lambda session, wer, _: lauf.papier_zum_testen(
                session, wer, eingabe.wertpapier_id, kennung
            )
        )
    async with _kurze_leitung(ausgang, kontext.zugang, "Kurstest") as leitung:
        probe = await lauf.teste(kontext, ausgang, leitung, papier)
    kurs, tag = probe.kurs, probe.tag
    auffaellig = None
    if kurs is not None and tag is not None:
        with fachfehler():
            auffaellig = await kontext.tue(
                lambda session, wer, bund: handelsvergleich.pruefe(
                    session,
                    person=wer,
                    bund=bund,
                    wertpapier_id=eingabe.wertpapier_id,
                    kurs=kurs.kurs,
                    kurstag=tag,
                    datei=aus_datei,
                )
            )
    return KurstestAusgabe(
        name=probe.name,
        boersenplatz=probe.boersenplatz,
        waehrung=probe.waehrung,
        andere_isin=probe.andere_isin,
        tag=probe.tag,
        kurs=None if kurs is None else kurs.kurs,
        vorlaeufig=kurs is not None and kurs.vorlaeufig,
        umrechnung=None
        if kurs is None or kurs.umrechnung is None
        else UmrechnungAusgabe(**asdict(kurs.umrechnung)),
        zustimmung_noetig=kurs is None and probe.ohne_wechselkurs is None,
        ohne_wechselkurs=probe.ohne_wechselkurs,
        auffaellig=None if auffaellig is None else KursvergleichAusgabe(**asdict(auffaellig)),
    )


@router.post("")
async def rufe_kurse_ab(
    eingabe: KursabrufStart, kontext: KontextAbh, ausgang: AusgangAbh
) -> AbrufAusgabe:
    """Fehlende Tagesschlusskurse holen. Beim Öffnen geschieht das je Tag höchstens einmal."""
    with fachfehler():
        abruf = await lauf.rufe_ab(kontext, ausgang, eingabe.anlass)
    return AbrufAusgabe(
        papiere=[AbrufPapierAusgabe(**asdict(p)) for p in abruf.papiere],
        neue_kurse=abruf.neue_kurse,
        verworfen=abruf.verworfen,
        unlesbar=abruf.unlesbar,
        meldung=abruf.meldung,
        ezb_meldung=abruf.ezb_meldung,
    )
