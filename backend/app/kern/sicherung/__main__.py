# SPDX-License-Identifier: AGPL-3.0-or-later
"""Befehle für Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44).

Im Testbetrieb rufen ``sichern.sh`` und ``wiederherstellen.sh`` sie im Dienst ``werkzeug``
auf::

    python -m app.kern.sicherung sichern [--ziel VERZEICHNIS]
    python -m app.kern.sicherung wiederherstellen [--nur-pruefen] [--nur-schluessel] DATEI
    python -m app.kern.sicherung dienst

``--nur-pruefen`` spielt die Sicherung nur zur Probe ein und prüft sie; der laufende Bestand
bleibt, und die Anwendung muss dafür nicht stehen. ``--nur-schluessel`` nimmt nur den
Wiederherstellungsschlüssel an, nicht das Passwort; so prüft der Installer den aufgeschriebenen
Schlüssel.

``dienst`` läuft dauerhaft als Dienst ``sicherung``, erstellt eine Sicherung, sobald die
Anwendung einen Auftrag anlegt, und sichert täglich (``dienst.py``, ``zeitplan.py``).

Gelesen werden ``FINANZMANAGER_MIGRATION_DATABASE_URL`` (Eigentümerrolle),
``FINANZMANAGER_ADMIN_DATABASE_URL`` (Superuser, nur zum Wiederherstellen),
``FINANZMANAGER_DOKUMENTE``, ``FINANZMANAGER_SICHERUNGEN`` (Ziel, wenn ``--ziel`` fehlt),
``FINANZMANAGER_SICHERUNG_UHRZEIT`` (Termin der täglichen Sicherung, ``HH:MM``, Vorgabe 03:30)
und ``FINANZMANAGER_PG_BIN``. Passwort oder Wiederherstellungsschlüssel kommen von der Tastatur
(ohne Echo) oder, ohne Terminal, als erste Zeile der Standardeingabe; nie als Argument.
Meldungen nennen keine Inhalte, nur Dateinamen, Zahlen und IDs. Allein die Rückfrage vor dem
Umschalten nennt die Anmeldenamen von Benutzern, die im laufenden Bestand entfernt sind und mit
der Sicherung zurückkämen (Fachkonzept 11.1, E-56); sie steht im Terminal, in keinem Protokoll.
Die Antwort kommt von der Tastatur oder, ohne Terminal, als nächste Zeile der Standardeingabe;
nur „ja“ schaltet um. Die Probe fragt nicht, sie nennt nur die Zahl. ``sichern`` vermerkt
jeden Versuch in ``sicherungsstand`` wie der Dienst (``stand.py``).

Exit-Codes: 0 Erfolg; 3 (``GEHEIMNIS_FALSCH``) Passwort oder Schlüssel öffnet die Sicherung
nicht; jeder andere Fehlschlag (ungültige Sicherung, Befunde des Prüflaufs, Werkzeuge) endet mit
1. So unterscheidet der Installer einen falschen Schlüssel von einem Defekt der Sicherung.
"""

import argparse
import getpass
import os
import signal
import sys
from datetime import time
from pathlib import Path
from types import FrameType

from app.kern.db.bootstrap import ADMIN_URL_VARIABLE, MIGRATION_URL_VARIABLE
from app.kern.dokumente.ablage import ABLAGE_VARIABLE
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherung import dienst as sicherungsdienst
from app.kern.sicherung.erstellen import (
    SICHERUNGEN_VARIABLE,
    SicherungNichtMoeglichError,
    erstelle_sicherung,
)
from app.kern.sicherung.format import SicherungUngueltigError
from app.kern.sicherung.rueckkehr import Rueckkehr
from app.kern.sicherung.stand import vermerke, vermerke_still
from app.kern.sicherung.werkzeuge import WerkzeugError
from app.kern.sicherung.wiederherstellen import (
    GeheimnisFalschError,
    PruefungFehlgeschlagenError,
    RueckkehrAbgelehntError,
    stelle_wieder_her,
)
from app.kern.sicherung.zeitplan import STANDARD_UHRZEIT, UHRZEIT_VARIABLE, lies_uhrzeit

