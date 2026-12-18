# SPDX-License-Identifier: AGPL-3.0-or-later
"""Angaben eines Liquiditätsstands und Regeln des Moduls (Fachkonzept Kap. 1.2, 4.5; E-61).

Das Modul rechnet nichts; geprüft wird nur, was der Nutzer angibt. Alle Werte sind erfunden.
"""

import ast
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import inspect

from app.kern.dashboard import REGISTER as WIDGETS
from app.kern.db import BetragTyp
from app.kern.module import lade_module
from app.kern.texte import REGISTER as TEXTE
from app.module.liquiditaet import NOTIZ_LAENGE, EingabeUngueltigError, Standangaben
from app.module.liquiditaet import api as liquiditaet_api
from app.module.liquiditaet.db import Liquiditaetsstand
from tests.test_projektregeln import APP, float_fundstellen, python_dateien

MODUL = APP / "module" / "liquiditaet"
TAG = date(2026, 11, 30)


def test_nur_notiz_genuegt() -> None:
    angaben = Standangaben(stichtag=TAG, notiz="nur eine Notiz")
    assert angaben.notiz == "nur eine Notiz"


@pytest.mark.parametrize(
    "werte",
    [
        {"pfaendbares_einkommen": Decimal(0)},
        {"einmalsumme": Decimal("0.0001")},
        {"quote_insolvenzplan": Decimal(0)},
        {"quote_insolvenzplan": Decimal(100)},
        {"quote_insolvenzplan": Decimal("99.9999")},
        {"pfaendbares_einkommen": Decimal("999999999999999.9999")},
    ],
)
def test_grenzen_sind_zulaessig(werte: dict[str, Decimal]) -> None:
    Standangaben(stichtag=TAG, **werte)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("werte", "meldung"),
    [
        ({}, "mindestens"),
        ({"notiz": " \n\t "}, "mindestens"),
        ({"pfaendbares_einkommen": Decimal("-0.01")}, "nicht negativ"),
        ({"einmalsumme": Decimal(-1)}, "nicht negativ"),
        ({"einmalsumme": Decimal("1.00001")}, "vier Nachkommastellen"),
        ({"einmalsumme": Decimal("1000000000000000")}, "zu groß"),
        ({"quote_insolvenzplan": Decimal("-0.0001")}, "0 und 100"),
        ({"quote_insolvenzplan": Decimal("100.0001")}, "0 und 100"),
        ({"quote_insolvenzplan": Decimal("12.34567")}, "vier Nachkommastellen"),
        ({"notiz": "x" * (NOTIZ_LAENGE + 1)}, "20.000"),
    ],
)
def test_ungueltige_angaben(werte: dict[str, object], meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=meldung) as fehler:
        Standangaben(stichtag=TAG, **werte)  # pyright: ignore[reportArgumentType]
    assert "xxxxx" not in str(fehler.value)


def test_notiz_nur_aus_leerraum_ist_keine() -> None:
    assert Standangaben(stichtag=TAG, einmalsumme=Decimal(1), notiz="  ").notiz is None


def test_notiz_bleibt_wie_eingegeben() -> None:
    assert Standangaben(stichtag=TAG, notiz=" Rand \n").notiz == " Rand \n"


def test_betraege_sind_decimal_in_numeric_19_4() -> None:
    """Beträge und Quote als ``Decimal`` in ``NUMERIC(19,4)``, die nie still rundet."""
    spalten = inspect(Liquiditaetsstand).columns
    for name in ("pfaendbares_einkommen", "einmalsumme", "quote_insolvenzplan"):
        assert isinstance(spalten[name].type, BetragTyp), name


def test_kein_float_im_modul() -> None:
    """CLAUDE.md, Geld; zusätzlich zur Prüfung über ganz ``backend/app``."""
    dateien = python_dateien(MODUL)
    assert dateien
    funde = {
        str(d.relative_to(APP)): z
        for d in dateien
        if (z := float_fundstellen(d.read_text(encoding="utf-8")))
    }
    assert funde == {}


def _importierte_module(datei: Path) -> set[str]:
    baum = ast.parse(datei.read_text(encoding="utf-8"))
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen.update(a.name for a in knoten.names)
        elif isinstance(knoten, ast.ImportFrom) and knoten.module:
            namen.add(knoten.module)
    return namen


def test_rechnet_nicht_und_kennt_keine_akte() -> None:
    """Kap. 1.2: keine Pfändungstabelle, keine Stammdaten, kein Bezug zu Akten; das Modul
    importiert kein anderes Modul (die Verträge von import-linter prüfen das ebenso)."""
    for datei in python_dateien(MODUL):
        for name in _importierte_module(datei):
            assert not name.startswith("app.module.verbindlichkeiten"), (datei, name)
            assert not name.startswith("app.kern.stammdaten"), (datei, name)
            assert not name.startswith("app.kern.ledger"), (datei, name)


def test_anmeldungen_beim_kern() -> None:
    lade_module()
    assert "liquiditaet.liquiditaetsstand" in TEXTE.kennungen()
    [tabelle] = [t for t in TEXTE.tabellen() if t.kennung == "liquiditaet.liquiditaetsstand"]
    assert tabelle.spalten == ("notiz",)


def test_widget_jungster_eigener_stand() -> None:
    assert liquiditaet_api.router.prefix == "/api/liquiditaet"  # Import meldet das Widget an
    [widget] = [w for w in WIDGETS.widgets() if w.kennung == "liquiditaet.stand"]
    assert widget.pfad == "/api/liquiditaet/dashboard/stand"
