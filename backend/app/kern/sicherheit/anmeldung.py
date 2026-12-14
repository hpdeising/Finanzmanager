# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer anlegen, anmelden, Sitzungen führen (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

- Anmeldung: Anmeldename (ohne Unterschied der Groß- und Kleinschreibung) und Passwort.
  Fehlschläge sehen immer gleich aus, ob der Name unbekannt, das Passwort falsch oder der
  Benutzer gesperrt ist; gehasht wird in jedem Fall, damit die Antwortzeit nichts verrät.
- Sperre je Gerät (``app.kern.sicherheit.geraet``): Nach ``SPERRE_NACH`` Fehlversuchen in
  Folge von einem Gerät ist der Benutzer für dieses Gerät ``SPERRDAUER`` lang gesperrt. Kommen
  für einen Benutzer in ``HEIMNETZ_FENSTER`` mehr als ``HEIMNETZ_GRENZE`` Fehlversuche zusammen,
  sind alle Geräte im Heimnetz ``SPERRDAUER`` lang gesperrt; der Rechner der Installation bleibt
  ausgenommen. Während einer Sperre schlägt auch das richtige Passwort fehl und zählt nicht.
- Sitzung: Ein zufälliges Token mit 256 Bit; gespeichert ist nur sein SHA-256. Die Sitzung
  endet nach ``INAKTIV`` ohne Anfrage oder spätestens ``HOECHSTDAUER`` nach der Anmeldung.

Keine Funktion hier schreibt Anmeldenamen, Passwörter oder Tokens in Logs oder Meldungen
(CLAUDE.md, Sicherheit und Datenschutz).
"""

import hashlib
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.geraet import Geraet
from app.kern.sicherheit.modelle import Benutzer, Fehlversuch, GeraeteSperre, Sitzung
from app.kern.sicherheit.passwort import pruefe_passwortregeln
from app.kern.sicherheit.schluessel import oeffne_aus_sitzung, umschliesse_fuer_sitzung
from app.kern.sicherheit.schluesselbund import aktuelle_schluesselversion

SPERRE_NACH: Final = 5
SPERRDAUER: Final = timedelta(minutes=15)
HEIMNETZ_GRENZE: Final = 50
HEIMNETZ_FENSTER: Final = timedelta(minutes=15)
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

    Hat der Haushalt noch keine aktive Person mit der Rolle Verwalter, wird die neue Person
    Verwalter: Die erste Person ist Verwalter (Kap. 4.5, ab M9a). Die Datenbank prüft am Ende
    der Transaktion, dass es immer mindestens einen aktiven Verwalter gibt.

    Raises:
        BenutzerUngueltigError: bei unzulässigem oder schon vergebenem Anmeldenamen.
        PasswortUngueltigError: wenn das Passwort die Regeln nicht erfüllt.
    """
    name = normalisiere_anmeldename(anmeldename)
    pruefe_passwortregeln(passwort)
    if _finde(session, name) is not None:
        msg = "Der Anmeldename ist schon vergeben."
        raise BenutzerUngueltigError(msg)
    verwalter_fehlt = (
        session.scalars(
            select(Benutzer.id)
            .where(
                Benutzer.haushalt_id == haushalt_id,
                Benutzer.verwalter,
                Benutzer.deaktiviert_am.is_(None),
            )
            .limit(1)
        ).first()
        is None
    )
    benutzer = Benutzer(
        haushalt_id=haushalt_id,
        anmeldename=name,
        passwort_hash=hasher.hash(passwort),
        verwalter=verwalter_fehlt,
    )
    session.add(benutzer)
    session.flush()
    return benutzer


def _passt(hasher: PasswordHasher, passwort_hash: str, passwort: str) -> bool:
    try:
        return hasher.verify(passwort_hash, passwort)
    except (VerificationError, InvalidHashError):
        return False


def finde_zum_versuch(session: Session, anmeldename: str) -> Benutzer | None:
    """Aktiver Benutzer zum Anmeldenamen, für den Versuch gesperrt (FOR UPDATE); sonst ``None``.

    Ein entfernter Benutzer (E-52) gilt als unbekannt: Er meldet sich nicht mehr an und setzt
    kein Passwort zurück, und die Antwort unterscheidet sich nicht von einem falschen Namen.
    """
    try:
        name = normalisiere_anmeldename(anmeldename)
    except BenutzerUngueltigError:
        return None
    benutzer = _finde(session, name, sperren=True)
    return None if benutzer is None or benutzer.deaktiviert_am is not None else benutzer


def _gesperrt(
    benutzer: Benutzer, sperre: GeraeteSperre | None, geraet: Geraet, zeitpunkt: datetime
) -> bool:
    if sperre is not None and sperre.gesperrt_bis is not None and sperre.gesperrt_bis > zeitpunkt:
        return True
    bis = benutzer.heimnetz_gesperrt_bis
    return geraet.heimnetz and bis is not None and bis > zeitpunkt


