# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Verbindlichkeiten unter ``/api/verbindlichkeiten``.

Die Routen speichern über das Paket ``akten`` und berechnen bei jeder Abfrage neu (E-21):
Zinsen und Anrechnung, Fristen, Verjährung und Status. Gespeichert wird davon nichts.
"""

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.kern.import_ import (
    LaufAbgeschlossenError,
    LaufUnbekanntError,
    ZeileNichtBuchbarError,
    ZeileUnbekanntError,
)
from app.kern.ledger import EingabeUngueltigError as LedgerEingabeError
from app.kern.ledger import KontoBelegtError, StornoNichtMoeglichError
from app.kern.stammdaten import StammdatenError
from app.kern.web import (
    AngemeldetAbh,
    HaushaltId,
    OptionaleAblage,
    Sitzung,
    Stammdaten,
    StammdatenAbh,
)
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    AblageFehltError,
    AkteGesperrtError,
    AkteHatBuchungenError,
    Akteninhalt,
    AkteUnbekanntError,
    EreignisUnbekanntError,
    GlaeubigerUnbekanntError,
    IrrtuemlichNichtMoeglichError,
    akten,
    erfasse_ereignis,
    erfasse_zahlung,
    irrtuemlich,
    lade_akte,
    lege_akte_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
    loesche_akte,
    loesche_ereignis,
    loeschung,
    schliesse_irrtuemlich,
    storniere_zahlung,
    von_der_datenbank_gesperrt,
)
from app.module.verbindlichkeiten.akten.irrtuemlich import GESPERRT
from app.module.verbindlichkeiten.api.schemas import (
    AbschnittAusgabe,
    AkteDetail,
    AkteEingabe,
    AktenZeile,
    Angelegt,
    AufgabeAusgabe,
    Berechnung,
    Bestaetigt,
    BestaetigungEingabe,
    BestandteilAusgabe,
    BestandteilEingabe,
    EreignisAusgabe,
    EreignisEingabe,
    FristAusgabe,
    GlaeubigerAusgabe,
    GlaeubigerEingabe,
    IrrtuemlichAusgabe,
    LoeschungAusgabe,
    Parameter,
    StatusAusgabe,
    TrefferAusgabe,
    VerjaehrungAusgabe,
    VorschlagAusgabe,
    ZahlungEingabe,
    ZinsregelSchema,
)
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.db import Glaeubiger
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    EingabeUngueltigError,
    Ereignis,
    Zahlung,
    Zinsregel,
)
from app.module.verbindlichkeiten.fristen import fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import (
    Statusergebnis,
    irrtuemlich_am,
    status_berechnen,
    status_irrtuemlich,
)
from app.module.verbindlichkeiten.verjaehrung import PFLICHTHINWEIS, verjaehrung_berechnen
from app.module.verbindlichkeiten.zuordnung import Zuordnung, bestaetige, vorschlaege

OHNE_BUNDESLAND: Final = (
    "Bundesland des Haushalts fehlt: ohne Feiertage keine Fristen und keine Verjährung."
)

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten"])

Stichtag = Annotated[date | None, Query(description="Stichtag; ohne Angabe heute")]


@contextmanager
def _fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; die Meldungen nennen keine Personendaten."""
    try:
        yield
    except (
        AkteUnbekanntError,
        EreignisUnbekanntError,
        GlaeubigerUnbekanntError,
        LaufUnbekanntError,
        ZeileUnbekanntError,
    ) as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except (
        AkteGesperrtError,
        AkteHatBuchungenError,
        IrrtuemlichNichtMoeglichError,
        StornoNichtMoeglichError,
        KontoBelegtError,
        LaufAbgeschlossenError,
        ZeileNichtBuchbarError,
    ) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except (EingabeUngueltigError, LedgerEingabeError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except AblageFehltError as fehler:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(fehler)) from fehler
    except DBAPIError as fehler:
        # Eine gleichzeitige Transaktion hat die Akte inzwischen geschlossen (Migration 0013).
        if von_der_datenbank_gesperrt(fehler):
            raise HTTPException(status.HTTP_409_CONFLICT, GESPERRT) from fehler
        raise


# --- Gläubiger ----------------------------------------------------------------------------------


@router.get("/glaeubiger")
def liste_glaeubiger(session: Sitzung, haushalt_id: HaushaltId) -> list[GlaeubigerAusgabe]:
    zeilen = session.scalars(
        select(Glaeubiger).where(Glaeubiger.haushalt_id == haushalt_id).order_by(Glaeubiger.name)
    )
    return [GlaeubigerAusgabe(id=g.id, name=g.name) for g in zeilen]


