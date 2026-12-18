# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme aus anderen Programmen im Terminal (Fachkonzept Kap. 8, 11.2; E-63).

``uebernehmen.sh`` und ``uebernehmen.ps1`` rufen sie im Dienst ``werkzeug`` auf::

    python -m app.kern.uebernahme [--echt] PAKET

Ohne ``--echt`` ist es ein Probelauf: dieselben Prüfungen, nichts wird geschrieben. Gefragt
wird nach Anmeldename und Passwort, am Terminal das Passwort ohne Echo, ohne Terminal als
erste und zweite Zeile der Standardeingabe; nie als Argument. Damit öffnet der Befehl den
Haushaltsschlüssel wie die Anmeldung, mit Sperre und Fehlversuchen wie für den Rechner der
Installation. Er arbeitet mit der Laufzeitrolle (``FINANZMANAGER_DATABASE_URL``), handelt im
Audit-Log als dieser Benutzer, und dieser Benutzer wird Eigentümer des Übernommenen.
Dokumente legt er verschlüsselt in ``FINANZMANAGER_DOKUMENTE`` ab.

Steht ein Benutzer noch vor der ersten Anmeldung nach dem Update auf M9a, bekäme er hier einen
neuen Wiederherstellungsschlüssel, den er nie zu sehen bekäme. Dann bricht der Befehl ab und
bittet, sich zuerst in der Oberfläche anzumelden.

Exit-Codes: 0 nichts gescheitert; 1 das Paket ist abgelehnt oder eine Einheit ist gescheitert;
2 falscher Aufruf; 3 die Anmeldung ist fehlgeschlagen.

Die Texte sind ein Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
"""

import argparse
import getpass
import sys
import uuid
from pathlib import Path
from typing import Final

from argon2 import PasswordHasher
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.db import erzeuge_engine
from app.kern.db.engine import sitzungsfabrik
from app.kern.dokumente import ABLAGE_VARIABLE, ablage_aus_umgebung
from app.kern.module import lade_module
from app.kern.sicherheit import (
    LOKALES_GERAET,
    SPERRDAUER,
    STANDARD_HASHER,
    jetzt,
    melde_an,
    zugang_nach_anmeldung,
)
from app.kern.uebernahme.lauf import uebernimm
from app.kern.uebernahme.register import REGISTER, Abschnittsregister

ANMELDUNG_FEHLGESCHLAGEN: Final = 3
FEHLSCHLAG: Final = (
    "Anmeldung fehlgeschlagen. Anmeldename oder Passwort stimmen nicht, oder die Anmeldung ist"
    f" nach zu vielen Fehlversuchen für {int(SPERRDAUER.total_seconds() // 60)} Minuten gesperrt."
)
ERST_OBERFLAECHE: Final = (
    "Bitte zuerst einmal in der Oberfläche anmelden und den neuen Wiederherstellungsschlüssel"
    " bestätigen; danach die Übernahme erneut starten."
)


class _AnmeldungError(Exception):
    pass


def _melde(text: str, *, fehler: bool = False) -> None:
    """Ausgabe für den Menschen am Terminal, kein Protokoll."""
    (sys.stderr if fehler else sys.stdout).write(text + "\n")


def _frage(text: str, *, geheim: bool) -> str:
    if sys.stdin.isatty():
        return getpass.getpass(text) if geheim else input(text)
    return sys.stdin.readline().rstrip("\r\n")


def oeffne_schluessel(
    fabrik: sessionmaker[Session], anmeldename: str, passwort: str, hasher: PasswordHasher
) -> tuple[uuid.UUID, bytes]:
    """Benutzer und DEK wie bei der Anmeldung; Fehlversuche und Sperre bleiben erhalten.

    Raises:
        _AnmeldungError: wenn die Anmeldung fehlschlägt oder erst die Oberfläche dran ist.
    """
    with fabrik() as session:
        zeitpunkt = jetzt()
        benutzer = melde_an(
            session,
            anmeldename=anmeldename,
            passwort=passwort,
            hasher=hasher,
            zeitpunkt=zeitpunkt,
            geraet=LOKALES_GERAET,
        )
        if benutzer is None:
            session.commit()  # Fehlversuche und Sperre bleiben erhalten
            raise _AnmeldungError(FEHLSCHLAG)
        zugang = zugang_nach_anmeldung(
            session, benutzer=benutzer, passwort=passwort, hasher=hasher, zeitpunkt=zeitpunkt
        )
        if zugang.wiederherstellungsschluessel is not None:
            session.rollback()
            raise _AnmeldungError(ERST_OBERFLAECHE)
        handle_als(session, benutzer.id)
        session.commit()
        return benutzer.id, zugang.dek


def main(
    argumente: list[str] | None = None,
    *,
    hasher: PasswordHasher = STANDARD_HASHER,
    register: Abschnittsregister = REGISTER,
) -> int:
    """Befehl ausführen; Tests übergeben einen billigeren Hasher und ein eigenes Register."""
    parser = argparse.ArgumentParser(
        prog="python -m app.kern.uebernahme",
        description="Bestand aus einem anderen Programm übernehmen; ohne --echt ein Probelauf.",
    )
    parser.add_argument("--echt", action="store_true", help="wirklich übernehmen")
    parser.add_argument("paket", type=Path, help="Übernahmepaket (ZIP-Archiv)")
    args = parser.parse_args(argumente)
    paket: Path = args.paket
    if not paket.is_file():
        _melde(f"Das Übernahmepaket {paket.name} gibt es nicht.", fehler=True)
        return 2
    ablage = ablage_aus_umgebung()
    if ablage is None:
        msg = f"Umgebungsvariable {ABLAGE_VARIABLE} ist nicht gesetzt."
        raise SystemExit(msg)
    lade_module()
    engine = erzeuge_engine()
    try:
        fabrik = sitzungsfabrik(engine)
        anmeldename = _frage("Anmeldename: ", geheim=False)
        passwort = _frage("Passwort: ", geheim=True)
        try:
            benutzer_id, dek = oeffne_schluessel(fabrik, anmeldename, passwort, hasher)
        except _AnmeldungError as fehler:
            _melde(str(fehler), fehler=True)
            return ANMELDUNG_FEHLGESCHLAGEN
        with paket.open("rb") as datei, fabrik() as session:
            bericht = uebernimm(
                datei,
                session=session,
                benutzer_id=benutzer_id,
                dek=dek,
                ablage=ablage,
                echt=args.echt,
                register=register,
                melde=_melde,
            )
    finally:
        engine.dispose()
    for zeile in bericht.zeilen():
        _melde(zeile)
    return 1 if bericht.gescheitert else 0


if __name__ == "__main__":
    sys.exit(main())
