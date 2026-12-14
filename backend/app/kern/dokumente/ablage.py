# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ablage der verschlüsselten Dokumente im Dateisystem (Fachkonzept 11.1).

Je Dokument eine Datei, benannt nach seiner ID; der Inhalt ist schon verschlüsselt
(``verschluesselung.py``). Das Verzeichnis kommt aus ``FINANZMANAGER_DOKUMENTE``; im
Testbetrieb ist es ein eigenes Volume, das eine Sicherung zusammen mit der Datenbank erfasst
(Entscheidung A vom 08.12.2026, M8-4).
"""

import os
import uuid
from pathlib import Path
from typing import Final

ABLAGE_VARIABLE: Final = "FINANZMANAGER_DOKUMENTE"


class Ablage:
    """Dateien der Dokumente in einem Verzeichnis, das es schon gibt."""

    def __init__(self, verzeichnis: Path) -> None:
        if not verzeichnis.is_dir():
            msg = f"{ABLAGE_VARIABLE} zeigt auf kein Verzeichnis."
            raise ValueError(msg)
        self.verzeichnis = verzeichnis
        self._basis = os.path.realpath(verzeichnis)

    def _pfad(self, dokument_id: uuid.UUID, *, zwischen: bool = False) -> Path:
        """Pfad der Datei (oder ihres Zwischennamens) direkt im Verzeichnis der Ablage.

        Eine UUID führt nie aus dem Verzeichnis; die Prüfung sichert das trotzdem ab, damit
        kein anderer Aufrufer mit einem fremden Namen daran vorbeikommt.

        Raises:
            ValueError: wenn der Pfad nicht direkt im Verzeichnis der Ablage läge.
        """
        name = f".{dokument_id}.neu" if zwischen else str(dokument_id)
        pfad = os.path.normpath(os.path.join(self._basis, name))
        if not pfad.startswith(self._basis + os.sep) or os.path.dirname(pfad) != self._basis:
            msg = "Der Pfad läge nicht direkt in der Ablage."
            raise ValueError(msg)
        return Path(pfad)

    def schreibe(self, dokument_id: uuid.UUID, inhalt: bytes) -> None:
        """Neue Datei schreiben; erst vollständig unter einem Zwischennamen, dann umbenennen.

        Raises:
            FileExistsError: wenn es die Datei schon gibt.
        """
        ziel = self._pfad(dokument_id)
        if ziel.exists():
            raise FileExistsError(ziel.name)
        self._schreibe(dokument_id, inhalt)

    def ersetze(self, dokument_id: uuid.UUID, inhalt: bytes) -> None:
        """Vorhandene Datei ersetzen, etwa beim Schlüsselwechsel (E-52); wie ``schreibe`` erst
        vollständig unter einem Zwischennamen, dann umbenennen. Ein Zwischenstand aus einem
        abgebrochenen Lauf wird verworfen."""
        self._pfad(dokument_id, zwischen=True).unlink(missing_ok=True)
        self._schreibe(dokument_id, inhalt)

    def _schreibe(self, dokument_id: uuid.UUID, inhalt: bytes) -> None:
        ziel = self._pfad(dokument_id)
        zwischen = self._pfad(dokument_id, zwischen=True)
        deskriptor = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(deskriptor, "wb") as datei:
                datei.write(inhalt)
                datei.flush()
                os.fsync(datei.fileno())
            os.replace(zwischen, ziel)
        except BaseException:
            zwischen.unlink(missing_ok=True)
            raise
        verzeichnis = os.open(self.verzeichnis, os.O_RDONLY)
        try:
            os.fsync(verzeichnis)
        finally:
            os.close(verzeichnis)

    def lies(self, dokument_id: uuid.UUID) -> bytes | None:
        """Inhalt der Datei; ``None``, wenn sie fehlt."""
        try:
            return self._pfad(dokument_id).read_bytes()
        except FileNotFoundError:
            return None

    def enthaelt_dokumente(self) -> bool:
        """Liegt mindestens eine Dokumentdatei im Verzeichnis? Zwischenstände zählen nicht.

        Ist das Verzeichnis leer, obwohl die Datenbank Dokumente kennt, ist meist das Volume
        nicht eingebunden; dann darf nichts so tun, als wären die Dateien verloren.
        """
        for eintrag in os.scandir(self._basis):
            try:
                uuid.UUID(eintrag.name)
            except ValueError:
                continue
            if eintrag.is_file(follow_symlinks=False):
                return True
        return False

    def loesche(self, dokument_id: uuid.UUID) -> None:
        """Datei entfernen; fehlt sie schon, ist nichts zu tun."""
        self._pfad(dokument_id).unlink(missing_ok=True)


def ablage_aus_umgebung() -> Ablage | None:
    """Ablage aus ``FINANZMANAGER_DOKUMENTE``; ``None``, wenn die Variable fehlt."""
    verzeichnis = os.environ.get(ABLAGE_VARIABLE)
    return Ablage(Path(verzeichnis)) if verzeichnis else None
