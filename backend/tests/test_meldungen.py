# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texte für Benutzer nennen keine internen Kürzel.

Vorgabe des Maintainers vom 14.12.2026: Meldungen der API und Texte der Oberfläche nennen
keine Kürzel des Fachkonzepts wie „P-22“, „E-46“ oder „Kap. 4.1“. In Docstrings,
Beschreibungen der OpenAPI und Kommentaren bleiben sie, dort helfen sie beim Lesen des Codes.

Geprüft werden im Backend alle Zeichenketten außer Docstrings (auch denen von Attributen) und
``description=``; in der Oberfläche alle Dateien außer Tests und erzeugten Dateien, ohne
Kommentare. Die Prüffunktionen werden zuerst an Beispielen getestet.
"""

import ast
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
APP = BACKEND / "app"
OBERFLAECHE = BACKEND.parent / "frontend" / "src"
ERZEUGT = frozenset({"schema.d.ts"})

KUERZEL = re.compile(r"\b[PET]-\d{2}\b|\bKap\.\s*\d|\bKapitel\s+\d")
# Zeilen- und Blockkommentare in TypeScript; Zeichenketten mit „//“ (etwa URLs) bleiben stehen,
# weil vor dem Kommentar ein Leerzeichen oder der Zeilenanfang stehen muss.
KOMMENTAR = re.compile(r"/\*.*?\*/|(?:^|(?<=\s))//[^\n]*", re.DOTALL)


def python_fundstellen(quelltext: str) -> list[int]:
    """Zeilen mit Zeichenketten, die ein internes Kürzel nennen; ohne Docstrings."""
    baum = ast.parse(quelltext)
    ausgenommen: set[int] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Expr) and isinstance(knoten.value, ast.Constant):
            ausgenommen.add(id(knoten.value))
        if isinstance(knoten, ast.keyword) and knoten.arg == "description":
            ausgenommen.update(id(k) for k in ast.walk(knoten.value))
    return sorted(
        knoten.lineno
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.Constant)
        and isinstance(knoten.value, str)
        and id(knoten) not in ausgenommen
        and KUERZEL.search(knoten.value)
    )


def oberflaechen_fundstellen(quelltext: str) -> list[int]:
    """Zeilen außerhalb von Kommentaren, die ein internes Kürzel nennen."""
    ohne = KOMMENTAR.sub(lambda m: "\n" * m.group().count("\n"), quelltext)
    return [nr for nr, zeile in enumerate(ohne.splitlines(), start=1) if KUERZEL.search(zeile)]


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ('msg = "Geht nicht (E-46)."\n', [1]),
        ('X = {"a": "Offener Prüfpunkt P-22"}\n', [1]),
        ('raise F(f"Siehe Kap. 4.1: {x}")\n', [1]),
        ('"""Modul (E-46)."""\n', []),
        ('X = 1\n"""Attribut (P-22)."""\n', []),
        ('def f() -> None:\n    """Funktion (Kap. 11.1)."""\n', []),
        ('x = Field(description="Stufe (E-54).")\n', []),
        ('msg = "Ohne Kürzel."\n', []),
        ('msg = "PE-123 und SEPA-2024"\n', []),
    ],
)
def test_python_pruefung(quelltext: str, erwartet: list[int]) -> None:
    assert python_fundstellen(quelltext) == erwartet


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ("<p>Siehe P-21.</p>\n", [1]),
        ('const T = "Geht nicht (E-46).";\n', [1]),
        ("// Kommentar (E-46)\nconst a = 1;\n", []),
        ("/* Block\n (P-22) */\nconst a = 1; // auch E-53\n", []),
        ('const u = "https://example.org/a"; // E-1\nconst b = "E-52";\n', [2]),
        ("const a = 1;\n", []),
    ],
)
def test_oberflaechen_pruefung(quelltext: str, erwartet: list[int]) -> None:
    assert oberflaechen_fundstellen(quelltext) == erwartet


def test_meldungen_der_api_ohne_kuerzel() -> None:
    funde = {
        str(datei.relative_to(BACKEND)): zeilen
        for datei in sorted(APP.rglob("*.py"))
        if (zeilen := python_fundstellen(datei.read_text(encoding="utf-8")))
    }
    assert funde == {}, f"Interne Kürzel in Texten für Benutzer: {funde}"


def test_texte_der_oberflaeche_ohne_kuerzel() -> None:
    dateien = [
        datei
        for muster in ("*.ts", "*.tsx")
        for datei in sorted(OBERFLAECHE.rglob(muster))
        if datei.name not in ERZEUGT and ".test." not in datei.name
    ]
    assert dateien, "Keine Dateien der Oberfläche gefunden"
    funde = {
        str(datei.relative_to(OBERFLAECHE)): zeilen
        for datei in dateien
        if (zeilen := oberflaechen_fundstellen(datei.read_text(encoding="utf-8")))
    }
    assert funde == {}, f"Interne Kürzel in Texten der Oberfläche: {funde}"