@router.post("/glaeubiger", status_code=status.HTTP_201_CREATED)
def neuer_glaeubiger(
    eingabe: GlaeubigerEingabe, session: Sitzung, anmeldung: AngemeldetAbh
) -> Angelegt:
    with _fachfehler():
        return Angelegt(
            id=lege_glaeubiger_an(
                session,
                haushalt_id=anmeldung.haushalt_id,
                angelegt_von=anmeldung.benutzer_id,
                **eingabe.model_dump(),
            )
        )


# --- Akten --------------------------------------------------------------------------------------


@router.get("/akten")
def liste_akten(
    session: Sitzung,
    haushalt_id: HaushaltId,
    stammdaten: StammdatenAbh,
    stichtag: Stichtag = None,
    auch_irrtuemliche: Annotated[
        bool, Query(description="Auch als irrtümlich angelegt geschlossene Akten (E-46)")
    ] = False,
) -> list[AktenZeile]:
    """Akten des Haushalts mit Status und Restschuld zum Stichtag.

    Als irrtümlich angelegt geschlossene Akten fehlen, außer mit ``auch_irrtuemliche``; sie
    haben keine Restschuld (E-46).
    """
    tag = stichtag or heute()
    zeilen: list[AktenZeile] = []
    for kopf in akten(session, haushalt_id=haushalt_id, auch_irrtuemliche=auch_irrtuemliche):
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=kopf.id)
        try:
            if irrtuemlich_am(inhalt.ereignisse, tag) is not None:
                akte_status, restschuld = status_irrtuemlich().status, None
            else:
                ergebnis = _berechne(inhalt, tag, stammdaten)
                akte_status = status_berechnen(inhalt.ereignisse, tag, ergebnis).status
                restschuld = ergebnis.gesamt
        except StammdatenError:
            akte_status, restschuld = None, None
        zeilen.append(
            AktenZeile(
                id=kopf.id,
                glaeubiger_name=kopf.glaeubiger_name,
                aktenzeichen_glaeubiger=kopf.aktenzeichen_glaeubiger,
                angelegt_am=kopf.angelegt_am,
                status=akte_status,
                restschuld=restschuld,
                irrtuemlich=kopf.irrtuemlich,
            )
        )
    return zeilen


@router.post("/akten", status_code=status.HTTP_201_CREATED)
def neue_akte(eingabe: AkteEingabe, session: Sitzung, anmeldung: AngemeldetAbh) -> Angelegt:
    with _fachfehler():
        p = eingabe.parameter
        parameter = Aktenparameter(
            anrechnung=p.anrechnung,
            reihenfolge=tuple(p.reihenfolge) if p.reihenfolge is not None else None,
            tageszaehlung=p.tageszaehlung,
            zinsbeginn=p.zinsbeginn,
            zahltag=p.zahltag,
            teilung=p.teilung,
            teilungstage=frozenset(p.teilungstage),
        )
        akte_id = lege_akte_an(
            session,
            haushalt_id=anmeldung.haushalt_id,
            eigentuemer_id=anmeldung.benutzer_id,
            glaeubiger_id=eingabe.glaeubiger_id,
            parameter=parameter,
            verbraucherdarlehen=eingabe.verbraucherdarlehen,
            aktenzeichen_glaeubiger=eingabe.aktenzeichen_glaeubiger,
        )
    return Angelegt(id=akte_id)


@router.get("/akten/{akte_id}")
def lies_akte(
    akte_id: uuid.UUID,
    session: Sitzung,
    haushalt_id: HaushaltId,
    stammdaten: StammdatenAbh,
    stichtag: Stichtag = None,
) -> AkteDetail:
    """Akte mit Berechnung, Fristen, Verjährung und Status zum Stichtag."""
    with _fachfehler():
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        was = loeschung(session, haushalt_id=haushalt_id, akte_id=akte_id)
        irrtum = irrtuemlich(session, haushalt_id=haushalt_id, akte_id=akte_id)
    return _detail(
        inhalt,
        stichtag or heute(),
        stammdaten,
        LoeschungAusgabe(
            moeglich=was.moeglich,
            ereignisse=was.ereignisse,
            dokumente=was.dokumente,
            glaeubiger=was.glaeubiger,
        ),
        IrrtuemlichAusgabe(
            geschlossen=irrtum.geschlossen,
            moeglich=irrtum.moeglich,
            stornos=irrtum.stornos,
            grund=irrtum.grund,
        ),
    )


