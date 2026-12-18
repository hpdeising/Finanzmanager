# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``uebernehmen.sh`` (Fachkonzept Kap. 8, 11.2).

Das Skript reicht das Übernahmepaket schreibgeschützt in den Dienst ``werkzeug`` und ruft dort
``python -m app.kern.uebernahme`` auf; ohne ``--echt`` ist es ein Probelauf. Den Exit-Code des
Dienstes gibt es weiter. Docker ist eine Attrappe, die ihre Aufrufe protokolliert und mit
``ATTRAPPE_CODE`` endet. Den Befehl im Dienst prüft ``tests/kern/uebernahme``, die
PowerShell-Fassung PSScriptAnalyzer in der CI und der Testbetrieb mit dem echten Dienst.
"""

from __future__ import annotations

import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = ("basename", "dirname")
DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
exit "${ATTRAPPE_CODE:-0}"
"""
AUFRUF = "Aufruf: ./uebernehmen.sh [--echt] uebernahme.zip"


@dataclass
class Ordner:
    pfad: Path
    bin: Path
    protokoll: Path
    paket: Path

    def aufrufe(self) -> list[str]:
        if not self.protokoll.exists():
            return []
        return self.protokoll.read_text(encoding="utf-8").splitlines()


@dataclass
class Lauf:
    code: int
    aus: str
    fehler: str


@pytest.fixture
def ordner(tmp_path: Path) -> Ordner:
    pfad = tmp_path / "finanzmanager"
    pfad.mkdir()
    shutil.copy2(REPO / "uebernehmen.sh", pfad / "uebernehmen.sh")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    docker = bin_ / "docker"
    docker.write_text(DOCKER, encoding="utf-8")
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    pakete = tmp_path / "eingang"
    pakete.mkdir()
    paket = pakete / "altbestand.zip"
    paket.write_bytes(b"PK\x05\x06" + bytes(18))
    return Ordner(pfad=pfad, bin=bin_, protokoll=tmp_path / "protokoll", paket=paket)


def starte(ordner: Ordner, *argumente: str, cwd: Path | None = None, **umgebung: str) -> Lauf:
    env = {"PATH": str(ordner.bin), "PROTOKOLL": str(ordner.protokoll)}
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(ordner.pfad / "uebernehmen.sh"), *argumente],
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd or ordner.paket.parent.parent,
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=30,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


def _befehl(ordner: Ordner, *, echt: bool) -> str:
    verzeichnis = ordner.paket.parent.resolve()
    return (
        f"docker compose run --rm -T -v {verzeichnis}:/uebernahme:ro werkzeug python -m "
        f"app.kern.uebernahme {'--echt ' if echt else ''}/uebernahme/{ordner.paket.name}"
    )


def test_ohne_echt_ein_probelauf(ordner: Ordner) -> None:
    lauf = starte(ordner, "eingang/altbestand.zip")
    assert lauf.code == 0, lauf.fehler
    assert ordner.aufrufe() == [_befehl(ordner, echt=False)]


@pytest.mark.parametrize("reihenfolge", ["vorn", "hinten"])
def test_echt_wird_durchgereicht(ordner: Ordner, reihenfolge: str) -> None:
    argumente = ["--echt", "eingang/altbestand.zip"]
    if reihenfolge == "hinten":
        argumente.reverse()
    lauf = starte(ordner, *argumente)
    assert lauf.code == 0, lauf.fehler
    assert ordner.aufrufe() == [_befehl(ordner, echt=True)]


def test_pfad_wird_vor_dem_ordnerwechsel_aufgeloest(ordner: Ordner) -> None:
    """Relativ zum Aufrufer, nicht zum Ordner der Installation; eingehängt wird nur sein Ordner."""
    lauf = starte(ordner, "altbestand.zip", cwd=ordner.paket.parent)
    assert lauf.code == 0, lauf.fehler
    assert ordner.aufrufe() == [_befehl(ordner, echt=False)]


@pytest.mark.parametrize("code", ["1", "3"])
def test_exit_code_des_dienstes_kommt_durch(ordner: Ordner, code: str) -> None:
    lauf = starte(ordner, "eingang/altbestand.zip", ATTRAPPE_CODE=code)
    assert lauf.code == int(code)


def test_fehlendes_paket(ordner: Ordner) -> None:
    lauf = starte(ordner, "eingang/gibt-es-nicht.zip")
    assert lauf.code == 2
    assert "gibt es nicht" in lauf.fehler
    assert ordner.aufrufe() == []


@pytest.mark.parametrize(
    "argumente",
    [
        [],
        ["--echt"],
        ["--echt", "--echt", "eingang/altbestand.zip"],
        ["eingang/altbestand.zip", "eingang/altbestand.zip"],
        ["--probe", "eingang/altbestand.zip"],
    ],
    ids=["nichts", "nur-echt", "echt-doppelt", "zwei-pakete", "unbekannte-option"],
)
def test_falscher_aufruf(ordner: Ordner, argumente: list[str]) -> None:
    lauf = starte(ordner, *argumente)
    assert lauf.code == 2
    assert AUFRUF in lauf.fehler
    assert ordner.aufrufe() == []
