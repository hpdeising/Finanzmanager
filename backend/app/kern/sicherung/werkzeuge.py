# SPDX-License-Identifier: AGPL-3.0-or-later
"""``pg_dump`` und ``pg_restore`` aufrufen (Fachkonzept 11.1, E-44).

Die Programme kommen aus ``FINANZMANAGER_PG_BIN`` (Verzeichnis) oder aus dem Suchpfad. Ihre
Hauptversion muss mindestens die des Servers sein; ``pg_dump`` lehnt ältere selbst ab.

Zugangsdaten gehen über die Umgebung an libpq (``PGPASSWORD`` und Co.), nie auf die
Befehlszeile, wo andere Prozesse sie sehen könnten. Meldungen der Programme werden nicht
weitergegeben; sie können Inhalte der Datenbank zitieren.
"""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from sqlalchemy import URL

from app.kern.db.engine import lies_adresse

PG_BIN_VARIABLE: Final = "FINANZMANAGER_PG_BIN"
_VERSION: Final = re.compile(r"\(PostgreSQL\) (\d+)")


class WerkzeugError(RuntimeError):
    """Ein Programm fehlt, ist zu alt oder ist gescheitert."""


@dataclass(frozen=True, slots=True)
class PgWerkzeuge:
    pg_dump: Path
    pg_restore: Path


def _finde(name: str, verzeichnis: str | None) -> Path:
    if verzeichnis:
        pfad = Path(verzeichnis) / name
        if not pfad.is_file():
            msg = f"{name} fehlt in {PG_BIN_VARIABLE}."
            raise WerkzeugError(msg)
        return pfad
    gefunden = shutil.which(name)
    if gefunden is None:
        msg = f"{name} nicht gefunden; {PG_BIN_VARIABLE} auf das Verzeichnis setzen."
        raise WerkzeugError(msg)
    return Path(gefunden)


def hauptversion(programm: Path) -> int:
    ausgabe = subprocess.run(  # noqa: S603 - fester Pfad, feste Argumente
        [programm, "--version"], capture_output=True, text=True, check=False, timeout=30
    ).stdout
    treffer = _VERSION.search(ausgabe)
    if treffer is None:
        msg = f"Version von {programm.name} nicht erkennbar."
        raise WerkzeugError(msg)
    return int(treffer.group(1))


def pg_werkzeuge(server_hauptversion: int) -> PgWerkzeuge:
    """Programme suchen und prüfen, dass sie zum Server passen.

    Raises:
        WerkzeugError: wenn eines fehlt oder älter als der Server ist.
    """
    verzeichnis = os.environ.get(PG_BIN_VARIABLE)
    werkzeuge = PgWerkzeuge(
        pg_dump=_finde("pg_dump", verzeichnis), pg_restore=_finde("pg_restore", verzeichnis)
    )
    for programm in (werkzeuge.pg_dump, werkzeuge.pg_restore):
        if hauptversion(programm) < server_hauptversion:
            msg = f"{programm.name} ist älter als der Server (PostgreSQL {server_hauptversion})."
            raise WerkzeugError(msg)
    return werkzeuge


def umgebung(url: str | URL) -> dict[str, str]:
    """Umgebung für libpq aus einer SQLAlchemy-Adresse; nur Host, Port, Rolle, Passwort, DB."""
    adresse = lies_adresse(url)
    werte = {
        "PGHOST": adresse.host,
        "PGPORT": None if adresse.port is None else str(adresse.port),
        "PGUSER": adresse.username,
        "PGPASSWORD": adresse.password,
        "PGDATABASE": adresse.database,
    }
    basis = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    basis.update({k: v for k, v in werte.items() if v})
    return basis


def fuehre_aus(
    programm: Path, argumente: list[str], url: str | URL, *, eingabe: bytes | None = None
) -> bytes:
    """Programm mit der Verbindung aus ``url`` ausführen; gibt die Standardausgabe zurück.

    Raises:
        WerkzeugError: bei einem Exit-Code ungleich null; nur Programm und Code, nicht der Text.
    """
    ergebnis = subprocess.run(  # noqa: S603 - Pfad geprüft, Argumente aus diesem Paket
        [programm, *argumente],
        input=eingabe,
        capture_output=True,
        env=umgebung(url),
        check=False,
    )
    if ergebnis.returncode != 0:
        msg = f"{programm.name} ist gescheitert (Exit-Code {ergebnis.returncode})."
        raise WerkzeugError(msg)
    return ergebnis.stdout