def _zaehle_fehlversuch(
    session: Session,
    benutzer: Benutzer,
    sperre: GeraeteSperre | None,
    geraet: Geraet,
    zeitpunkt: datetime,
) -> None:
    """Fehlversuch für das Gerät und für die Sperre des Heimnetzes zählen."""
    if sperre is None:
        sperre = GeraeteSperre(benutzer_id=benutzer.id, geraet=geraet.kennung, fehlversuche=0)
        session.add(sperre)
    sperre.fehlversuche += 1
    if sperre.fehlversuche >= SPERRE_NACH:
        sperre.fehlversuche = 0
        sperre.gesperrt_bis = zeitpunkt + SPERRDAUER
    beginn = zeitpunkt - HEIMNETZ_FENSTER
    session.execute(
        delete(Fehlversuch).where(
            Fehlversuch.benutzer_id == benutzer.id, Fehlversuch.zeitpunkt <= beginn
        )
    )
    session.add(Fehlversuch(benutzer_id=benutzer.id, zeitpunkt=zeitpunkt))
    session.flush()
    anzahl = session.scalar(
        select(func.count())
        .select_from(Fehlversuch)
        .where(Fehlversuch.benutzer_id == benutzer.id, Fehlversuch.zeitpunkt > beginn)
    )
    if (anzahl or 0) > HEIMNETZ_GRENZE:
        benutzer.heimnetz_gesperrt_bis = zeitpunkt + SPERRDAUER


def versuche(
    session: Session,
    benutzer: Benutzer | None,
    *,
    geraet: Geraet,
    zeitpunkt: datetime,
    pruefe: Callable[[Benutzer], bool],
    leerlauf: Callable[[], object],
) -> bool:
    """Ein Versuch mit Passwort oder Wiederherstellungsschlüssel, mit Sperre (ohne Commit).

    ``benutzer`` ist für den Versuch gesperrt (FOR UPDATE); so laufen Versuche desselben
    Benutzers nacheinander. ``pruefe`` läuft immer, auch während einer Sperre, ``leerlauf`` bei
    unbekanntem Benutzer: So verrät die Antwortzeit nicht, ob der Name existiert oder gesperrt
    ist. Ein Fehlversuch zählt nur bei einem bekannten Benutzer, der für dieses Gerät nicht
    gesperrt ist: für das Gerät (nach ``SPERRE_NACH`` in Folge ``SPERRDAUER`` gesperrt) und für
    die Sperre des Heimnetzes (mehr als ``HEIMNETZ_GRENZE`` in ``HEIMNETZ_FENSTER``). Ein Erfolg
    setzt den Zähler des Geräts zurück. Der Aufrufer committet auch bei ``False``, damit Zähler
    und Sperre erhalten bleiben.
    """
    if benutzer is None:
        leerlauf()
        return False
    # Abgelaufene Sperren ohne neue Fehlversuche braucht niemand mehr.
    session.execute(
        delete(GeraeteSperre).where(
            GeraeteSperre.benutzer_id == benutzer.id,
            GeraeteSperre.fehlversuche == 0,
            GeraeteSperre.gesperrt_bis <= zeitpunkt,
        )
    )
    sperre = session.get(
        GeraeteSperre, (benutzer.id, geraet.kennung), with_for_update=True, populate_existing=True
    )
    gesperrt = _gesperrt(benutzer, sperre, geraet, zeitpunkt)
    richtig = pruefe(benutzer)
    if gesperrt:
        return False
    if not richtig:
        _zaehle_fehlversuch(session, benutzer, sperre, geraet, zeitpunkt)
        return False
    if sperre is not None:
        session.delete(sperre)
        session.flush()
    return True


def melde_an(
    session: Session,
    *,
    anmeldename: str,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
    geraet: Geraet,
) -> Benutzer | None:
    """Benutzer zu Anmeldename und Passwort; ``None`` bei jedem Fehlschlag (ohne Commit).

    Sperre und Zähler je Gerät wie in ``versuche``. Der Aufrufer committet auch bei ``None``.
    """
    benutzer = finde_zum_versuch(session, anmeldename)
    if not versuche(
        session,
        benutzer,
        geraet=geraet,
        zeitpunkt=zeitpunkt,
        pruefe=lambda b: _passt(hasher, b.passwort_hash, passwort),
        leerlauf=lambda: hasher.hash(passwort),
    ):
        return None
    assert benutzer is not None  # noqa: S101 - versuche() ist ohne Benutzer nie erfolgreich
    if hasher.check_needs_rehash(benutzer.passwort_hash):
        benutzer.passwort_hash = hasher.hash(passwort)
    return benutzer


def pruefe_passwort(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
    geraet: Geraet,
) -> Benutzer | None:
    """Passwort eines angemeldeten Benutzers erneut prüfen, mit Sperre (ohne Commit).

    Für Änderungen am Zugang (Passwort, Wiederherstellungsschlüssel). Fehlversuche zählen wie
    bei der Anmeldung, je Gerät, damit eine offene Sitzung kein Raten des Passworts erlaubt.
    """
    benutzer = session.get(Benutzer, benutzer_id, with_for_update=True)
    if not versuche(
        session,
        benutzer,
        geraet=geraet,
        zeitpunkt=zeitpunkt,
        pruefe=lambda b: _passt(hasher, b.passwort_hash, passwort),
        leerlauf=lambda: hasher.hash(passwort),
    ):
        return None
    return benutzer