@router.delete("/akten/{akte_id}", status_code=status.HTTP_204_NO_CONTENT)
def entferne_akte(
    akte_id: uuid.UUID, session: Sitzung, haushalt_id: HaushaltId, ablage: OptionaleAblage
) -> None:
    """Akte ohne Buchungen endgültig löschen, mit Ereignissen und Dokumenten (E-45).

    Eine Akte mit Buchungen wird nicht gelöscht (409); sie wird mit dem Ereignis
    ``akte_geschlossen`` geschlossen oder als irrtümlich angelegt (E-46).
    """
    with _fachfehler():
        loesche_akte(session, ablage, haushalt_id=haushalt_id, akte_id=akte_id)


@router.post("/akten/{akte_id}/irrtuemlich", status_code=status.HTTP_204_NO_CONTENT)
def schliesse_als_irrtuemlich(
    akte_id: uuid.UUID, session: Sitzung, haushalt_id: HaushaltId
) -> None:
    """Akte als irrtümlich angelegt schließen (Kap. 6, E-46).

    In einer Transaktion werden alle noch nicht stornierten Buchungen der Akte storniert, dann
    wird das Ereignis ``akte_irrtuemlich`` erfasst. Nicht möglich (409) mit einer
    Festschreibung (E-28), ohne Buchungen (dann löschen, E-45) und ein zweites Mal.
    """
    with _fachfehler():
        schliesse_irrtuemlich(session, haushalt_id=haushalt_id, akte_id=akte_id, heute=heute())


@router.post("/akten/{akte_id}/bestandteile", status_code=status.HTTP_201_CREATED)
def neuer_bestandteil(
    akte_id: uuid.UUID, eingabe: BestandteilEingabe, session: Sitzung, haushalt_id: HaushaltId
) -> Angelegt:
    with _fachfehler():
        lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        bestandteil = Bestandteil(
            eingabe.kennung,
            eingabe.art,
            eingabe.betrag,
            [
                Zinsregel(r.typ, ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz)
                for r in eingabe.zinsregeln
            ],
            eingabe.entstanden_am,
            faellig_am=eingabe.faellig_am,
            kenntnis_am=eingabe.kenntnis_am,
        )
        return Angelegt(id=lege_bestandteil_an(session, akte_id=akte_id, bestandteil=bestandteil))


@router.post("/akten/{akte_id}/ereignisse", status_code=status.HTTP_201_CREATED)
def neues_ereignis(
    akte_id: uuid.UUID, eingabe: EreignisEingabe, session: Sitzung, haushalt_id: HaushaltId
) -> Angelegt:
    with _fachfehler():
        lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        ereignis = Ereignis(
            eingabe.typ,
            eingabe.datum,
            versaeumnisurteil=eingabe.versaeumnisurteil,
            bekanntgabe_am=eingabe.bekanntgabe_am,
            gericht_land=eingabe.gericht_land,
            rate=eingabe.rate,
            dr_aktenzeichen=eingabe.dr_aktenzeichen,
            gerichtsvollzieher=eingabe.gerichtsvollzieher,
        )
        return Angelegt(id=erfasse_ereignis(session, akte_id=akte_id, ereignis=ereignis))


@router.delete("/akten/{akte_id}/ereignisse/{ereignis_id}", status_code=status.HTTP_204_NO_CONTENT)
def entferne_ereignis(
    akte_id: uuid.UUID, ereignis_id: uuid.UUID, session: Sitzung, haushalt_id: HaushaltId
) -> None:
    with _fachfehler():
        lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        loesche_ereignis(session, akte_id=akte_id, ereignis_id=ereignis_id)


@router.post("/akten/{akte_id}/zahlungen", status_code=status.HTTP_201_CREATED)
def neue_zahlung(
    akte_id: uuid.UUID, eingabe: ZahlungEingabe, session: Sitzung, haushalt_id: HaushaltId
) -> Angelegt:
    with _fachfehler():
        lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        zahlung = Zahlung(eingabe.datum, eingabe.betrag)
        return Angelegt(id=erfasse_zahlung(session, akte_id=akte_id, zahlung=zahlung))


