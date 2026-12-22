# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hochladen der Images im Workflow „Veröffentlichen“ (Fachkonzept Kap. 11.2).

Statisch: Der Schritt „Images ablegen“ lädt nur über ``.github/skripte/images-hochladen.sh``
hoch. Mit Attrappen für ``docker`` und ``sleep``: Erfolg beim ersten Versuch, Erfolg nach
Fehlern und Abbruch nach dem letzten. Hier wird nichts hochgeladen und nicht gewartet.
"""

from __future__ import annotations

import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github" / "workflows" / "veroeffentlichen.yml"
SKRIPT = REPO / ".github" / "skripte" / "images-hochladen.sh"
BACKEND = "ghcr.io/beispiel/finanzmanager-backend:v0.2.0rc1"
FRONTEND = "ghcr.io/beispiel/finanzmanager-frontend:v0.2.0rc1"
PAUSEN = ["sleep 15", "sleep 30", "sleep 60", "sleep 120"]

# Scheitert bei den Aufrufen, deren Nummern in ATTRAPPE_FEHLER stehen, wie ghcr.io am 22.12.2026.
DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
nummer="$(grep -c '^docker ' "$PROTOKOLL")"
case " ${ATTRAPPE_FEHLER:-} " in
    *" $nummer "*) echo "unknown blob" >&2; exit 1 ;;
esac
"""
SLEEP = """#!/bin/sh
echo "sleep $*" >> "$PROTOKOLL"
"""


@dataclass
class Lauf:
    code: int
    fehler: str
    aufrufe: list[str]


def _lade_hoch(tmp_path: Path, *images: str, scheitert: str = "") -> Lauf:
    """Skript mit Attrappen; ``scheitert`` nennt die Nummern der Aufrufe von ``docker``."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, inhalt in (("docker", DOCKER), ("sleep", SLEEP)):
        datei = bin_ / name
        datei.write_text(inhalt, encoding="utf-8")
        datei.chmod(datei.stat().st_mode | stat.S_IXUSR)
    protokoll = tmp_path / "protokoll"
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(SKRIPT), *images],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{bin_}:/usr/bin:/bin",
            "PROTOKOLL": str(protokoll),
            "ATTRAPPE_FEHLER": scheitert,
        },
        check=False,
        timeout=30,
    )
    aufrufe = protokoll.read_text(encoding="utf-8").splitlines() if protokoll.exists() else []
    return Lauf(code=ergebnis.returncode, fehler=ergebnis.stderr, aufrufe=aufrufe)


def test_workflow_laedt_nur_ueber_das_skript_hoch() -> None:
    """Kein ``docker push`` am Skript vorbei; danach folgt erst der Digest."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "docker push" not in text
    workflow = cast(dict[Any, Any], yaml.safe_load(text))
    schritte = cast(list[dict[str, Any]], workflow["jobs"]["veroeffentlichen"]["steps"])
    ablegen = next(schritt for schritt in schritte if schritt["name"] == "Images ablegen")
    assert "continue-on-error" not in ablegen
    zeilen = cast(str, ablegen["run"]).splitlines()
    aufruf = zeilen.index('.github/skripte/images-hochladen.sh "$BACKEND:$TAG" "$FRONTEND:$TAG"')
    assert "docker login" in zeilen[aufruf - 1]
    assert "docker inspect" in zeilen[aufruf + 1]


def test_erfolg_beim_ersten_versuch(tmp_path: Path) -> None:
    lauf = _lade_hoch(tmp_path, BACKEND, FRONTEND)
    assert lauf.code == 0, lauf.fehler
    assert lauf.aufrufe == [f"docker push {BACKEND}", f"docker push {FRONTEND}"]
    assert lauf.fehler == ""


def test_erfolg_nach_fehlern(tmp_path: Path) -> None:
    """Dasselbe Image noch einmal, mit wachsender Pause; nichts wird neu gebaut."""
    lauf = _lade_hoch(tmp_path, BACKEND, FRONTEND, scheitert="1 2 4")
    assert lauf.code == 0, lauf.fehler
    assert lauf.aufrufe == [
        f"docker push {BACKEND}",
        "sleep 15",
        f"docker push {BACKEND}",
        "sleep 30",
        f"docker push {BACKEND}",
        # Das zweite Image zählt wieder ab eins.
        f"docker push {FRONTEND}",
        "sleep 15",
        f"docker push {FRONTEND}",
    ]
    assert f"Versuch 1 von 5 gescheitert (Code 1): {BACKEND}" in lauf.fehler
    assert f"Versuch 2 von 5 gescheitert (Code 1): {BACKEND}" in lauf.fehler
    assert f"Versuch 1 von 5 gescheitert (Code 1): {FRONTEND}" in lauf.fehler
    assert "Versuch 3 von 5" not in lauf.fehler
    assert "unknown blob" in lauf.fehler


def test_erfolg_beim_letzten_versuch(tmp_path: Path) -> None:
    lauf = _lade_hoch(tmp_path, BACKEND, scheitert="1 2 3 4")
    assert lauf.code == 0, lauf.fehler
    assert lauf.aufrufe.count(f"docker push {BACKEND}") == 5
    assert [aufruf for aufruf in lauf.aufrufe if aufruf.startswith("sleep")] == PAUSEN


def test_abbruch_nach_dem_letzten_versuch(tmp_path: Path) -> None:
    """Fünf Versuche, keine Pause danach, und das zweite Image kommt nicht mehr an die Reihe."""
    lauf = _lade_hoch(tmp_path, BACKEND, FRONTEND, scheitert="1 2 3 4 5")
    assert lauf.code == 1
    assert lauf.aufrufe[-1] == f"docker push {BACKEND}"
    assert lauf.aufrufe.count(f"docker push {BACKEND}") == 5
    assert [aufruf for aufruf in lauf.aufrufe if aufruf.startswith("sleep")] == PAUSEN
    assert f"docker push {FRONTEND}" not in lauf.aufrufe
    for nummer in range(1, 6):
        assert f"Versuch {nummer} von 5 gescheitert (Code 1): {BACKEND}" in lauf.fehler
    assert f"Nach 5 Versuchen nicht hochgeladen: {BACKEND}" in lauf.fehler


@pytest.mark.parametrize("images", [(), ("",)])
def test_ohne_image(tmp_path: Path, images: tuple[str, ...]) -> None:
    """Ohne Image bricht das Skript ab, statt still nichts hochzuladen."""
    lauf = _lade_hoch(tmp_path, *images)
    assert lauf.code == 1
    assert "Kein Image angegeben." in lauf.fehler
    assert lauf.aufrufe == []
