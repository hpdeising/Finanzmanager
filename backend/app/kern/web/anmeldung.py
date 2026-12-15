# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für Sitzung, Anmeldung, Abmeldung und vergessenes Passwort (Fachkonzept 11.1).

``GET /api/sitzung`` sagt der Oberfläche, ob der Haushalt eingerichtet und ob jemand angemeldet
ist, und gibt dann das CSRF-Token der Sitzung zurück. Die Anmeldung setzt das Cookie der
Sitzung; ein Fehlschlag antwortet immer gleich (Fachkonzept 11.1, Sperre nach Fehlversuchen).

Mit der Anmeldung wird der Haushaltsschlüssel (DEK) geöffnet und in der Sitzung abgelegt.
Fehlt er noch (Benutzer aus der Zeit vor dem Schlüsselmodell), legt die Anmeldung ihn an und
gibt den neuen Wiederherstellungsschlüssel genau einmal zurück (E-42).
"""

import uuid
from typing import Final

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.sicherheit import (
    SPERRDAUER,
    Benutzer,
    PasswortUngueltigError,
    Zugang,
    aktuelle_schluesselversion,
    beende_sitzung,
    jetzt,
    laufender_wechsel,
    melde_an,
    pruefe_sitzung,
    schluesselbund,
    setze_passwort_zurueck,
    starte_sitzung,
    wiederherstellung_bestaetigt,
    zugang_nach_anmeldung,
)
from app.kern.sicherung import lege_auftrag_an, stelle_sicherungsschluessel_sicher
from app.kern.texte import trage_nach
from app.kern.web.abhaengigkeiten import (
    SITZUNG_COOKIE,
    AngemeldetAbh,
    GeraetAbh,
    PasswortHasherAbh,
    Sitzung,
    installierter_haushalt,
    loesche_sitzungscookie,
    setze_sitzungscookie,
)

_GESPERRT: Final = (
    "oder die Anmeldung ist nach zu vielen Fehlversuchen für "
    f"{int(SPERRDAUER.total_seconds() // 60)} Minuten gesperrt."
)
FEHLSCHLAG: Final = (
    f"Anmeldung fehlgeschlagen. Anmeldename oder Passwort stimmen nicht, {_GESPERRT}"
)
FEHLSCHLAG_WIEDERHERSTELLUNG: Final = (
    "Das Passwort wurde nicht geändert. Anmeldename oder Wiederherstellungsschlüssel stimmen "
    f"nicht, {_GESPERRT}"
)

router = APIRouter(prefix="/api", tags=["anmeldung"])


class AnmeldungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anmeldename: str
    passwort: str


class PasswortVergessenEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anmeldename: str
    wiederherstellungsschluessel: str
    neues_passwort: str


class SitzungAusgabe(BaseModel):
    """Stand für die Oberfläche; ``csrf_token`` gehört in den Header jeder Änderung.

    ``wiederherstellungsschluessel`` steht nur in der Antwort, die ihn erzeugt hat; danach
    kennt ihn der Server nicht mehr. ``wiederherstellung_bestaetigt`` sagt, ob der Benutzer
    die Sicherung schon durch erneute Eingabe bestätigt hat.
    """

    eingerichtet: bool
    angemeldet: bool
    anmeldename: str | None = None
    csrf_token: str | None = None
    wiederherstellung_bestaetigt: bool | None = None
    wiederherstellungsschluessel: str | None = None
    sicherungsauftrag: uuid.UUID | None = None
    """Auftrag an den Sicherungsdienst, den diese Anfrage angelegt hat (E-44)."""
    schluesselwechsel_laeuft: bool | None = None
    """Ein Schlüsselwechsel ist offen (E-52); die Oberfläche setzt ihn in Abschnitten fort."""
    schluessel_umgestellt: bool | None = None
    """Nur in der Antwort der ersten Anmeldung nach dem Update auf M9a: Der neue
    Wiederherstellungsschlüssel ersetzt den bisherigen, der nur noch ältere Sicherungen öffnet
    (E-56)."""


def melde_an_mit_zugang(
    session: Session,
    antwort: Response,
    benutzer: Benutzer,
    zugang: Zugang,
    *,
    sicherungsauftrag: uuid.UUID | None = None,
) -> SitzungAusgabe:
    """Neue Sitzung mit dem DEK, Cookie setzen und den Stand für die Oberfläche liefern.

    Hat der Haushalt noch keinen Sicherungsschlüssel, entsteht er hier, solange der DEK in der
    Hand ist (E-44). Ebenso verschlüsseln die angemeldeten Tabellen hier Altbestand, den eine
    Migration ohne DEK nicht verschlüsseln konnte (E-62, ``trage_nach``); trägt der Zugang
    nicht die aktuelle Schlüsselversion, bleibt das für den nächsten Zugang.

    Ab hier handelt der Benutzer: Änderungen dieser Transaktion, etwa ein neues Passwort oder
    bei der Einrichtung der Haushalt selbst, trägt das Audit-Log auf ihn ein (E-55).
    """
    handle_als(session, benutzer.id)
    stelle_sicherungsschluessel_sicher(session, haushalt_id=benutzer.haushalt_id, dek=zugang.dek)
    if zugang.schluesselversion == aktuelle_schluesselversion(session, benutzer.haushalt_id):
        trage_nach(
            session,
            benutzer.haushalt_id,
            schluesselbund(session, benutzer.haushalt_id, zugang.dek),
        )
    neu = starte_sitzung(
        session,
        benutzer_id=benutzer.id,
        dek=zugang.dek,
        schluesselversion=zugang.schluesselversion,
        zeitpunkt=jetzt(),
    )
    setze_sitzungscookie(antwort, neu)
    return SitzungAusgabe(
        eingerichtet=True,
        angemeldet=True,
        anmeldename=benutzer.anmeldename,
        csrf_token=neu.csrf_token,
        wiederherstellung_bestaetigt=wiederherstellung_bestaetigt(session, benutzer.id),
        wiederherstellungsschluessel=zugang.wiederherstellungsschluessel,
        sicherungsauftrag=sicherungsauftrag,
        schluesselwechsel_laeuft=laufender_wechsel(session, benutzer.haushalt_id) is not None,
        schluessel_umgestellt=zugang.umgestellt or None,
    )


@router.get("/sitzung")
def lies_sitzung(request: Request, session: Sitzung) -> SitzungAusgabe:
    eingerichtet = installierter_haushalt(session) is not None
    token = request.cookies.get(SITZUNG_COOKIE, "")
    sitzung_ = pruefe_sitzung(session, token=token, zeitpunkt=jetzt()) if token else None
    if sitzung_ is None:
        return SitzungAusgabe(eingerichtet=eingerichtet, angemeldet=False)
    benutzer = session.get_one(Benutzer, sitzung_.benutzer_id)
    return SitzungAusgabe(
        eingerichtet=eingerichtet,
        angemeldet=True,
        anmeldename=benutzer.anmeldename,
        csrf_token=sitzung_.csrf_token,
        wiederherstellung_bestaetigt=wiederherstellung_bestaetigt(session, benutzer.id),
        schluesselwechsel_laeuft=laufender_wechsel(session, benutzer.haushalt_id) is not None,
    )


@router.post("/anmeldung")
def melde_benutzer_an(
    eingabe: AnmeldungEingabe,
    antwort: Response,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> SitzungAusgabe:
    zeitpunkt = jetzt()
    benutzer = melde_an(
        session,
        anmeldename=eingabe.anmeldename,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    if benutzer is None:
        session.commit()  # Fehlversuche und Sperre bleiben erhalten
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, FEHLSCHLAG)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=eingabe.passwort, hasher=hasher, zeitpunkt=zeitpunkt
    )
    return melde_an_mit_zugang(session, antwort, benutzer, zugang)


@router.post("/passwort-vergessen")
def setze_vergessenes_passwort(
    eingabe: PasswortVergessenEingabe,
    antwort: Response,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> SitzungAusgabe:
    """Neues Passwort mit dem Wiederherstellungsschlüssel; danach angemeldet (E-42).

    Die Sperre je Gerät gilt wie bei der Anmeldung (Fachkonzept 11.1).

    Ältere Sicherungen öffnet das neue Passwort nicht; deshalb entsteht in derselben
    Transaktion ein Auftrag für eine neue Sicherung (E-44).
    """
    try:
        ergebnis = setze_passwort_zurueck(
            session,
            anmeldename=eingabe.anmeldename,
            wiederherstellungsschluessel=eingabe.wiederherstellungsschluessel,
            neues_passwort=eingabe.neues_passwort,
            hasher=hasher,
            zeitpunkt=jetzt(),
            geraet=geraet,
        )
    except PasswortUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    if ergebnis is None:
        session.commit()  # Fehlversuche und Sperre bleiben erhalten
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, FEHLSCHLAG_WIEDERHERSTELLUNG)
    benutzer, zugang = ergebnis
    auftrag = lege_auftrag_an(
        session, haushalt_id=benutzer.haushalt_id, anlass="passwort_zurueckgesetzt"
    )
    return melde_an_mit_zugang(session, antwort, benutzer, zugang, sicherungsauftrag=auftrag)


@router.post("/abmeldung", status_code=status.HTTP_204_NO_CONTENT)
def melde_benutzer_ab(anmeldung: AngemeldetAbh, antwort: Response, session: Sitzung) -> None:
    beende_sitzung(session, token=anmeldung.token)
    loesche_sitzungscookie(antwort)
