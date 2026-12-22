# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederherstellungsprobe im Installer (Fachkonzept Kap. 11.1, Schritt 7 der Installation).

Der gemeinsame Teil (``installer/gemeinsam/installieren.sh``) wartet nach dem Start auf die
erste Sicherung und prüft dann mit ``wiederherstellen.sh --nur-pruefen --nur-schluessel``, ob der
aufgeschriebene Wiederherstellungsschlüssel sie öffnet. Die Probe fragt am Terminal; deshalb
laufen diese Tests in einem Pseudo-Terminal. ``wiederherstellen.sh`` und ``sleep`` sind
Attrappen: Die eine liest den Schlüssel von der Tastatur, die andere lässt die erste Sicherung
erscheinen oder bricht mit Strg+C ab. Getestet über ``installer/linux/install.sh``; macOS teilt
den Schritt.
"""

from __future__ import annotations

import os
import pty
import subprocess
from pathlib import Path

import pytest

from tests.installer.test_install_linux import (
    Installation,
    Lauf,
    _ausfuehrbar,  # pyright: ignore[reportPrivateUsage]
    baue_installation,
)

SCHLUESSEL = "AB12-CD34-EF56-GH78"
SICHERUNG = "finanzmanager-20261209T150000Z.sicherung"
PROBE = "./wiederherstellen.sh --nur-pruefen --nur-schluessel"

# Liest den Schlüssel wie der Dienst werkzeug von der Standardeingabe; protokolliert nur, ob sie
# ein Terminal ist, nie den Schlüssel. Ein falscher Schlüssel endet wie im Dienst mit Exit-Code 3.
# ATTRAPPE_DEFEKT=CODE lässt die Probe aus anderem Grund scheitern, etwa an Befunden des Prüflaufs.
WIEDERHERSTELLEN = """#!/bin/sh
cd "$(dirname "$0")"
if [ -t 0 ]; then eingabe=terminal; else eingabe=umgeleitet; fi
echo "wiederherstellen.sh $* | $eingabe" >> "$PROTOKOLL"
IFS= read -r schluessel || schluessel=""
if [ -n "${ATTRAPPE_DEFEKT:-}" ]; then
    echo "Prüflauf: 1 Befund in der Sicherung." >&2
    exit "$ATTRAPPE_DEFEKT"
fi
if [ "$schluessel" != "$ATTRAPPE_SCHLUESSEL" ]; then
    echo "Das ist nicht der Wiederherstellungsschlüssel aus der Zeit der Sicherung." >&2
    exit 3
fi
"""

# Jeder Aufruf ist ein Wartezyklus. Nach ATTRAPPE_SICHERUNG_NACH Zyklen liegt die erste
# Sicherung im Ziel; nach ATTRAPPE_ABBRUCH_NACH Zyklen drückt jemand Strg+C.
SLEEP = """#!/bin/sh
echo "sleep $*" >> "$PROTOKOLL"
zyklen=$(( $(cat "$PROTOKOLL.zyklen" 2>/dev/null || echo 0) + 1 ))
echo "$zyklen" > "$PROTOKOLL.zyklen"
if [ "$zyklen" -ge "${ATTRAPPE_SICHERUNG_NACH:-999}" ]; then
    : > "sicherungen/finanzmanager-20261209T150000Z.sicherung"
fi
if [ "$zyklen" -ge "${ATTRAPPE_ABBRUCH_NACH:-999}" ]; then
    kill -INT "$PPID"