GEHEIMNIS_FALSCH = 3
"""Exit-Code, wenn Passwort oder Wiederherstellungsschlüssel die Sicherung nicht öffnet."""


def _melde(text: str, *, fehler: bool = False) -> None:
    """Ausgabe der Befehlszeile; Meldungen für den Menschen am Terminal, kein Protokoll."""
    (sys.stderr if fehler else sys.stdout).write(text + "\n")


def _dokumente(anzahl: int) -> str:
    return "1 Dokument" if anzahl == 1 else f"{anzahl} Dokumente"


def _umgebung(variable: str) -> str:
    wert = os.environ.get(variable)
    if not wert:
        msg = f"Umgebungsvariable {variable} ist nicht gesetzt."
        raise SystemExit(msg)
    return wert


def _ablage() -> Path | None:
    wert = os.environ.get(ABLAGE_VARIABLE)
    return Path(wert) if wert else None


def _geheimnis(*, nur_schluessel: bool = False) -> str:
    if sys.stdin.isatty():
        if nur_schluessel:
            return getpass.getpass("Wiederherstellungsschlüssel: ")
        return getpass.getpass(
            "Passwort oder Wiederherstellungsschlüssel aus der Zeit der Sicherung: "
        )
    return sys.stdin.readline().rstrip("\r\n")


def _personen(anzahl: int) -> str:
    return "1 Person" if anzahl == 1 else f"{anzahl} Personen"


def _stimme_zu(zurueck: list[Rueckkehr]) -> bool:
    """Rückfrage vor dem Umschalten, wenn entfernte Benutzer zurückkämen (E-56)."""
    namen = ", ".join(r.anmeldename for r in zurueck)
    einzeln = len(zurueck) == 1
    _melde(
        f"Die Sicherung bringt {_personen(len(zurueck))} zurück, die inzwischen entfernt"
        f" {'ist' if einzeln else 'sind'}: {namen}."
    )
    _melde(
        ("Ihr Passwort" if einzeln else "Ihre Passwörter")
        + " aus der Zeit der Sicherung "
        + ("öffnet" if einzeln else "öffnen")
        + " danach wieder den Finanzmanager, bis ein Verwalter sie auf der Seite „Haushalt“"
        " erneut entfernt."
    )
    frage = "Trotzdem wiederherstellen? Ja oder nein: "
    if sys.stdin.isatty():
        antwort = input(frage)
    else:
        sys.stdout.write(frage + "\n")
        antwort = sys.stdin.readline()
    return antwort.strip().casefold() == "ja"


def sichern(ziel: Path | None) -> int:
    verzeichnis = ziel or Path(_umgebung(SICHERUNGEN_VARIABLE))
    if not verzeichnis.is_dir():
        msg = f"Das Ziel {verzeichnis} ist kein Verzeichnis."
        raise SystemExit(msg)
    owner_url = _umgebung(MIGRATION_URL_VARIABLE)
    zeitpunkt = jetzt()
    try:
        ergebnis = erstelle_sicherung(
            owner_url=owner_url, ablage=_ablage(), ziel=verzeichnis, zeitpunkt=zeitpunkt
        )
    except Exception as fehler:
        vermerke_still(owner_url, fehler)
        raise
    vermerke(owner_url, "erfolg", zeitpunkt=zeitpunkt)
    _melde(f"Gesichert: {ergebnis.pfad.name} ({_dokumente(ergebnis.dokumente)}).")
    for pfad in ergebnis.geloescht:
        _melde(f"Nach der Aufbewahrung (7 tägliche, 4 wöchentliche) gelöscht: {pfad.name}")
    return 0


def _uhrzeit() -> time:
    wert = os.environ.get(UHRZEIT_VARIABLE)
    if not wert:
        return STANDARD_UHRZEIT
    try:
        return lies_uhrzeit(wert)
    except ValueError as fehler:
        msg = f"{UHRZEIT_VARIABLE}: {fehler}"
        raise SystemExit(msg) from None


def _beende(_signal: int, _rahmen: FrameType | None) -> None:
    raise SystemExit(0)


