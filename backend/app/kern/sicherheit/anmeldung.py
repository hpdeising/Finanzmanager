# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer anlegen, anmelden, Sitzungen führen (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

- Anmeldung: Anmeldename (ohne Unterschied der Groß- und Kleinschreibung) und Passwort.
  Fehlschläge sehen immer gleich aus, ob der Name unbekannt, das Passwort falsch oder der
  Benutzer gesperrt ist; gehasht wird in jedem Fall, damit die Antwortzeit nichts verrät.
- Sperre: Nach ``SPERRE_NACH`` Fehlversuchen in Folge ist der Benutzer ``SPERRDAUER`` lang
  gesperrt; während der Sperre schlägt auch das richtige Passwort fehl und zählt nicht.
- Sitzung: Ein zufälliges Token mit 256 Bit; gespeichert ist nur sein SHA-256. Die Sitzung
  endet nach ``INAKTIV`` ohne Anfrage oder spätestens ``HOECHSTDAUER`` nach der Anmeldung.

Keine Funktion hier schreibt Anmeldenamen, Passwörter oder Tokens in Logs oder Meldungen
(CLAUDE.md, Sicherheit und Datenschutz).
"""

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.modelle import Benutzer, Sitzung
from app.kern.sicherheit.passwort import pruefe_passwortregeln

SPERRE_NACH: Final = 5
SPERRDAUER: Final = timedelta(minutes=15)
INAKTIV: Final = timedelta(minutes=30)
HOECHSTDAUER: Final = timedelta(hours=12)
NAME_LAENGE: Final = 100

_TOKEN: Final = re.compile(r"[0-9a-f]{64}")
_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class BenutzerUngueltigError(ValueError):
    """Anmeldename unzulässig oder schon vergeben; die Meldung nennt nie den Namen."""


def jetzt() -> datetime:
    """Aktueller Zeitpunkt in UTC (CLAUDE.md, Datum und Fristen)."""
    return datetime.now(UTC)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def normalisiere_anmeldename(anmeldename: str) -> str:
    """Anmeldename ohne Leerzeichen am Rand; 1 bis 100 Zeichen, ohne Steuerzeichen.

    Raises:
        BenutzerUngueltigError: wenn der Name leer, zu lang oder mit Steuerzeichen ist.
    """
    name = anmeldename.strip()
    if not name:
        msg = "Der Anmeldename fehlt."
        raise BenutzerUngueltigError(msg)
    if len(name) > NAME_LAENGE:
        msg = f"Der Anmeldename darf höchstens {NAME_LAENGE} Zeichen haben."
        raise BenutzerUngueltigError(msg)
    if _STEUERZEICHEN.search(name):
        msg = "Der Anmeldename enthält Steuerzeichen."
        raise BenutzerUngueltigError(msg)
    return name


def _finde(session: Session, anmeldename: str, *, sperren: bool = False) -> Benutzer | None:
    abfrage = select(Benutzer).where(func.lower(Benutzer.anmeldename) == anmeldename.lower())
    if sperren:
        abfrage = abfrage.with_for_update()
    return session.scalars(abfrage).one_or_none()


def lege_benutzer_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    anmeldename: str,
    passwort: str,
    hasher: PasswordHasher,
) -> Benutzer:
    """Benutzer mit Argon2id-Hash des Passworts anlegen (ohne Commit).

    Raises:
        BenutzerUngueltigError: bei unzulässigem oder schon vergebenem Anmeldenamen.
        PasswortUngueltigError: wenn das Passwort die Regeln nicht erfüllt.
    """
    name = normalisiere_anmeldename(anmeldename)
    pruefe_passwortregeln(passwort)
    if _finde(session, name) is not None:
        msg = "Der Anmeldename ist schon vergeben."
        raise BenutzerUngueltigError(msg)
    benutzer = Benutzer(
        haushalt_id=haushalt_id, anmeldename=name, passwort_hash=hasher.hash(passwort)
    )
    session.add(benutzer)
    session.flush()
    return benutzer


def _passt(hasher: PasswordHasher, passwort_hash: str, passwort: str) -> bool:
    try:
        return hasher.verify(passwort_hash, passwort)
    except (VerificationError, InvalidHashError):
        return False


def melde_an(
    session: Session,
    *,
    anmeldename: str,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Benutzer | None:
    """Benutzer zu Anmeldename und Passwort; ``None`` bei jedem Fehlschlag (ohne Commit).

    Ein Fehlversuch zählt nur bei einem bekannten, nicht gesperrten Benutzer. Der Aufrufer
    committet auch bei ``None``, damit Zähler und Sperre erhalten bleiben.
    """
    try:
        name = normalisiere_anmeldename(anmeldename)
    except BenutzerUngueltigError:
        name = None
    benutzer = _finde(session, name, sperren=True) if name else None
    if benutzer is None:
        hasher.hash(passwort)  # gleiche Arbeit wie bei einem bekannten Namen
        return None
    gesperrt = benutzer.gesperrt_bis is not None and benutzer.gesperrt_bis > zeitpunkt
    richtig = _passt(hasher, benutzer.passwort_hash, passwort)
    if gesperrt:
        return None
    if not richtig:
        benutzer.fehlversuche += 1
        if benutzer.fehlversuche >= SPERRE_NACH:
            benutzer.fehlversuche = 0
            benutzer.gesperrt_bis = zeitpunkt + SPERRDAUER
        return None
    benutzer.fehlversuche = 0
    benutzer.gesperrt_bis = None
    if hasher.check_needs_rehash(benutzer.passwort_hash):
        benutzer.passwort_hash = hasher.hash(passwort)
    return benutzer


@dataclass(frozen=True, slots=True)
class NeueSitzung:
    """Token für das Cookie und CSRF-Token für den Header; beide nur einmal ausgegeben."""

    token: str
    csrf_token: str


def _abgelaufen(zeitpunkt: datetime) -> ColumnElement[bool]:
    return or_(
        Sitzung.zuletzt_aktiv <= zeitpunkt - INAKTIV,
        Sitzung.angelegt_am <= zeitpunkt - HOECHSTDAUER,
    )


def starte_sitzung(session: Session, *, benutzer_id: uuid.UUID, zeitpunkt: datetime) -> NeueSitzung:
    """Neue Sitzung; abgelaufene Sitzungen des Benutzers fallen dabei weg (ohne Commit)."""
    session.execute(
        delete(Sitzung).where(Sitzung.benutzer_id == benutzer_id, _abgelaufen(zeitpunkt))
    )
    neu = NeueSitzung(token=secrets.token_hex(32), csrf_token=secrets.token_hex(32))
    session.add(
        Sitzung(
            token_hash=token_hash(neu.token),
            benutzer_id=benutzer_id,
            csrf_token=neu.csrf_token,
            angelegt_am=zeitpunkt,
            zuletzt_aktiv=zeitpunkt,
        )
    )
    session.flush()
    return neu


def pruefe_sitzung(session: Session, *, token: str, zeitpunkt: datetime) -> Sitzung | None:
    """Gültige Sitzung zum Token und vermerkt die Aktivität; ``None`` sonst (ohne Commit)."""
    if not _TOKEN.fullmatch(token):
        return None
    sitzung = session.get(Sitzung, token_hash(token))
    if sitzung is None:
        return None
    if (
        sitzung.zuletzt_aktiv <= zeitpunkt - INAKTIV
        or sitzung.angelegt_am <= zeitpunkt - HOECHSTDAUER
    ):
        return None
    sitzung.zuletzt_aktiv = max(sitzung.zuletzt_aktiv, zeitpunkt)
    return sitzung


def beende_sitzung(session: Session, *, token: str) -> None:
    """Sitzung zum Token löschen, falls es sie gibt (ohne Commit)."""
    if _TOKEN.fullmatch(token):
        session.execute(delete(Sitzung).where(Sitzung.token_hash == token_hash(token)))


def beende_alle_sitzungen(session: Session, *, benutzer_id: uuid.UUID) -> None:
    """Alle Sitzungen eines Benutzers löschen, etwa nach einem Passwortwechsel (ohne Commit)."""
    session.execute(delete(Sitzung).where(Sitzung.benutzer_id == benutzer_id))
