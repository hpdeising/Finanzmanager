# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einrichtung des Chats für eine Person (Fachkonzept 4.5, 11.1; E-66).

Standardmäßig aus: Es gibt die Zeile nur, solange der Chat eingeschaltet ist. Jede Person richtet
ihn nur für sich ein. Der API-Schlüssel verlässt dieses Modul nur in ``Ziel``, für die Dauer
einer Anfrage an den Anbieter. Keine Funktion hier prüft das Passwort oder committet; das tut der
Aufrufer.
"""

import uuid
from datetime import datetime
from typing import Final

from sqlalchemy.orm import Session

from app.kern.sicherheit.modelle import ChatEinrichtung
from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.sprachmodell.gespraech import ADRESSEN, ANBIETER, Anbieter, Ziel
from app.kern.sprachmodell.netz import pruefe_adresse
from app.kern.texte import CHAT_EINRICHTUNG, NICHT_LESBAR, lies_text, verschluessele_text

HOECHSTLAENGE_SCHLUESSEL: Final = 4000


class EinrichtungUngueltigError(ValueError):
    """Eine Angabe passt nicht; die Meldung ist für die Oberfläche und nennt keinen Wert."""


class SchluesselNichtLesbarError(Exception):
    """Der gespeicherte API-Schlüssel lässt sich nicht öffnen."""


def _pruefe_schluessel(eingabe: str | None) -> str | None:
    schluessel = (eingabe or "").strip()
    if not schluessel:
        return None
    sichtbar = schluessel.isascii() and schluessel.isprintable() and " " not in schluessel
    if not sichtbar or len(schluessel) > HOECHSTLAENGE_SCHLUESSEL:
        msg = "Der API-Schlüssel enthält Zeichen, die dort nicht vorkommen, oder ist zu lang."
        raise EinrichtungUngueltigError(msg)
    return schluessel


def richte_ein(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    bund: Schluesselbund,
    anbieter: Anbieter,
    adresse: str | None,
    schluessel: str | None,
    zeitpunkt: datetime,
) -> ChatEinrichtung:
    """Chat einschalten oder Anbieter, Adresse und Schlüssel ersetzen.

    Modell und Denkaufwand bleiben nur, wenn Anbieter und Adresse dieselben sind.

    Raises:
        EinrichtungUngueltigError: wenn Schlüssel oder Adresse fehlt oder nicht passt.
    """
    klartext = _pruefe_schluessel(schluessel)
    if anbieter == "anderer":
        try:
            adresse = pruefe_adresse(adresse or "")
        except ValueError as fehler:
            raise EinrichtungUngueltigError(str(fehler)) from None
    elif adresse is not None:
        msg = "Eine Adresse gehört nur zu „Anderer Anbieter oder eigener Rechner“."
        raise EinrichtungUngueltigError(msg)
    elif klartext is None:
        msg = "Bitte den API-Schlüssel eingeben."
        raise EinrichtungUngueltigError(msg)
    zeile = session.get(ChatEinrichtung, benutzer_id)
    if zeile is None:
        zeile = ChatEinrichtung(benutzer_id=benutzer_id, angelegt_am=zeitpunkt)
        session.add(zeile)
    elif (zeile.anbieter, zeile.adresse) != (anbieter, adresse):
        zeile.modell = zeile.denkaufwand = zeile.antwort_hoechstens = None
    zeile.anbieter = anbieter
    zeile.adresse = adresse
    zeile.schluesselversion = bund.version
    zeile.schluessel = (
        None
        if klartext is None
        else verschluessele_text(
            bund.dek, CHAT_EINRICHTUNG, "schluessel", benutzer_id, bund.version, klartext
        )
    )
    zeile.geaendert_am = zeitpunkt
    session.flush()
    return zeile


def waehle_modell(
    session: Session,
    zeile: ChatEinrichtung,
    *,
    modell: str,
    denkaufwand: str | None,
    antwort_hoechstens: int | None,
    zeitpunkt: datetime,
) -> None:
    """Modell und Denkaufwand mit den Namen des Anbieters; ``None`` heißt dessen Standard."""
    zeile.modell = modell
    zeile.denkaufwand = denkaufwand
    zeile.antwort_hoechstens = antwort_hoechstens
    zeile.geaendert_am = zeitpunkt
    session.flush()


def ziel_der_person(session: Session, benutzer_id: uuid.UUID, bund: Schluesselbund) -> Ziel | None:
    """Wohin und womit der Chat der Person spricht; ``None``, wenn er aus ist.

    Raises:
        SchluesselNichtLesbarError: wenn sich der gespeicherte Schlüssel nicht öffnen lässt.
    """
    zeile = session.get(ChatEinrichtung, benutzer_id)
    if zeile is None:
        return None
    schluessel = lies_text(
        bund,
        CHAT_EINRICHTUNG,
        "schluessel",
        benutzer_id,
        zeile.schluesselversion,
        zeile.schluessel,
    )
    if schluessel is NICHT_LESBAR:
        raise SchluesselNichtLesbarError
    anbieter = zeile.anbieter
    assert anbieter in ANBIETER  # noqa: S101 - CHECK der Datenbank
    return Ziel(
        anbieter=anbieter,
        adresse=ADRESSEN.get(anbieter, zeile.adresse or ""),
        schluessel=schluessel,
        modell=zeile.modell or "",
        denkaufwand=zeile.denkaufwand,
        antwort_hoechstens=zeile.antwort_hoechstens,
    )