def setze_passwort_hash(benutzer: Benutzer, passwort: str, hasher: PasswordHasher) -> None:
    """Neues Passwort nach den Regeln hashen (ohne Commit).

    Raises:
        PasswortUngueltigError: wenn das Passwort die Regeln nicht erfüllt.
    """
    pruefe_passwortregeln(passwort)
    benutzer.passwort_hash = hasher.hash(passwort)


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


def starte_sitzung(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    dek: bytes,
    schluesselversion: int,
    zeitpunkt: datetime,
) -> NeueSitzung:
    """Neue Sitzung mit dem DEK des Benutzers (Fachkonzept 11.1, ohne Commit).

    Der DEK wird mit einem Schlüssel aus dem Token umschlossen; abgelaufene Sitzungen des
    Benutzers fallen dabei weg. ``schluesselversion`` ist die Version dieses DEK, so wie der
    Umschlag sie nennt, aus dem er stammt (E-52).
    """
    session.execute(
        delete(Sitzung).where(Sitzung.benutzer_id == benutzer_id, _abgelaufen(zeitpunkt))
    )
    neu = NeueSitzung(token=secrets.token_hex(32), csrf_token=secrets.token_hex(32))
    hash_ = token_hash(neu.token)
    session.add(
        Sitzung(
            token_hash=hash_,
            benutzer_id=benutzer_id,
            csrf_token=neu.csrf_token,
            angelegt_am=zeitpunkt,
            zuletzt_aktiv=zeitpunkt,
            dek=umschliesse_fuer_sitzung(neu.token, hash_, dek),
            schluesselversion=schluesselversion,
        )
    )
    session.flush()
    return neu


def pruefe_sitzung(session: Session, *, token: str, zeitpunkt: datetime) -> Sitzung | None:
    """Gültige Sitzung zum Token und vermerkt die Aktivität; ``None`` sonst (ohne Commit).

    Hält die Sitzung einen DEK einer anderen als der aktuellen Schlüsselversion des Haushalts,
    wird sie gelöscht (E-52). So entsteht sie, wenn eine Anmeldung ihren Umschlag liest, bevor
    das Entfernen eines Benutzers festgeschrieben ist, und erst danach selbst festschreibt;
    mit dem alten DEK schriebe sie Daten, die niemand mehr öffnet. Damit das Löschen bleibt,
    committet der Aufrufer auch bei ``None``.

    Die Zeile der Sitzung bleibt bis zum Ende der Transaktion gesperrt (``FOR NO KEY UPDATE``).
    Das Entfernen löscht alle anderen Sitzungen des Haushalts und wartet so, bis laufende
    Anfragen fertig sind; die geprüfte Version gilt deshalb für die ganze Anfrage.
    """
    if not _TOKEN.fullmatch(token):
        return None
    sitzung = session.get(Sitzung, token_hash(token), with_for_update={"key_share": True})
    if sitzung is None:
        return None
    if (
        sitzung.zuletzt_aktiv <= zeitpunkt - INAKTIV
        or sitzung.angelegt_am <= zeitpunkt - HOECHSTDAUER
    ):
        return None
    haushalt_id = session.get_one(Benutzer, sitzung.benutzer_id).haushalt_id
    if sitzung.schluesselversion != aktuelle_schluesselversion(session, haushalt_id):
        session.delete(sitzung)
        session.flush()
        return None
    sitzung.zuletzt_aktiv = max(sitzung.zuletzt_aktiv, zeitpunkt)
    return sitzung


def dek_der_sitzung(sitzung: Sitzung, token: str) -> bytes:
    """DEK aus der Sitzungszeile, geöffnet mit dem Token aus dem Cookie.

    Raises:
        RuntimeError: wenn der Umschlag nicht zum Token passt; das kann nur bei einer
            manipulierten Sitzungszeile vorkommen.
    """
    dek = oeffne_aus_sitzung(token, sitzung.token_hash, sitzung.dek)
    if dek is None:
        msg = "Der Schlüssel der Sitzung lässt sich nicht öffnen."
        raise RuntimeError(msg)
    return dek


def beende_sitzung(session: Session, *, token: str) -> None:
    """Sitzung zum Token löschen, falls es sie gibt (ohne Commit)."""
    if _TOKEN.fullmatch(token):
        session.execute(delete(Sitzung).where(Sitzung.token_hash == token_hash(token)))


def beende_alle_sitzungen(session: Session, *, benutzer_id: uuid.UUID) -> None:
    """Alle Sitzungen eines Benutzers löschen, etwa nach einem Passwortwechsel (ohne Commit)."""
    session.execute(delete(Sitzung).where(Sitzung.benutzer_id == benutzer_id))
