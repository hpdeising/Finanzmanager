# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kein Installer wählt eine Betriebsart (Fachkonzept 11.2, E-53).

Die Einrichtung legt den Haushalt mit Betriebsart ``einzel`` an; die Betriebsart wählt der
Verwalter in der Oberfläche, wenn er die zweite Person einlädt. Installer, Update und die
Skripte im Ordner der Installation kennen sie deshalb nicht. Dass die Einrichtung selbst keine
Betriebsart annimmt, prüft ``tests/api/test_api.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
BETRIEBSART = re.compile(r"betriebsart|haushalt_gemeinsam|haushalt_getrennt", re.IGNORECASE)


def skripte() -> list[Path]:
    """Installer und Update aller Systeme samt den Skripten im Ordner der Installation."""
    gefunden = [p for p in (REPO / "installer").rglob("*") if p.is_file()]
    for muster in ("*.sh", "*.ps1"):
        gefunden.extend(REPO.glob(muster))
    return sorted(gefunden)


def nennt_betriebsart(text: str) -> list[int]:
    """Zeilen, die eine Betriebsart nennen."""
    return [nr for nr, zeile in enumerate(text.splitlines(), start=1) if BETRIEBSART.search(zeile)]


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("echo 'Schritt 4: Erreichbarkeit festlegen'", []),
        ("echo 'Betriebsart wählen'", [1]),
        ("x\n--betriebsart haushalt_getrennt", [2]),
        ("$Betriebsart = 'haushalt_gemeinsam'", [1]),
    ],
)
def test_pruefung_erkennt_betriebsart(text: str, erwartet: list[int]) -> None:
    assert nennt_betriebsart(text) == erwartet


def test_skripte_werden_geprueft() -> None:
    namen = {p.relative_to(REPO).as_posix() for p in skripte()}
    for erwartet in (
        "installer/linux/install.sh",
        "installer/linux/update.sh",
        "installer/macos/install.sh",
        "installer/macos/update.sh",
        "installer/windows/install.ps1",
        "installer/windows/update.ps1",
        "installer/gemeinsam/installieren.sh",
        "installer/gemeinsam/aktualisieren.sh",
        "ausprobieren.sh",
        "ausprobieren.ps1",
        "uebernehmen.sh",
        "uebernehmen.ps1",
    ):
        assert erwartet in namen


def test_kein_installer_waehlt_eine_betriebsart() -> None:
    funde = {
        p.relative_to(REPO).as_posix(): zeilen
        for p in skripte()
        if (zeilen := nennt_betriebsart(p.read_text(encoding="utf-8")))
    }
    assert funde == {}
