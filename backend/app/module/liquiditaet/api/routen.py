# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen der Liquiditätsstände unter ``/api/liquiditaet`` (Fachkonzept Kap. 4.5, 10, 11.1;
E-61, E-62) und des Dashboard-Widgets.

Liste, Anlegen, Ändern und Löschen der Stände sowie die Abfrage des Dashboard-Widgets
„jüngster eigener Stand“, das der Import dieser Datei beim Kern anmeldet. Die Stände rechnen
nichts (Kap. 1.2); das Widget zeigt dazu den niedrigsten Stand der Vorschau (E-69), deren Routen
in ``vorschau_routen`` stehen.
"""

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from typing import Final

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.kern.dashboard import REGISTER, Bereich, Widget
from app.kern.sicherheit import Person, Schluesselbund, schluesselbund_des_benutzers
from app.kern.web import AngemeldetAbh, BlickAbh, PersonAbh, Sitzung
from app.module.liquiditaet.api.schemas import (
    Angelegt,
    StandAusgabe,
    StandEingabe,
    Standwerte,
    StandWidget,
    Tiefpunkt,
)
from app.module.liquiditaet.rechnung import berechne
from app.module.liquiditaet.staende import (
    EingabeUngueltigError,
    KeinRechtError,
    Standangaben,
    StandUnbekanntError,
    StichtagBelegtError,
    aendere_stand,
    juengster_eigener_stand,
    lege_stand_an,
    loesche_stand,
    staende,
)

PFAD: Final = "/api/liquiditaet"
WIDGET: Final = f"{PFAD}/dashboard/stand"

router = APIRouter(prefix=PFAD, tags=["liquiditaet"])

# Titel des Widgets. Der Stand gehört zur Finanzlage über alle Module (Kap. 10).
REGISTER.melde_an(
    Widget("liquiditaet.stand", "Liquidität", WIDGET, reihenfolge=100, bereich=Bereich.LAGE)
)


@contextmanager
def _fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; keine Meldung nennt Werte oder Notiz."""
    try:
        yield
    except StandUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except StichtagBelegtError as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except EingabeUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler


def _angaben(eingabe: StandEingabe) -> Standangaben:
    return Standangaben(
        stichtag=eingabe.stichtag,
        pfaendbares_einkommen=eingabe.pfaendbares_einkommen,
        einmalsumme=eingabe.einmalsumme,
        quote_insolvenzplan=eingabe.quote_insolvenzplan,
        notiz=eingabe.notiz,
    )


@router.get("/staende")
def liste_staende(
    session: Sitzung, person: PersonAbh, anmeldung: AngemeldetAbh, antwort: Response
) -> list[StandAusgabe]:
    """Alle Stände, die der Benutzer sieht, mit entschlüsselter Notiz; der jüngste Stichtag
    zuerst. In ``haushalt_getrennt`` nur die eigenen. Die Antwort landet in keinem
    Zwischenspeicher."""
    antwort.headers["Cache-Control"] = "no-store"
    return staende_ausgabe(
        session,
        person,
        schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
    )


def staende_ausgabe(session: Session, person: Person, bund: Schluesselbund) -> list[StandAusgabe]:
    """Die Antwort von ``GET /staende``: alle Stände, die die Person sieht (Kap. 11.1, E-61).

    Die Route und das Werkzeug ``liquiditaet`` des MCP-Servers rufen dieselbe Funktion auf
    (E-64); die Route baut den Schlüsselbund aus der Sitzung, das Werkzeug nimmt den der
    Verbindung.
    """
    daten = staende(session, person=person, bund=bund)
    return [
        StandAusgabe(
            id=d.id,
            stichtag=d.werte.stichtag,
            pfaendbares_einkommen=d.werte.pfaendbares_einkommen,
            einmalsumme=d.werte.einmalsumme,
            quote_insolvenzplan=d.werte.quote_insolvenzplan,
            notiz=d.notiz,
            notiz_nicht_lesbar=d.notiz_nicht_lesbar,
            eigen=d.eigen,
            angelegt_am=d.angelegt_am,
        )
        for d in daten
    ]


@router.post("/staende", status_code=status.HTTP_201_CREATED)
def neuer_stand(
    eingabe: StandEingabe, session: Sitzung, person: PersonAbh, anmeldung: AngemeldetAbh
) -> Angelegt:
    """Stand anlegen; er gehört dem, der ihn anlegt. Je Stichtag gibt es höchstens einen
    eigenen Stand (409)."""
    with _fachfehler():
        return Angelegt(
            id=lege_stand_an(
                session,
                person=person,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                angaben=_angaben(eingabe),
            )
        )


@router.put("/staende/{stand_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_stand(
    stand_id: uuid.UUID,
    eingabe: StandEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben eines Stands ersetzen; nur der Eigentümer (sonst 403, unsichtbar 404)."""
    with _fachfehler():
        aendere_stand(
            session,
            person=person,
            stand_id=stand_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=_angaben(eingabe),
        )


@router.delete("/staende/{stand_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_stand(stand_id: uuid.UUID, session: Sitzung, person: PersonAbh) -> None:
    """Einen Stand löschen; nur der Eigentümer (sonst 403, unsichtbar 404)."""
    with _fachfehler():
        loesche_stand(session, person=person, stand_id=stand_id)


@router.get("/dashboard/stand")
def widget_stand(blick: BlickAbh) -> StandWidget:
    """Widget „Liquidität“: der jüngste eigene Stand, ohne Notiz und ohne Auswertung, dazu der
    niedrigste Stand der eigenen Vorschau (Kap. 10).

    Auch in ``haushalt_gemeinsam`` nur das Eigene, nicht das anderer Personen.
    """
    werte = juengster_eigener_stand(blick.session, blick.person)
    ergebnis = berechne(blick)
    return StandWidget(
        stand=None
        if werte is None
        else Standwerte(
            stichtag=werte.stichtag,
            pfaendbares_einkommen=werte.pfaendbares_einkommen,
            einmalsumme=werte.einmalsumme,
            quote_insolvenzplan=werte.quote_insolvenzplan,
        ),
        niedrigster=None
        if ergebnis.leer
        else Tiefpunkt(betrag=ergebnis.vorschau.niedrigster, tag=ergebnis.vorschau.niedrigster_am),
        startbestand_unklar=bool(ergebnis.startbestand.unklar),
    )
