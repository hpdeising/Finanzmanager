# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente ablegen, lesen und löschen (Fachkonzept 11.1; Entscheidung vom 08.12.2026).

Erlaubt sind PDF, JPEG und PNG bis 20 MiB. Die Art bestimmt der Inhalt, nicht der Dateiname
und nicht der Typ, den der Browser angibt. Gespeichert wird der Inhalt nur verschlüsselt mit
dem DEK der aktuellen Schlüsselversion; die Datenbank hält Art, Dateiname, SHA-256 des
Klartexts, Größe und Schlüsselversion. Während eines Schlüsselwechsels (E-52) liest sie auch
Dokumente der alten Version. Ein gelöschtes Dokument ist endgültig weg; in älteren Sicherungen
bleibt es bis zu deren Ablauf enthalten.

Die Fehlermeldungen nennen keine Dateinamen und keine Inhalte (CLAUDE.md, Logs).
"""

import hashlib
import uuid
from enum import StrEnum
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente.ablage import Ablage
from app.kern.dokumente.modelle import HOECHSTGROESSE, Dokument
from app.kern.dokumente.verschluesselung import entschluessele, verschluessele
from app.kern.sicherheit.schluesselbund import schluesselbund


class Dateiart(StrEnum):
    PDF = "pdf"
    JPEG = "jpeg"
    PNG = "png"


MEDIENTYP: Final = {
    Dateiart.PDF: "application/pdf",
    Dateiart.JPEG: "image/jpeg",
    Dateiart.PNG: "image/png",
}

# Signaturen am Dateianfang: PDF nach ISO 32000, JPEG (SOI und erster Marker), PNG.
_SIGNATUREN: Final = (
    (b"%PDF-", Dateiart.PDF),
    (b"\xff\xd8\xff", Dateiart.JPEG),
    (b"\x89PNG\r\n\x1a\n", Dateiart.PNG),
)


class DokumentUngueltigError(ValueError):
    """Datei oder Dateiname passen nicht; die Meldung ist für den Benutzer gedacht."""


class DokumentUnbekanntError(LookupError):
    """Kein Dokument mit dieser ID im Haushalt."""


class DokumentBeschaedigtError(RuntimeError):
    """Die Datei fehlt, lässt sich nicht entschlüsseln oder passt nicht zur Prüfsumme."""


def erkenne_dateiart(daten: bytes) -> Dateiart | None:
    """Art nach dem Inhalt; ``None`` für alles außer PDF, JPEG und PNG."""
    for signatur, art in _SIGNATUREN:
        if daten.startswith(signatur):
            return art
    return None


def normalisiere_dateiname(eingabe: str) -> str:
    """Nur der letzte Teil eines Pfads, ohne Leerzeichen am Rand, 1 bis 255 Zeichen.

    Raises:
        DokumentUngueltigError: bei leerem Namen, Steuerzeichen oder mehr als 255 Zeichen.
    """
    name = eingabe.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name in {".", ".."}:
        msg = "Der Dateiname fehlt."
        raise DokumentUngueltigError(msg)
    if len(name) > 255:
        msg = "Der Dateiname ist länger als 255 Zeichen."
        raise DokumentUngueltigError(msg)
    if any(ord(zeichen) < 32 or 127 <= ord(zeichen) < 160 for zeichen in name):
        msg = "Der Dateiname enthält Steuerzeichen."
        raise DokumentUngueltigError(msg)
    return name


def lege_dokument_an(
    session: Session,
    ablage: Ablage,
    *,
    haushalt_id: uuid.UUID,
    dek: bytes,
    dateiname: str,
    daten: bytes,
) -> Dokument:
    """Datei prüfen, verschlüsselt ablegen und das Dokument anlegen (ohne Commit).

    Die Datei liegt danach schon in der Ablage. Scheitert der Commit, entfernt der Aufrufer
    sie mit ``Ablage.loesche``.

    Raises:
        DokumentUngueltigError: bei leerer, zu großer oder nicht erlaubter Datei.
    """
    name = normalisiere_dateiname(dateiname)
    if not daten:
        msg = "Die Datei ist leer."
        raise DokumentUngueltigError(msg)
    if len(daten) > HOECHSTGROESSE:
        msg = "Die Datei ist größer als 20 MiB."
        raise DokumentUngueltigError(msg)
    art = erkenne_dateiart(daten)
    if art is None:
        msg = "Erlaubt sind nur PDF, JPEG und PNG."
        raise DokumentUngueltigError(msg)
    version = schluesselbund(session, haushalt_id, dek).version
    dokument = Dokument(
        id=uuid.uuid4(),
        haushalt_id=haushalt_id,
        art=art.value,
        dateiname=name,
        sha256=hashlib.sha256(daten).digest(),
        groesse=len(daten),
        schluesselversion=version,
    )
    ablage.schreibe(dokument.id, verschluessele(dek, dokument.id, version, daten))
    session.add(dokument)
    session.flush()
    return dokument


def dokument(session: Session, *, haushalt_id: uuid.UUID, dokument_id: uuid.UUID) -> Dokument:
    """Dokument des Haushalts.

    Raises:
        DokumentUnbekanntError: wenn es im Haushalt kein Dokument mit dieser ID gibt.
    """
    gefunden = session.scalars(
        select(Dokument).where(Dokument.id == dokument_id, Dokument.haushalt_id == haushalt_id)
    ).one_or_none()
    if gefunden is None:
        raise DokumentUnbekanntError(str(dokument_id))
    return gefunden


def lies_dokument(
    session: Session,
    ablage: Ablage,
    *,
    haushalt_id: uuid.UUID,
    dek: bytes,
    dokument_id: uuid.UUID,
) -> tuple[Dokument, bytes]:
    """Dokument und entschlüsselter Inhalt, geprüft gegen SHA-256 und Größe.

    Raises:
        DokumentUnbekanntError: wenn es im Haushalt kein Dokument mit dieser ID gibt.
        DokumentBeschaedigtError: wenn die Datei fehlt oder nicht zum Dokument passt.
    """
    gefunden = dokument(session, haushalt_id=haushalt_id, dokument_id=dokument_id)
    bund = schluesselbund(session, haushalt_id, dek)
    schluessel = bund.dek_fuer(gefunden.schluesselversion)
    inhalt = ablage.lies(gefunden.id)
    klartext = (
        None
        if inhalt is None or schluessel is None
        else entschluessele(schluessel, gefunden.id, gefunden.schluesselversion, inhalt)
    )
    if klartext is None and inhalt is not None and gefunden.schluesselversion == bund.alte_version:
        # Ein abgebrochener Abschnitt des Schlüsselwechsels kann die Datei schon ersetzt haben,
        # ohne dass die Datenbank es weiß; der nächste Abschnitt trägt die Version nach.
        klartext = entschluessele(bund.dek, gefunden.id, bund.version, inhalt)
    if (
        klartext is None
        or len(klartext) != gefunden.groesse
        or hashlib.sha256(klartext).digest() != gefunden.sha256
    ):
        msg = "Das Dokument ist beschädigt oder fehlt in der Ablage."
        raise DokumentBeschaedigtError(msg)
    return gefunden, klartext


def loesche_dokument(
    session: Session, ablage: Ablage, *, haushalt_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    """Dokument endgültig löschen: erst den Eintrag (mit Commit), dann die Datei.

    Verweise der Module auf das Dokument entfernt die Datenbank mit (ON DELETE CASCADE). Die
    Datei wird erst nach dem Commit entfernt; scheitert das, bleibt eine Datei ohne Eintrag,
    nie ein Eintrag ohne Datei.

    Raises:
        DokumentUnbekanntError: wenn es im Haushalt kein Dokument mit dieser ID gibt.
    """
    gefunden = dokument(session, haushalt_id=haushalt_id, dokument_id=dokument_id)
    session.delete(gefunden)
    session.commit()
    ablage.loesche(dokument_id)
