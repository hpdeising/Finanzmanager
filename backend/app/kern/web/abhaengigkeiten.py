# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsame Abhängigkeiten der Routen von Kern und Modulen.

Die Anwendung legt Sitzungsfabrik und Stammdaten beim Start in ``app.state`` ab
(``app.api.erzeuge_app``). Eine Anfrage bekommt eine Sitzung, die bei Erfolg committet und
bei einem Fehler zurückrollt.

Der Haushalt ist die Installationseinheit (Fachkonzept 3): Es gibt höchstens einen. Jede
Anfrage außer Version, Lizenzen, Einrichtung und Anmeldung braucht eine Sitzung (Fachkonzept
11.1); sie arbeitet im Haushalt des angemeldeten Benutzers.

Sitzung und CSRF: Das Sitzungstoken steht im Cookie ``SITZUNG_COOKIE`` (HttpOnly,
SameSite=Strict, Pfad ``/api``). Jede Anfrage, die etwas ändert, trägt zusätzlich das
CSRF-Token der Sitzung im Header ``CSRF_HEADER``; eine fremde Seite kennt es nicht und kann den
Header ohne Zustimmung des Servers (CORS) auch nicht setzen.
"""

import hmac
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Annotated, Final

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.austausch import Blick
from app.kern.dokumente import Ablage, Gotenberg
from app.kern.haushalt import Haushalt
from app.kern.sicherheit import (
    ADRESS_HEADER,
    HOECHSTDAUER,
    Benutzer,
    Geraet,
    Geraetekennung,
    NeueSitzung,
    Person,
    dek_der_sitzung,
    jetzt,
    person,
    pruefe_sitzung,
)
from app.kern.sicherheit.schluesselbund import schluesselbund_des_benutzers
from app.kern.stammdaten import Stammdaten


def sitzung(request: Request) -> Iterator[Session]:
    """Sitzung der Laufzeitrolle für eine Anfrage.

    Festgeschrieben wird, bevor die Antwort hinausgeht (``scope="function"``). Sonst liefe der
    Commit erst nach dem Senden: Ein Client sähe nach einer Antwort 201 die Änderung womöglich
    noch nicht, und ein gescheiterter Commit käme als Erfolg an.
    """
    fabrik: sessionmaker[Session] = request.app.state.sitzungen
    with fabrik() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


Sitzung = Annotated[Session, Depends(sitzung, scope="function")]


def installierter_haushalt(session: Session) -> Haushalt | None:
    """Der Haushalt dieser Installation, falls schon eingerichtet."""
    return session.scalars(select(Haushalt).order_by(Haushalt.id).limit(1)).first()


SITZUNG_COOKIE: Final = "fm_sitzung"
CSRF_HEADER: Final = "X-CSRF-Token"
COOKIE_SECURE_VARIABLE: Final = "FINANZMANAGER_COOKIE_SECURE"
SICHERE_METHODEN: Final = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class Angemeldet:
    """Benutzer und Sitzung einer angemeldeten Anfrage, mit dem DEK der Sitzung."""

    benutzer_id: uuid.UUID
    haushalt_id: uuid.UUID
    anmeldename: str
    csrf_token: str = field(repr=False)
    token: str = field(repr=False)
    dek: bytes = field(repr=False)
    schluesselversion: int
    """Version von ``dek``; ``pruefe_sitzung`` lässt nur die aktuelle des Haushalts zu (E-52)."""


def angemeldet(request: Request, session: Sitzung) -> Angemeldet:
    """Gültige Sitzung mit passendem CSRF-Token; sonst 401 oder 403.

    Setzt für die Transaktion der Anfrage ``finanzmanager.benutzer``; daraus füllt die
    Datenbank ``buchung.erfasst_von`` (Fachkonzept 4.4) und das Audit-Log (E-55).
    """
    token = request.cookies.get(SITZUNG_COOKIE, "")
    sitzung_ = pruefe_sitzung(session, token=token, zeitpunkt=jetzt()) if token else None
    if sitzung_ is None:
        # Festschreiben, bevor die Antwort scheitert: Eine Sitzung mit veraltetem DEK hat
        # pruefe_sitzung gelöscht (E-52), und das soll bleiben.
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    if request.method not in SICHERE_METHODEN:
        gesendet = request.headers.get(CSRF_HEADER, "")
        if not hmac.compare_digest(gesendet.encode(), sitzung_.csrf_token.encode()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF-Token fehlt oder ist falsch.")
    benutzer = session.get_one(Benutzer, sitzung_.benutzer_id)
    handle_als(session, benutzer.id)
    return Angemeldet(
        benutzer_id=benutzer.id,
        haushalt_id=benutzer.haushalt_id,
        anmeldename=benutzer.anmeldename,
        csrf_token=sitzung_.csrf_token,
        token=token,
        dek=dek_der_sitzung(sitzung_, token),
        schluesselversion=sitzung_.schluesselversion,
    )


AngemeldetAbh = Annotated[Angemeldet, Depends(angemeldet)]


def haushalt(session: Sitzung, anmeldung: AngemeldetAbh) -> Haushalt:
    """Haushalt des angemeldeten Benutzers."""
    return session.get_one(Haushalt, anmeldung.haushalt_id)


def haushalt_id(anmeldung: AngemeldetAbh) -> uuid.UUID:
    return anmeldung.haushalt_id


HaushaltId = Annotated[uuid.UUID, Depends(haushalt_id)]


def person_der_anfrage(session: Sitzung, anmeldung: AngemeldetAbh) -> Person:
    """Angemeldeter Benutzer mit Betriebsart des Haushalts, für die Prüfung der Rechte (E-53)."""
    return person(session, anmeldung.benutzer_id)


PersonAbh = Annotated[Person, Depends(person_der_anfrage)]


def stammdaten(request: Request) -> Stammdaten:
    return request.app.state.stammdaten


StammdatenAbh = Annotated[Stammdaten, Depends(stammdaten)]


def blick(
    session: Sitzung, person_: PersonAbh, anmeldung: AngemeldetAbh, stammdaten_: StammdatenAbh
) -> Blick:
    """Die angemeldete Person für die Schnittstellen zwischen Modulen (Kap. 4.6, E-72)."""
    return Blick(
        session=session,
        person=person_,
        bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        stammdaten=stammdaten_,
    )


BlickAbh = Annotated[Blick, Depends(blick)]


def pdf_dienst(request: Request) -> Gotenberg | None:
    """Gotenberg für PDF (Fachkonzept Kap. 9); ``None``, wenn keiner eingerichtet ist."""
    return request.app.state.pdf


PdfDienst = Annotated[Gotenberg | None, Depends(pdf_dienst)]


def dokument_ablage(request: Request) -> Ablage:
    """Ablage der Dokumente (Fachkonzept 11.1); ohne eingerichtete Ablage 503."""
    ablage: Ablage | None = request.app.state.dokumente
    if ablage is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Für Dokumente ist kein Speicherort eingerichtet."
        )
    return ablage


DokumentAblage = Annotated[Ablage, Depends(dokument_ablage)]


def optionale_ablage(request: Request) -> Ablage | None:
    """Ablage der Dokumente oder ``None``; für Wege, die auch ohne Dokumente gehen."""
    return request.app.state.dokumente


OptionaleAblage = Annotated[Ablage | None, Depends(optionale_ablage)]


def passwort_hasher(request: Request) -> PasswordHasher:
    """Argon2id-Hasher der Anwendung (``STANDARD_HASHER``; Tests übergeben einen billigeren)."""
    return request.app.state.passwort_hasher


PasswortHasherAbh = Annotated[PasswordHasher, Depends(passwort_hasher)]


def geraet(request: Request) -> Geraet:
    """Gerät der Anfrage für die Sperre (Fachkonzept 11.1): nur aus ``X-Real-IP`` von nginx.

    Andere Angaben wie ``X-Forwarded-For`` oder die Adresse der Verbindung zählen nicht; die
    Verbindung kommt immer von nginx. Ohne den Header ist es der Rechner der Installation.
    """
    kennung: Geraetekennung = request.app.state.geraetekennung
    return kennung.geraet(request.headers.get(ADRESS_HEADER))


GeraetAbh = Annotated[Geraet, Depends(geraet)]


def setze_sitzungscookie(antwort: Response, neu: NeueSitzung) -> None:
    """Cookie der neuen Sitzung: nur für ``/api``, nicht für Skripte lesbar, nie seitenfremd.

    ``Secure`` setzt die Anwendung, wenn ``FINANZMANAGER_COOKIE_SECURE`` auf ``1`` steht, also
    hinter HTTPS (Heimnetz-Betrieb, E-49); an ``127.0.0.1`` läuft der Testbetrieb ohne HTTPS.
    """
    antwort.set_cookie(
        SITZUNG_COOKIE,
        neu.token,
        max_age=int(HOECHSTDAUER.total_seconds()),
        path="/api",
        httponly=True,
        samesite="strict",
        secure=os.environ.get(COOKIE_SECURE_VARIABLE) == "1",
    )


def loesche_sitzungscookie(antwort: Response) -> None:
    antwort.delete_cookie(SITZUNG_COOKIE, path="/api", httponly=True, samesite="strict")
