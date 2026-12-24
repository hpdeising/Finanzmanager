# SPDX-License-Identifier: AGPL-3.0-or-later
"""Jede Anmeldung eines Moduls kommt über ``lade_module()`` (CLAUDE.md, Modulgrenzen; E-62).

Schlüsselwechsel, Stichprobe der Wiederherstellung und Web-API kennen die Module nur über
``lade_module()``. Meldete ein Modul eine verschlüsselte Spalte in einer Datei an, die sein
Entry Point nicht lädt, ginge der Schlüsselwechsel still an ihr vorbei.

Deshalb vergleichen die Tests zwei frische Prozesse: einer lädt nur über ``lade_module()``, der
andere importiert jede Datei unter ``app.module``. Beide müssen dieselben Anmeldungen kennen.
"""

import json
import subprocess
import sys
from functools import cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

ANMELDUNGEN = """
import json
from app.kern.audit import REGISTER as audit
from app.kern.dashboard import REGISTER as dashboard
from app.kern.texte import REGISTER as texte
from app.kern.web.routerregister import REGISTER as router

print(json.dumps({
    "texte": sorted(f"{t.kennung}:{s}" for t in texte.tabellen() for s in t.spalten),
    "audit": sorted(p.tabelle for p in audit.tabellen()),
    "dashboard": sorted(w.kennung for w in dashboard.widgets()),
    "router": sorted(r.kennung for r in router.router()),
}))
"""

NUR_LADE_MODULE = """
from app.kern.module import lade_module
print(",".join(lade_module()))
"""

ALLE_DATEIEN = """
import importlib
import pkgutil
import app.module
for eintrag in pkgutil.walk_packages(app.module.__path__, "app.module."):
    importlib.import_module(eintrag.name)
print(",".join(sorted(e.name for e in pkgutil.iter_modules(app.module.__path__))))
"""


def _prozess(laden: str) -> tuple[tuple[str, ...], dict[str, list[str]]]:
    """Frischer Interpreter: erst ``laden``, dann die Anmeldungen ausgeben."""
    ausgabe = subprocess.run(  # noqa: S603 - fester Code aus diesem Test, keine Eingabe
        [sys.executable, "-c", laden + ANMELDUNGEN],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return tuple(ausgabe[0].split(",")), json.loads(ausgabe[1])


@cache
def _nur_lade_module() -> tuple[tuple[str, ...], dict[str, list[str]]]:
    return _prozess(NUR_LADE_MODULE)


@cache
def _alle_dateien() -> tuple[tuple[str, ...], dict[str, list[str]]]:
    return _prozess(ALLE_DATEIEN)


def test_jedes_modul_hat_einen_entry_point() -> None:
    assert (
        _nur_lade_module()[0]
        == _alle_dateien()[0]
        == ("depot", "forderungen", "konten", "liquiditaet", "verbindlichkeiten")
    )


def test_jede_verschluesselte_spalte_kommt_ueber_lade_module() -> None:
    """Der Schlüsselwechsel geht das Register durch; er kann keine Spalte mehr übergehen."""
    namen, ueber_lade_module = _nur_lade_module()
    alle = _alle_dateien()[1]
    assert ueber_lade_module["texte"] == alle["texte"]
    for eintrag in alle["texte"]:
        assert eintrag.split(".", 1)[0] in {"kern", *namen}, eintrag
    assert any(e.startswith("liquiditaet.") for e in alle["texte"])
    assert any(e.startswith("verbindlichkeiten.") for e in alle["texte"])


def test_audit_widgets_und_router_kommen_ueber_lade_module() -> None:
    ueber_lade_module = _nur_lade_module()[1]
    alle = _alle_dateien()[1]
    for register in ("audit", "dashboard", "router"):
        assert ueber_lade_module[register] == alle[register], register
    assert "liquiditaet.staende" in ueber_lade_module["router"]
