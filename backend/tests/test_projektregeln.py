# SPDX-License-Identifier: AGPL-3.0-or-later
"""Maschinelle Prüfung von Regeln aus CLAUDE.md.

Die Prüffunktionen werden zuerst an Beispielen getestet. Ohne diese Selbsttests
könnte eine defekte Prüfung unbemerkt immer grün melden.
"""

import ast
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
APP = BACKEND / "app"
TESTS = BACKEND / "tests"
MIGRATIONS = BACKEND / "migrations"
KERN_GELD = APP / "kern" / "geld"
RECHENWERK = APP / "rechenwerk"
# Was das Rechenwerk aus dem Kern nutzen darf (CLAUDE.md, Modulgrenzen; E-70).
KERN_FUER_RECHENWERK = ("app.kern.geld", "app.kern.stammdaten", "app.kern.zeit")
# Weitere Quelldateien, die keine Python-Dateien sind; die Vorlage vererbt ihre Kopfzeile
# an jede neue Migration.
WEITERE_QUELLDATEIEN = (BACKEND / "alembic.ini", MIGRATIONS / "script.py.mako")
FRONTEND = BACKEND.parent / "frontend"
# Kopfzeile je Dateiart der Oberfläche; erzeugte Dateien (schema.d.ts) sind ausgenommen.
FRONTEND_KOPFZEILEN = {
    ".ts": "// SPDX-License-Identifier: AGPL-3.0-or-later",
    ".tsx": "// SPDX-License-Identifier: AGPL-3.0-or-later",
    ".mjs": "// SPDX-License-Identifier: AGPL-3.0-or-later",
    ".css": "/* SPDX-License-Identifier: AGPL-3.0-or-later */",
    ".html": "<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->",
}
FRONTEND_ERZEUGT = frozenset({"schema.d.ts", "drittanbieter.json"})

SPDX_KOPFZEILE = "# SPDX-License-Identifier: AGPL-3.0-or-later"
VERBOTENE_PYTEST_AUFRUFE = frozenset({"skip", "skipif", "xfail", "importorskip"})
# Spaltentypen von SQLAlchemy, die Python-floats liefern.
FLOAT_TYPEN = frozenset({"Float", "FLOAT", "Double", "DOUBLE", "DOUBLE_PRECISION", "REAL"})


def python_dateien(wurzel: Path) -> list[Path]:
    """Alle Python-Dateien unterhalb von ``wurzel``, sortiert."""
    return sorted(wurzel.rglob("*.py"))


def float_fundstellen(quelltext: str) -> list[int]:
    """Zeilen mit Fließkomma-Literalen, dem Namen ``float`` oder Fließkomma-Spaltentypen.

    CLAUDE.md: Beträge ausschließlich als ``decimal.Decimal``; ``float`` ist in
    ``backend/app/`` verboten. Erfasst werden auch SQLAlchemy-Typen wie ``Float`` oder
    ``REAL`` und ``asdecimal=False``, weil sie Python-floats liefern.
    """
    return sorted(
        knoten.lineno
        for knoten in ast.walk(ast.parse(quelltext))
        if (isinstance(knoten, ast.Constant) and isinstance(knoten.value, float))
        or (isinstance(knoten, ast.Name) and knoten.id in FLOAT_TYPEN | {"float"})
        or (isinstance(knoten, ast.Attribute) and knoten.attr in FLOAT_TYPEN)
        or (
            isinstance(knoten, ast.keyword)
            and knoten.arg == "asdecimal"
            and isinstance(knoten.value, ast.Constant)
            and knoten.value.value is False
        )
    )


def quantize_fundstellen(quelltext: str) -> list[int]:
    """Zeilen mit Aufrufen von ``quantize``.

    CLAUDE.md: Gerundet wird nur über die zentrale Funktion in ``kern/geld``.
    """
    return sorted(
        knoten.lineno
        for knoten in ast.walk(ast.parse(quelltext))
        if isinstance(knoten, ast.Attribute) and knoten.attr == "quantize"
    )


def skip_xfail_fundstellen(quelltext: str) -> list[int]:
    """Zeilen, die Tests überspringen oder als ``xfail`` markieren.

    Erfasst ``pytest.skip``, ``pytest.mark.skipif``, ``pytest.xfail`` und
    ``pytest.importorskip``. CLAUDE.md: Tests nicht überspringen, nicht als
    ``xfail`` markieren.
    """
    zeilen: list[int] = []
    for knoten in ast.walk(ast.parse(quelltext)):
        if not isinstance(knoten, ast.Attribute) or knoten.attr not in VERBOTENE_PYTEST_AUFRUFE:
            continue
        basis = knoten.value
        if isinstance(basis, ast.Attribute) and basis.attr == "mark":
            basis = basis.value
        if isinstance(basis, ast.Name) and basis.id == "pytest":
            zeilen.append(knoten.lineno)
    return sorted(zeilen)