@router.post(
    "/akten/{akte_id}/zahlungen/{ereignis_id}/storno", status_code=status.HTTP_204_NO_CONTENT
)
def storno(
    akte_id: uuid.UUID, ereignis_id: uuid.UUID, session: Sitzung, haushalt_id: HaushaltId
) -> None:
    """Falsch erfasste Zahlung stornieren (Kap. 4.1); sie gilt danach als nie geschehen."""
    with _fachfehler():
        lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        storniere_zahlung(session, akte_id=akte_id, ereignis_id=ereignis_id)


# --- Import: Zuordnung und Bestätigung (Kap. 8) -------------------------------------------------


@router.get("/import/laeufe/{lauf_id}/vorschlaege")
def liste_vorschlaege(
    lauf_id: uuid.UUID, session: Sitzung, haushalt_id: HaushaltId
) -> list[VorschlagAusgabe]:
    """Zuordnungsvorschläge für die offenen Zeilen eines Importlaufs (Kap. 8, Schritt 4)."""
    with _fachfehler():
        return [
            VorschlagAusgabe(
                zeile_id=v.zeile_id,
                vorgeschlagene_akte_id=v.vorschlag.akte_id,
                treffer=[
                    TrefferAusgabe(akte_id=t.akte_id, gruende=list(t.gruende))
                    for t in v.vorschlag.treffer
                ],
            )
            for v in vorschlaege(session, haushalt_id, lauf_id)
        ]


@router.post("/import/zeilen/{zeile_id}/bestaetigung", status_code=status.HTTP_201_CREATED)
def bestaetige_zeile(
    zeile_id: uuid.UUID, eingabe: BestaetigungEingabe, session: Sitzung, haushalt_id: HaushaltId
) -> Bestaetigt:
    """Zuordnung bestätigen: je Akte eine Zahlung buchen (Kap. 8, Schritte 5 und 6)."""
    with _fachfehler():
        ereignisse = bestaetige(
            session,
            haushalt_id=haushalt_id,
            zeile_id=zeile_id,
            zuordnungen=[Zuordnung(z.akte_id, z.betrag) for z in eingabe.zuordnungen],
            duplikat_bestaetigt=eingabe.duplikat_bestaetigt,
        )
        return Bestaetigt(ereignisse=ereignisse)


# --- Auswertung ---------------------------------------------------------------------------------


def _berechne(inhalt: Akteninhalt, stichtag: date, stammdaten: Stammdaten) -> Ergebnis:
    return berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, stichtag, stammdaten.basiszinsreihe
    )


