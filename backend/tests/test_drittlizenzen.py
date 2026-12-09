# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lizenzhinweise Dritter: Texte vollständig, ``THIRD-PARTY-LICENSES`` fürs Image (Kap. 11.3).

Ob die Lizenzen erlaubt sind, prüft ``test_lizenzen.py``. Hier geht es darum, dass zu jedem
Paket, das der Server zur Laufzeit nutzt, der Lizenztext mitkommt (E-20), und dass die Datei
für das Docker-Image alles enthält (E-48).
"""

from pathlib import Path

import pytest

from app.kern.web import lizenzdatei
from app.kern.web.lizenzen import Lizenzhinweis, lizenzhinweise


def test_jedes_laufzeitpaket_hat_einen_lizenztext() -> None:
    ohne = [f"{h.name} {h.version}" for h in lizenzhinweise() if not h.text.strip()]
    assert ohne == [], "Lizenztext fehlt; Ergänzung unter backend/lizenzen/<paket>/ anlegen"


def test_docxtpl_bekommt_den_text_aus_dem_ursprungsprojekt() -> None:
    """Das Wheel von docxtpl enthält keinen Lizenztext; die LGPL-2.1 verlangt ihn."""
    [docxtpl] = [h for h in lizenzhinweise() if h.name.lower() == "docxtpl"]
    assert docxtpl.lizenz == "LGPL-2.1-only"
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in docxtpl.text
    assert "Version 2.1, February 1999" in docxtpl.text


def test_binary_wheel_gehoert_nicht_zur_laufzeit() -> None:
    """E-48: psycopg-binary gibt es nur für Entwicklung und Tests (Gruppe dev)."""
    namen = {h.name.lower() for h in lizenzhinweise()}
    assert "psycopg" in namen
    assert "psycopg-binary" not in namen


def test_datei_enthaelt_pakete_und_native_komponenten(tmp_path: Path) -> None:
    nativ = tmp_path / "copyright"
    nativ.write_text("Portions Copyright (c) 1996-2026, PostgreSQL Global Development Group\n")
    ziel = tmp_path / "THIRD-PARTY-LICENSES"

    assert lizenzdatei.main([str(ziel), "--nativ", f"PostgreSQL 18 (pg_dump)={nativ}"]) == 0

    inhalt = ziel.read_text(encoding="utf-8")
    assert inhalt.startswith("Lizenzhinweise Dritter im Backend des Finanzmanagers.")
    hinweise = lizenzhinweise()
    for hinweis in hinweise:
        assert f"\n{hinweis.name} {hinweis.version} ({hinweis.lizenz})\n" in inhalt
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in inhalt
    assert "\nPostgreSQL 18 (pg_dump)\n" in inhalt
    assert "PostgreSQL Global Development Group" in inhalt
    # Entwicklungswerkzeuge gehören nicht dazu.
    for werkzeug in ("pytest", "ruff", "pyright", "hypothesis"):
        assert f"\n{werkzeug} " not in inhalt
    # Pakete in der Reihenfolge der Seite „Lizenzen“, native Komponenten danach.
    stellen = [inhalt.index(f"\n{h.name} {h.version} (") for h in hinweise]
    assert stellen == sorted(stellen)
    assert inhalt.index("\nPostgreSQL 18 (pg_dump)\n") > stellen[-1]


def test_fehlender_lizenztext_bricht_den_bau_ab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ohne_text() -> list[Lizenzhinweis]:
        return [Lizenzhinweis(name="ohne-text", version="1.0", lizenz="MIT", text="")]

    monkeypatch.setattr(lizenzdatei, "lizenzhinweise", ohne_text)

    with pytest.raises(SystemExit, match=r"ohne-text 1\.0"):
        lizenzdatei.main([str(tmp_path / "THIRD-PARTY-LICENSES")])
    assert not (tmp_path / "THIRD-PARTY-LICENSES").exists()


@pytest.mark.parametrize("angabe", ["ohne-gleichheitszeichen", "Name=/gibt/es/nicht"])
def test_falsche_native_angabe_bricht_ab(tmp_path: Path, angabe: str) -> None:
    with pytest.raises(SystemExit):
        lizenzdatei.main([str(tmp_path / "THIRD-PARTY-LICENSES"), "--nativ", angabe])