def kern_importe(quelltext: str) -> list[str]:
    """Namen aller importierten Module des Kerns, auch über ``from app.kern import …``."""
    namen: list[str] = []
    for knoten in ast.walk(ast.parse(quelltext)):
        if isinstance(knoten, ast.Import):
            namen += [name.name for name in knoten.names]
        elif isinstance(knoten, ast.ImportFrom) and knoten.module is not None:
            if knoten.module in {"app", "app.kern"}:
                namen += [f"{knoten.module}.{name.name}" for name in knoten.names]
            else:
                namen.append(knoten.module)
    return sorted(name for name in namen if name == "app.kern" or name.startswith("app.kern."))


def hat_spdx_kopfzeile(quelltext: str) -> bool:
    """Ob die erste Zeile die SPDX-Kopfzeile der Projektlizenz ist."""
    return quelltext.splitlines()[:1] == [SPDX_KOPFZEILE]


def lies(datei: Path) -> str:
    return datei.read_text(encoding="utf-8")


def relativ(datei: Path) -> str:
    return datei.relative_to(BACKEND).as_posix()


# --- Selbsttests der Prüffunktionen --------------------------------------------


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ("betrag = 1.5\n", [1]),
        ("x = 1\ny = float(x)\n", [2]),
        ("def f(a: float) -> None: ...\n", [1]),
        ("from sqlalchemy import Float\nx = Float()\n", [2]),
        ("import sqlalchemy as sa\nx = sa.Double()\n", [2]),
        ("from sqlalchemy.dialects import postgresql\nx = postgresql.REAL()\n", [2]),
        ("x = DOUBLE_PRECISION\n", [1]),
        ("x = Numeric(19, 4, asdecimal=False)\n", [1]),
        ("x = Numeric(19, 4, asdecimal=True)\n", []),
        ("from decimal import Decimal\nbetrag = Decimal('1.5')\n", []),
        ("anzahl = 3\n", []),
    ],
)
def test_float_pruefung_erkennt_fliesskomma(quelltext: str, erwartet: list[int]) -> None:
    assert float_fundstellen(quelltext) == erwartet


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ("x = betrag.quantize(cent)\n", [1]),
        ("x = runde(betrag)\n", []),
    ],
)
def test_quantize_pruefung(quelltext: str, erwartet: list[int]) -> None:
    assert quantize_fundstellen(quelltext) == erwartet


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ("import pytest\n@pytest.mark.skip\ndef test_a() -> None: ...\n", [2]),
        ("import pytest\n@pytest.mark.xfail\ndef test_a() -> None: ...\n", [2]),
        ("import pytest\npytest.skip('grund')\n", [2]),
        ("import pytest\npytest.importorskip('modul')\n", [2]),
        (
            "import pytest\n@pytest.mark.parametrize('a', [1])\ndef test_a(a: int) -> None: ...\n",
            [],
        ),
    ],
)
def test_skip_xfail_pruefung(quelltext: str, erwartet: list[int]) -> None:
    assert skip_xfail_fundstellen(quelltext) == erwartet


@pytest.mark.parametrize(
    ("quelltext", "erwartet"),
    [
        ("from app.kern.geld import teile\n", ["app.kern.geld"]),
        ("from app.kern import db\n", ["app.kern.db"]),
        ("from app import kern\n", ["app.kern"]),
        ("import app.kern.web\n", ["app.kern.web"]),
        ("from datetime import date\n", []),
    ],
)
def test_kern_importe(quelltext: str, erwartet: list[str]) -> None:
    assert kern_importe(quelltext) == erwartet


def test_spdx_pruefung() -> None:
    assert hat_spdx_kopfzeile(f"{SPDX_KOPFZEILE}\n'''Doc.'''\n")
    assert not hat_spdx_kopfzeile("'''Doc.'''\n")
    assert not hat_spdx_kopfzeile("")


# --- Prüfung des Repositorys --------------------------------------------------


def test_kein_float_in_app() -> None:
    funde = {
        relativ(datei): zeilen
        for datei in python_dateien(APP) + python_dateien(MIGRATIONS)
        if (zeilen := float_fundstellen(lies(datei)))
    }
    assert funde == {}, f"float in backend/app/ ist verboten (CLAUDE.md, Geld): {funde}"


def test_quantize_nur_in_kern_geld() -> None:
    funde = {
        relativ(datei): zeilen
        for datei in python_dateien(APP) + python_dateien(MIGRATIONS)
        if not datei.is_relative_to(KERN_GELD) and (zeilen := quantize_fundstellen(lies(datei)))
    }
    assert funde == {}, f"Rundung nur über kern/geld (CLAUDE.md, Geld): {funde}"