def _detail(
    inhalt: Akteninhalt,
    stichtag: date,
    stammdaten: Stammdaten,
    loeschung: LoeschungAusgabe,
    irrtum: IrrtuemlichAusgabe,
) -> AkteDetail:
    """Inhalt mit Berechnung, Fristen, Verjährung und Status zum ``stichtag``.

    Ab dem Tag, an dem die Akte als irrtümlich angelegt geschlossen wurde, wird nichts mehr
    berechnet: keine Restschuld, keine Fristen, keine Verjährung, Status ``geschlossen``
    (E-46). Alle ihre Buchungen sind storniert.
    """
    hinweise: list[str] = []
    ergebnis: Ergebnis | None = None
    fristen: list[FristAusgabe] | None = None
    verjaehrung: list[VerjaehrungAusgabe] | None = None
    irrtuemlich_geschlossen = irrtuemlich_am(inhalt.ereignisse, stichtag) is not None
    if irrtuemlich_geschlossen:
        fristen, verjaehrung = [], []
    else:
        try:
            ergebnis = _berechne(inhalt, stichtag, stammdaten)
        except StammdatenError as fehler:
            hinweise.append(f"Keine Berechnung: {fehler}")

    land = inhalt.haushalt_land
    if irrtuemlich_geschlossen:
        pass
    elif land is None:
        hinweise.append(OHNE_BUNDESLAND)
    else:
        try:
            gefunden, warnungen = fristen_aus_ereignissen(
                inhalt.ereignisse, stammdaten.feiertage, land
            )
            fristen = [
                FristAusgabe(
                    name=f.name,
                    norm=f.norm,
                    ausloeser=f.ausloeser.typ,
                    ende=f.ende,
                    art=f.art,
                    warnstufen=list(f.warnstufen),
                    hinweis=f.hinweis,
                )
                for f in gefunden
            ]
            hinweise.extend(w.text for w in warnungen)
        except StammdatenError as fehler:
            hinweise.append(f"Keine Fristen: {fehler}")
        if ergebnis is not None:
            try:
                v = verjaehrung_berechnen(
                    inhalt.bestandteile,
                    inhalt.ereignisse,
                    stichtag,
                    stammdaten.feiertage,
                    land,
                    verbraucherdarlehen=inhalt.verbraucherdarlehen,
                    abschnitte=ergebnis.abschnitte,
                    anrechnungen=ergebnis.anrechnungen,
                )
                verjaehrung = [
                    VerjaehrungAusgabe(
                        gegenstand=e.gegenstand,
                        bestandteil=e.bestandteil,
                        fall=e.fall,
                        norm=e.norm,
                        beginn=e.beginn,
                        ende=e.ende,
                        hemmungstage=e.hemmungstage,
                        neubeginn=e.neubeginn,
                        warnstufen=list(e.warnstufen),
                        hinweise=list(e.hinweise),
                    )
                    for e in v.eintraege
                ]
                hinweise.extend(v.warnungen)
            except StammdatenError as fehler:
                hinweise.append(f"Keine Verjährung: {fehler}")

    akte_status: StatusAusgabe | None = None
    berechnung: Berechnung | None = None
    s: Statusergebnis | None = None
    if irrtuemlich_geschlossen:
        s = status_irrtuemlich()
    elif ergebnis is not None:
        s = status_berechnen(inhalt.ereignisse, stichtag, ergebnis)
    if s is not None:
        akte_status = StatusAusgabe(
            status=s.status,
            merkmale=sorted(s.merkmale),
            aufgaben=[
                AufgabeAusgabe(
                    typ=a.typ,
                    norm=a.norm,
                    faellig_ab=a.faellig_ab,
                    erledigt_am=a.erledigt_am,
                    information=a.information,
                )
                for a in s.aufgaben
            ],
            ausgeglichen_am=s.ausgeglichen_am,
            hinweise=list(s.hinweise),
            warnungen=list(s.warnungen),
        )
    if ergebnis is not None:
        berechnung = Berechnung(
            hauptforderung=ergebnis.hauptforderung,
            zinsen=ergebnis.zinsen,
            kosten=ergebnis.kosten,
            restschuld=ergebnis.gesamt,
            ueberzahlung=ergebnis.ueberzahlung,
            abschnitte=[
                AbschnittAusgabe(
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
        )

    p = inhalt.parameter
    return AkteDetail(
        id=inhalt.kopf.id,
        stichtag=stichtag,
        glaeubiger_id=inhalt.kopf.glaeubiger_id,
        glaeubiger_name=inhalt.kopf.glaeubiger_name,
        aktenzeichen_glaeubiger=inhalt.kopf.aktenzeichen_glaeubiger,
        verbraucherdarlehen=inhalt.verbraucherdarlehen,
        parameter=Parameter(
            anrechnung=p.anrechnung,
            reihenfolge=list(p.reihenfolge) if p.reihenfolge is not None else None,
            tageszaehlung=p.tageszaehlung,
            zinsbeginn=p.zinsbeginn,
            zahltag=p.zahltag,
            teilung=p.teilung,
            teilungstage=sorted(p.teilungstage),
        ),
        bestandteile=[
            BestandteilAusgabe(
                kennung=b.kennung,
                art=b.art,
                betrag=b.betrag,
                entstanden_am=b.entstanden_am,
                faellig_am=b.faellig_am,
                kenntnis_am=b.kenntnis_am,
                zinsregeln=[
                    ZinsregelSchema(
                        typ=r.typ, ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz
                    )
                    for r in b.zinsregeln
                ],
            )
            for b in inhalt.bestandteile
        ],
        ereignisse=[
            EreignisAusgabe(
                id=e.id,
                typ=e.ereignis.typ,
                datum=e.ereignis.datum,
                versaeumnisurteil=e.ereignis.versaeumnisurteil,
                bekanntgabe_am=e.ereignis.bekanntgabe_am,
                gericht_land=e.ereignis.gericht_land,
                betrag=e.betrag,
                rate=e.ereignis.rate,
                dr_aktenzeichen=e.ereignis.dr_aktenzeichen,
                gerichtsvollzieher=e.ereignis.gerichtsvollzieher,
                storniert=e.storniert,
            )
            for e in inhalt.erfasst
        ],
        berechnung=berechnung,
        fristen=fristen,
        verjaehrung=verjaehrung,
        verjaehrung_pflichthinweis=PFLICHTHINWEIS,
        status=akte_status,
        hinweise=hinweise,
        loeschung=loeschung,
        irrtuemlich=irrtum,
    )
