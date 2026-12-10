# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``ausprobieren.sh`` und ``sichern.sh`` (README „Ausprobieren“, Fachkonzept 11.1).

Markierung des Sicherungsziels: ``ausprobieren.sh`` legt sie an, wenn es das Ziel anlegt oder
vorfindet; ``sichern.sh`` sichert nur in ein Ziel mit Markierung und legt weder Ziel noch
Markierung an. ``ausprobieren.sh`` baut aus dem Quellcode und bricht deshalb ab, wenn Images
einer veröffentlichten Fassung eingetragen sind. Docker ist eine Attrappe, die ihre Aufrufe
protokolliert. Die PowerShell-Fassungen prüft die CI im Testbetrieb.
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
WERKZEUGE = ("cat", "chmod", "dirname", "mkdir", "od", "sed", "tail", "tr")
MARKIERUNG = "finanzmanager-sicherungsziel.txt"
BILD = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + "a" * 64
OHNE_MARKIERUNG = "Ziel nicht eingehängt oder falsch gewählt"

DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
"""


@dataclass
class Ordner:
    pfad: Path
    bin: Path
    protokoll: Path

    def aufrufe(self) -> list[str]:
        if not self.protokoll.exists():
            return []
        return self.protokoll.read_text(encoding="utf-8").splitlines()


@dataclass
class Lauf:
    code: int
    aus: str
    fehler: str


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def ordner(tmp_path: Path) -> Ordner:
    pfad = tmp_path / "finanzmanager"
    pfad.mkdir()
    for skript in ("ausprobieren.sh", "sichern.sh"):
        shutil.copy2(REPO / skript, pfad / skript)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    _ausfuehrbar(bin_ / "docker", DOCKER)
    return Ordner(pfad=pfad, bin=bin_, protokoll=tmp_path / "protokoll")


def starte(ordner: Ordner, skript: str, **umgebung: str) -> Lauf:
    env = {"PATH": str(ordner.bin), "PROTOKOLL": str(ordner.protokoll)}
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(ordner.pfad / skript)],
        capture_output=True,
        text=True,
        env=env,
        cwd=ordner.pfad.parent,
        check=False,
        timeout=30,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


# --- ausprobieren.sh ---------------------------------------------------------------------------


def test_ausprobieren_legt_ziel_und_markierung_an(ordner: Ordner) -> None:
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    ziel = ordner.pfad / "sicherungen"
    assert stat.S_IMODE(ziel.stat().st_mode) == 0o700
    assert [p.name for p in ziel.iterdir()] == [MARKIERUNG]
    markierung = (ziel / MARKIERUNG).read_text(encoding="utf-8")
    assert "Ziel der Sicherungen des Finanzmanagers" in markierung
    assert str(ordner.pfad) not in markierung
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


def test_ausprobieren_markiert_ein_vorhandenes_ziel(ordner: Ordner, tmp_path: Path) -> None:
    """Bestehender Testbetrieb: Der nächste Start legt die Markierung an."""
    ziel = tmp_path / "platte"
    ziel.mkdir()
    (ziel / "finanzmanager-20261208T033000Z.sicherung").write_bytes(b"alt")
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel))
    assert lauf.code == 0, lauf.fehler
    assert (ziel / MARKIERUNG).is_file()
    assert (ziel / "finanzmanager-20261208T033000Z.sicherung").read_bytes() == b"alt"


def test_ausprobieren_laesst_eine_vorhandene_markierung(ordner: Ordner, tmp_path: Path) -> None:
    ziel = tmp_path / "platte"
    ziel.mkdir()
    (ziel / MARKIERUNG).write_text("eigener Hinweis\n", encoding="utf-8")
    assert starte(ordner, "ausprobieren.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel)).code == 0
    assert (ziel / MARKIERUNG).read_text(encoding="utf-8") == "eigener Hinweis\n"


@pytest.mark.parametrize("variable", ["FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD"])
def test_ausprobieren_mit_image_in_der_umgebung_bricht_ab(ordner: Ordner, variable: str) -> None:
    lauf = starte(ordner, "ausprobieren.sh", **{variable: BILD})
    assert lauf.code == 1
    assert variable in lauf.fehler
    assert "install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    # Abbruch, bevor etwas angelegt ist.
    assert not (ordner.pfad / ".env").exists()
    assert not (ordner.pfad / "sicherungen").exists()


@pytest.mark.parametrize("variable", ["FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD"])
def test_ausprobieren_mit_image_in_der_env_bricht_ab(ordner: Ordner, variable: str) -> None:
    env = f"FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n{variable}={BILD}\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 1
    assert variable in lauf.fehler
    assert "installer/linux/install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    assert (ordner.pfad / ".env").read_text(encoding="utf-8") == env
    assert not (ordner.pfad / "sicherungen").exists()


def test_ausprobieren_mit_geleerten_image_variablen(ordner: Ordner) -> None:
    """install.sh --aus-quellcode leert die Variablen; dann baut auch ausprobieren.sh."""
    (ordner.pfad / ".env").write_text(
        "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
        f"FINANZMANAGER_BACKEND_BILD={BILD}\n"
        "FINANZMANAGER_BACKEND_BILD=\n"
        "FINANZMANAGER_FRONTEND_BILD=\n",
        encoding="utf-8",
    )
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_BACKEND_BILD="")
    assert lauf.code == 0, lauf.fehler
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


def test_ausprobieren_im_heimnetz_betrieb_bricht_ab(ordner: Ordner) -> None:
    """Der Testbetrieb läuft nur an 127.0.0.1; den Heimnetz-Betrieb führt install.sh (E-49)."""
    env = "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\nCOMPOSE_PROFILES=heimnetz\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 1
    assert "COMPOSE_PROFILES=heimnetz" in lauf.fehler
    assert "installer/linux/install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    assert (ordner.pfad / ".env").read_text(encoding="utf-8") == env


def test_ausprobieren_mit_heimnetz_in_der_umgebung_bricht_ab(ordner: Ordner) -> None:
    lauf = starte(ordner, "ausprobieren.sh", COMPOSE_PROFILES="andere,heimnetz")
    assert lauf.code == 1
    assert "COMPOSE_PROFILES=heimnetz" in lauf.fehler
    assert ordner.aufrufe() == []
    assert not (ordner.pfad / ".env").exists()


def test_ausprobieren_mit_geleertem_profil(ordner: Ordner) -> None:
    """Zurück auf Betriebsart 1 leert install.sh das Profil; dann läuft der Testbetrieb."""
    (ordner.pfad / ".env").write_text(
        "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\nCOMPOSE_PROFILES=heimnetz\nCOMPOSE_PROFILES=\n",
        encoding="utf-8",
    )
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


# --- sichern.sh --------------------------------------------------------------------------------


def test_sichern_ohne_markierung(ordner: Ordner) -> None:
    (ordner.pfad / "sicherungen").mkdir()
    lauf = starte(ordner, "sichern.sh")
    assert lauf.code == 1
    assert OHNE_MARKIERUNG in lauf.fehler
    assert MARKIERUNG in lauf.fehler
    assert ordner.aufrufe() == []
    assert list((ordner.pfad / "sicherungen").iterdir()) == []


def test_sichern_ohne_ziel_legt_es_nicht_an(ordner: Ordner, tmp_path: Path) -> None:
    ziel = tmp_path / "platte" / "sicherungen"
    lauf = starte(ordner, "sichern.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel))
    assert lauf.code == 1
    assert OHNE_MARKIERUNG in lauf.fehler
    assert str(ziel) in lauf.fehler
    assert ordner.aufrufe() == []
    assert not ziel.exists()


def test_sichern_mit_markierung(ordner: Ordner) -> None:
    ziel = ordner.pfad / "sicherungen"
    ziel.mkdir()
    (ziel / MARKIERUNG).write_text("", encoding="utf-8")
    lauf = starte(ordner, "sichern.sh")
    assert lauf.code == 0, lauf.fehler
    assert ordner.aufrufe() == [
        "docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern"
    ]