def test_rechenwerk_nutzt_aus_dem_kern_nur_reine_rechnung() -> None:
    """Ergänzt den Vertrag „Rechenwerk ist reine Rechnung“ des import-linters (E-70)."""
    dateien = python_dateien(RECHENWERK)
    assert dateien, "backend/app/rechenwerk/ enthält keine Python-Dateien"
    funde = {
        relativ(datei): fremd
        for datei in dateien
        if (
            fremd := [
                name
                for name in kern_importe(lies(datei))
                if not any(name == e or name.startswith(f"{e}.") for e in KERN_FUER_RECHENWERK)
            ]
        )
    }
    assert funde == {}, f"Das Rechenwerk nutzt aus dem Kern zu viel (CLAUDE.md): {funde}"


def test_keine_uebersprungenen_tests() -> None:
    funde = {
        relativ(datei): zeilen
        for datei in python_dateien(TESTS)
        if (zeilen := skip_xfail_fundstellen(lies(datei)))
    }
    assert funde == {}, f"Tests nicht überspringen oder als xfail markieren (CLAUDE.md): {funde}"


def test_spdx_kopfzeile_in_allen_python_dateien() -> None:
    ohne = [
        relativ(datei)
        for datei in python_dateien(APP) + python_dateien(TESTS) + python_dateien(MIGRATIONS)
        if not hat_spdx_kopfzeile(lies(datei))
    ]
    assert ohne == [], f"Erste Zeile muss '{SPDX_KOPFZEILE}' sein: {ohne}"


def test_spdx_kopfzeile_in_weiteren_quelldateien() -> None:
    ohne = [relativ(datei) for datei in WEITERE_QUELLDATEIEN if not hat_spdx_kopfzeile(lies(datei))]
    assert ohne == [], f"Erste Zeile muss '{SPDX_KOPFZEILE}' sein: {ohne}"


def test_migrationen_werden_geprueft() -> None:
    """Sonst liefen die Prüfungen oben über migrations/ ins Leere."""
    assert python_dateien(MIGRATIONS), "backend/migrations/ enthält keine Python-Dateien"


def frontend_quelldateien() -> list[Path]:
    """Quelldateien der Oberfläche ohne Abhängigkeiten, Build und erzeugte Typen."""
    dateien = [FRONTEND / "index.html", FRONTEND / "vite.config.ts"]
    dateien += [
        datei
        for ordner in ("src", "scripts")
        for datei in sorted((FRONTEND / ordner).rglob("*"))
        if datei.suffix in FRONTEND_KOPFZEILEN and datei.name not in FRONTEND_ERZEUGT
    ]
    return dateien


def test_spdx_kopfzeile_in_der_oberflaeche() -> None:
    dateien = frontend_quelldateien()
    assert len(dateien) > 2, "frontend/src enthält keine Quelldateien"
    ohne = [
        str(datei.relative_to(FRONTEND))
        for datei in dateien
        if lies(datei).splitlines()[:1] != [FRONTEND_KOPFZEILEN[datei.suffix]]
    ]
    assert ohne == [], f"Erste Zeile muss die SPDX-Kopfzeile sein: {ohne}"


def powershell_dateien() -> list[Path]:
    """PowerShell-Skripte und -Einstellungen des Projekts, ohne Abhängigkeiten."""
    wurzel = BACKEND.parent
    return sorted(
        datei
        for muster in ("*.ps1", "*.psd1")
        for datei in wurzel.rglob(muster)
        if not {"node_modules", ".venv", ".git"} & set(datei.relative_to(wurzel).parts)
    )


def test_powershell_dateien_werden_geprueft() -> None:
    """Sonst liefe die Prüfung unten ins Leere."""
    namen = {datei.name for datei in powershell_dateien()}
    assert {
        "install.ps1",
        "update.ps1",
        "sichern.ps1",
        "uebernehmen.ps1",
        "gemeinsam.Tests.ps1",
    } <= namen


def test_powershell_dateien_mit_kopfzeile_und_nur_ascii() -> None:
    """Windows PowerShell 5.1 liest ein Skript ohne BOM in der Codepage des Systems.

    Umlaute würden dort zu falschen Zeichen, in Meldungen wie in Zeichenketten, die das Skript
    vergleicht. Die Skripte schreiben deshalb ae, oe, ue und ss.
    """
    wurzel = BACKEND.parent
    dateien = {datei.relative_to(wurzel).as_posix(): lies(datei) for datei in powershell_dateien()}
    ohne_kopf = [name for name, text in dateien.items() if not hat_spdx_kopfzeile(text)]
    nicht_ascii = [name for name, text in dateien.items() if not text.isascii()]
    assert ohne_kopf == [], f"Erste Zeile muss '{SPDX_KOPFZEILE}' sein: {ohne_kopf}"
    assert nicht_ascii == [], f"Nur ASCII in PowerShell-Dateien: {nicht_ascii}"