fi
[ "$zyklen" -lt 50 ]
"""


@pytest.fixture
def inst(tmp_path: Path) -> Installation:
    installation = baue_installation(tmp_path)
    _ausfuehrbar(installation.ordner / "wiederherstellen.sh", WIEDERHERSTELLEN)
    _ausfuehrbar(installation.bin / "sleep", SLEEP)
    return installation


def im_terminal(inst: Installation, *args: str, eingabe: str, **umgebung: str) -> Lauf:
    """Startet install.sh mit einem Pseudo-Terminal als Standardeingabe.

    Die Eingabe liegt vorher im Terminal bereit; das Skript liest sie zeilenweise wie getippt.
    """
    env = {
        "PATH": str(inst.bin),
        "HOME": str(inst.home),
        "PROTOKOLL": str(inst.protokoll),
        "ATTRAPPE_SCHLUESSEL": SCHLUESSEL,
    }
    env.update(umgebung)
    steuerung, terminal = pty.openpty()
    try:
        os.write(steuerung, eingabe.encode())
        ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
            [str(inst.ordner / "installer" / "linux" / "install.sh"), *args],
            stdin=terminal,
            capture_output=True,
            text=True,
            env=env,
            cwd=inst.home,
            check=False,
            timeout=30,
        )
    finally:
        os.close(terminal)
        os.close(steuerung)
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


def proben(inst: Installation) -> list[str]:
    return [a for a in inst.aufrufe() if a.startswith("wiederherstellen.sh")]


def wartezyklen(inst: Installation) -> int:
    return len([a for a in inst.aufrufe() if a.startswith("sleep")])


def lege_sicherung_an(inst: Installation) -> None:
    ziel = inst.ordner / "sicherungen"
    ziel.mkdir(mode=0o700, exist_ok=True)
    (ziel / "finanzmanager-20261208T033000Z.sicherung").write_bytes(b"")
    (ziel / SICHERUNG).write_bytes(b"")


def test_wartet_auf_die_erste_sicherung_und_prueft_sie(inst: Installation) -> None:
    lauf = im_terminal(inst, eingabe=f"\n\n\n{SCHLUESSEL}\n", ATTRAPPE_SICHERUNG_NACH="3")
    assert lauf.code == 0, lauf.fehler
    assert "7. Wiederherstellungsprobe" in lauf.aus
    assert "Leg jetzt im Browser (http://127.0.0.1:8080) den Haushalt" in lauf.aus
    code = inst.env_werte()["FINANZMANAGER_EINMALCODE"][0]
    assert f"Einmalcode {code}" in lauf.aus
    assert f"Abbrechen mit Strg+C; die Probe dann später mit: {PROBE}" in lauf.aus
    assert f"Erste Sicherung: {SICHERUNG}" in lauf.aus
    assert "Probe bestanden" in lauf.aus
    assert wartezyklen(inst) == 3
    # Probe über die neue Sicherung, mit dem Schlüssel von der Tastatur, nicht als Argument.
    assert proben(inst) == [
        f"wiederherstellen.sh --nur-pruefen --nur-schluessel ./sicherungen/{SICHERUNG} | terminal"
    ]


def test_schluessel_landet_in_keiner_datei(inst: Installation) -> None:
    lauf = im_terminal(inst, eingabe=f"\n\n\n{SCHLUESSEL}\n", ATTRAPPE_SICHERUNG_NACH="1")
    assert lauf.code == 0, lauf.fehler
    assert SCHLUESSEL not in lauf.aus
    assert SCHLUESSEL not in lauf.fehler
    for pfad in [*inst.ordner.rglob("*"), *inst.protokoll.parent.glob("protokoll*")]:
        if pfad.is_file():
            assert SCHLUESSEL.encode() not in pfad.read_bytes(), pfad


def test_falscher_schluessel(inst: Installation) -> None:
    lauf = im_terminal(inst, eingabe="\n\n\nFALSCH-0000\n", ATTRAPPE_SICHERUNG_NACH="1")
    assert lauf.code == 1
    assert "Die Probe ist gescheitert" in lauf.fehler
    assert "Bitte den aufgeschriebenen Schlüssel prüfen" in lauf.fehler
    assert "neuen Wiederherstellungsschlüssel anlegen" in lauf.fehler
    assert PROBE in lauf.fehler
    assert "Probe bestanden" not in lauf.aus


@pytest.mark.parametrize("code", ["1", "2", "125"])
def test_anderer_fehlschlag_liegt_nicht_am_schluessel(inst: Installation, code: str) -> None:
    """Befunde des Prüflaufs, eine ungültige Sicherung oder Docker: kein Rat zum Schlüssel."""
    lauf = im_terminal(
        inst, eingabe=f"\n\n\n{SCHLUESSEL}\n", ATTRAPPE_SICHERUNG_NACH="1", ATTRAPPE_DEFEKT=code
    )
    assert lauf.code != 0
    assert "Prüflauf: 1 Befund in der Sicherung." in lauf.fehler
    assert (
        "Die Probe ist gescheitert, siehe Meldung oben. Das liegt nicht an deinem"
        " Wiederherstellungsschlüssel." in lauf.fehler
    )
    assert "Bitte den aufgeschriebenen Schlüssel prüfen" not in lauf.fehler
    assert "neuen Wiederherstellungsschlüssel" not in lauf.fehler
    assert "öffnet die Sicherung nicht" not in lauf.fehler
    assert "Probe bestanden" not in lauf.aus


def test_abbrechen_beim_warten(inst: Installation) -> None:
    lauf = im_terminal(inst, eingabe="\n\n\n", ATTRAPPE_ABBRUCH_NACH="2")
    assert lauf.code == 130
    assert "Probe abgebrochen" in lauf.fehler
    assert PROBE in lauf.fehler
    assert str(inst.ordner) in lauf.fehler
    assert proben(inst) == []
    # Installiert ist trotzdem: .env und gestartete Container bleiben.
    assert inst.gestartet()
    assert inst.env_datei.exists()


@pytest.mark.parametrize("antwort", ["\n", "j\n", "J\n"])
def test_erneuter_aufruf_bietet_die_probe_an(inst: Installation, antwort: str) -> None:
    lege_sicherung_an(inst)
    lauf = im_terminal(inst, eingabe=f"\n\n\n{antwort}{SCHLUESSEL}\n")
    assert lauf.code == 0, lauf.fehler
    assert "Probe mit deinem Wiederherstellungsschlüssel über die jüngste Sicherung? (j/n) [j]" in (
        lauf.fehler
    )
    assert "Leg jetzt im Browser" not in lauf.aus
    assert wartezyklen(inst) == 0
    assert proben(inst) == [
        f"wiederherstellen.sh --nur-pruefen --nur-schluessel ./sicherungen/{SICHERUNG} | terminal"
    ]
    assert "Probe bestanden" in lauf.aus


def test_warten_bei_eingerichtetem_haushalt_ohne_einmalcode(inst: Installation) -> None:
    """Neues Ziel oder Abbruch vor der ersten Sicherung: Der Haushalt steht schon, eine Sicherung
    fehlt noch. Dann nennt das Skript, wie sie entsteht, statt die Einrichtung zu verlangen."""
    lauf = im_terminal(
        inst,
        eingabe=f"\n\n\n{SCHLUESSEL}\n",
        ATTRAPPE_SICHERUNG_NACH="2",
        ATTRAPPE_EINGERICHTET="True",
    )
    assert lauf.code == 0, lauf.fehler
    assert inst.env_werte()["FINANZMANAGER_EINMALCODE"][0] not in lauf.aus
    assert "Leg jetzt im Browser" not in lauf.aus
    assert "Der Haushalt ist eingerichtet, aber in ./sicherungen liegt noch keine" in lauf.aus
    assert "./sichern.sh" in lauf.aus
    assert wartezyklen(inst) == 2
    assert "Probe bestanden" in lauf.aus


def test_warten_bei_unklarem_haushalt_mit_zusatz(inst: Installation) -> None:
    lauf = im_terminal(
        inst,
        eingabe=f"\n\n\n{SCHLUESSEL}\n",
        ATTRAPPE_SICHERUNG_NACH="1",
        ATTRAPPE_EINGERICHTET="kaputt",
    )
    assert lauf.code == 0, lauf.fehler
    code = inst.env_werte()["FINANZMANAGER_EINMALCODE"][0]
    assert f"Einmalcode {code}" in lauf.aus
    assert "   Der Einmalcode gilt nur für die Ersteinrichtung.\n" in lauf.aus


def test_erneuter_aufruf_ohne_probe(inst: Installation) -> None:
    lege_sicherung_an(inst)
    lauf = im_terminal(inst, eingabe="\n\n\nn\n")
    assert lauf.code == 0, lauf.fehler
    assert f"Später mit: {PROBE}" in lauf.aus
    assert proben(inst) == []


@pytest.mark.parametrize(
    ("args", "terminal"), [(("--ohne-rueckfragen",), True), ((), False)], ids=["ohne", "pipe"]
)
def test_ohne_rueckfragen_oder_terminal_entfaellt_die_probe(
    inst: Installation, args: tuple[str, ...], terminal: bool
) -> None:
    if terminal:
        lauf = im_terminal(inst, *args, eingabe="", ATTRAPPE_SICHERUNG_NACH="1")
    else:
        env = {"PATH": str(inst.bin), "HOME": str(inst.home), "PROTOKOLL": str(inst.protokoll)}
        ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
            [str(inst.ordner / "installer" / "linux" / "install.sh"), *args],
            input="\n\n\n",
            capture_output=True,
            text=True,
            env=env,
            cwd=inst.home,
            check=False,
            timeout=30,
        )
        lauf = Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)
    assert lauf.code == 0, lauf.fehler
    assert "7. Wiederherstellungsprobe" in lauf.aus
    assert "Entfällt hier." in lauf.aus
    assert PROBE in lauf.aus
    assert proben(inst) == []
    assert wartezyklen(inst) == 0