def dienst() -> int:
    """Dauerhaft laufen; ``docker compose stop`` beendet mit SIGTERM."""
    verzeichnis = Path(_umgebung(SICHERUNGEN_VARIABLE))
    if not verzeichnis.is_dir():
        msg = f"Das Ziel {verzeichnis} ist kein Verzeichnis."
        raise SystemExit(msg)
    uhrzeit = _uhrzeit()
    signal.signal(signal.SIGTERM, _beende)
    _melde(f"Sicherungsdienst bereit; Ziel {verzeichnis}, täglich um {uhrzeit:%H:%M} Uhr.")
    sicherungsdienst.laufe(
        owner_url=_umgebung(MIGRATION_URL_VARIABLE),
        ablage=_ablage(),
        ziel=verzeichnis,
        uhrzeit=uhrzeit,
    )
    return 0


def wiederherstellen(
    datei: Path, *, nur_pruefen: bool = False, nur_schluessel: bool = False
) -> int:
    if not datei.is_file():
        msg = f"Die Sicherung {datei} gibt es nicht."
        raise SystemExit(msg)
    try:
        bericht = stelle_wieder_her(
            datei,
            _geheimnis(nur_schluessel=nur_schluessel),
            admin_url=_umgebung(ADMIN_URL_VARIABLE),
            owner_url=_umgebung(MIGRATION_URL_VARIABLE),
            ablage=_ablage(),
            nur_pruefen=nur_pruefen,
            nur_schluessel=nur_schluessel,
            zustimmung=_stimme_zu,
        )
    except PruefungFehlgeschlagenError as fehler:
        for befund in fehler.befunde:
            _melde(befund, fehler=True)
        raise SystemExit(str(fehler)) from None
    befund = (
        f"Stand {bericht.revision}, {_dokumente(bericht.dokumente)},"
        f" {bericht.entschluesselt} davon zur Probe entschlüsselt"
    )
    if bericht.umgeschaltet:
        _melde(f"Wiederhergestellt: {befund}. Bitte neu anmelden.")
        if bericht.zurueck:
            _melde(
                "Danach bitte die zurückgekehrten Personen auf der Seite „Haushalt“ erneut"
                " entfernen; die Oberfläche erinnert den Verwalter daran."
            )
    else:
        _melde(f"Probe bestanden: {befund}; nichts ersetzt, der Finanzmanager läuft weiter.")
        if bericht.zurueck:
            _melde(
                f"Beim Wiederherstellen kämen {_personen(len(bericht.zurueck))} zurück, die"
                " inzwischen entfernt sind; das Skript fragt dann nach."
            )
    return 0


def main(argumente: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.kern.sicherung")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    befehl_sichern = befehle.add_parser("sichern", help="Datenbank und Dokumente sichern")
    befehl_sichern.add_argument("--ziel", type=Path, default=None)
    befehl_wieder = befehle.add_parser("wiederherstellen", help="Sicherung einspielen")
    befehl_wieder.add_argument(
        "--nur-pruefen",
        action="store_true",
        help="nur zur Probe einspielen und prüfen, den laufenden Bestand nicht ersetzen",
    )
    befehl_wieder.add_argument(
        "--nur-schluessel",
        action="store_true",
        help="nur den Wiederherstellungsschlüssel annehmen, nicht das Passwort",
    )
    befehl_wieder.add_argument("datei", type=Path)
    befehle.add_parser("dienst", help="Aufträge der Anwendung dauerhaft abarbeiten")
    args = parser.parse_args(argumente)
    try:
        if args.befehl == "sichern":
            return sichern(args.ziel)
        if args.befehl == "dienst":
            return dienst()
        return wiederherstellen(
            args.datei, nur_pruefen=args.nur_pruefen, nur_schluessel=args.nur_schluessel
        )
    except GeheimnisFalschError as fehler:
        _melde(str(fehler), fehler=True)
        return GEHEIMNIS_FALSCH
    except (
        SicherungNichtMoeglichError,
        SicherungUngueltigError,
        WerkzeugError,
        RueckkehrAbgelehntError,
    ) as fehler:
        raise SystemExit(str(fehler)) from None


if __name__ == "__main__":
    sys.exit(main())
