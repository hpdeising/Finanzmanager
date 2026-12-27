# SPDX-License-Identifier: AGPL-3.0-or-later
"""FastAPI-Anwendung: registriert die Routen von Kern und Modulen.

Module bindet sie nur über ``lade_module()`` ein: Jedes Modul meldet seine Router beim Kern an
(``app.kern.web.routerregister``), wie seine Dashboard-Widgets. ``app.api`` importiert kein
Modul (CLAUDE.md, Modulgrenzen; import-linter).

Start (nur an 127.0.0.1, Fachkonzept 11.1)::

    uvicorn app.api:erzeuge_app --factory --host 127.0.0.1 --port 8000

Die Datenbank kommt aus ``FINANZMANAGER_DATABASE_URL`` (Laufzeitrolle, ``.env.example``).
"""

import os

from argon2 import PasswordHasher
from fastapi import Depends, FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.kern.db import erzeuge_engine, sitzungsfabrik
from app.kern.dokumente import (
    GOTENBERG_URL_VARIABLE,
    Ablage,
    Gotenberg,
    ablage_aus_umgebung,
    gotenberg_aus_umgebung,
)
from app.kern.module import lade_module
from app.kern.sicherheit import STANDARD_HASHER, Geraetekennung
from app.kern.sprachmodell import Ausgang
from app.kern.stammdaten import (
    lade_auskunfteien,
    lade_basiszinsreihe,
    lade_denkaufwand,
    lade_feiertagskalender,
    lade_vollstreckungsgerichte,
)
from app.kern.web import (
    Stammdaten,
    absender_router,
    angemeldet,
    anmeldung_router,
    benutzer_router,
    chat_router,
    einladung_router,
    einladungsannahme_router,
    geschuetzt,
    import_router,
    schluesselwechsel_router,
    sicherung_router,
    vermoegen_router,
    wechselkurse_router,
    zugang_router,
)
from app.kern.web import router as kern_router
from app.kern.web.router import laufende_version
from app.kern.web.routerregister import REGISTER as MODULROUTER


def pruefung_ohne_eingabe(_anfrage: Request, fehler: Exception) -> JSONResponse:
    """422 wie bei FastAPI, aber ohne die abgelehnte Eingabe: Sonst stünden Passwort oder
    Einmalcode in der Antwort, etwa wenn ein anderes Feld fehlt (Fachkonzept 11.1)."""
    if not isinstance(fehler, RequestValidationError):
        raise fehler
    befunde = [
        {schluessel: wert for schluessel, wert in befund.items() if schluessel != "input"}
        for befund in fehler.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": jsonable_encoder(befunde)},
    )


def erzeuge_app(
    sitzungen: sessionmaker[Session] | None = None,
    pdf: Gotenberg | None = None,
    passwort_hasher: PasswordHasher | None = None,
    dokumente: Ablage | None = None,
    geraetekennung: Geraetekennung | None = None,
    ausgang: Ausgang | None = None,
) -> FastAPI:
    """Anwendung mit Sitzungsfabrik; ohne Angabe aus ``FINANZMANAGER_DATABASE_URL``.

    Die Stammdaten werden beim Start geladen und geprüft; eine kaputte Datei verhindert den
    Start (Fachkonzept Kap. 7). PDF entsteht über ``pdf`` oder, ohne Angabe, über Gotenberg
    unter ``FINANZMANAGER_GOTENBERG_URL``; ist beides nicht da, gibt es Schreiben nur als
    Word-Dokument (Kap. 9). Dokumente liegen in ``dokumente`` oder, ohne Angabe, im
    Verzeichnis aus ``FINANZMANAGER_DOKUMENTE``; ohne beides antworten ihre Routen mit 503.

    Außer Version, Lizenzen, Einrichtung und Anmeldung braucht jede Route eine Sitzung
    (Fachkonzept 11.1). Passwörter hasht ``STANDARD_HASHER``; ``passwort_hasher`` ist nur für
    Tests, die nicht für jede Anmeldung 64 MiB und drei Durchläufe aufwenden wollen. ``ausgang``
    baut die Verbindungen nach außen auf; Tests übergeben einen, der ihren nachgestellten Server
    auf dem eigenen Rechner erreicht.

    Zuerst lädt sie die Module über ``lade_module()``; ohne installiertes Modul startet sie nicht
    (``ModuleFehlenError``). So kennt die Web-API dieselben Anmeldungen wie die Wiederherstellung
    im Dienst ``werkzeug``, auch die verschlüsselten Spalten für den Schlüsselwechsel (E-62).
    """
    lade_module()
    app = FastAPI(title="Finanzmanager", version=laufende_version())
    app.add_exception_handler(RequestValidationError, pruefung_ohne_eingabe)
    app.state.sitzungen = sitzungen or sitzungsfabrik(erzeuge_engine())
    app.state.stammdaten = Stammdaten(
        basiszinsreihe=lade_basiszinsreihe(),
        feiertage=lade_feiertagskalender(),
        vollstreckungsgerichte=lade_vollstreckungsgerichte(),
        auskunfteien=lade_auskunfteien(),
    )
    # Keine Rechengrundlage und deshalb nicht Teil der Stammdaten der Berechnung (E-66, Kap. 7).
    app.state.denkaufwand = lade_denkaufwand()
    if pdf is None and os.environ.get(GOTENBERG_URL_VARIABLE):
        pdf = gotenberg_aus_umgebung()
    app.state.pdf = pdf
    app.state.passwort_hasher = passwort_hasher or STANDARD_HASHER
    app.state.dokumente = dokumente or ablage_aus_umgebung()
    # Schlüssel für den HMAC der Adressen (Sperre je Gerät, Fachkonzept 11.1); nur im Speicher.
    app.state.geraetekennung = geraetekennung or Geraetekennung()
    # Der einzige Weg nach außen: Chat, Auslesen und Kursabruf (E-66, E-67, E-73).
    app.state.ausgang = ausgang or Ausgang()
    app.include_router(kern_router)
    app.include_router(anmeldung_router)
    app.include_router(einladungsannahme_router)
    anmeldung = [Depends(angemeldet)]
    for geschuetzter_router in (
        geschuetzt,
        zugang_router,
        chat_router,
        benutzer_router,
        einladung_router,
        schluesselwechsel_router,
        sicherung_router,
        vermoegen_router,
        wechselkurse_router,
        absender_router,
        import_router,
        *(eintrag.router for eintrag in MODULROUTER.router()),
    ):
        app.include_router(geschuetzter_router, dependencies=anmeldung)
    return app
