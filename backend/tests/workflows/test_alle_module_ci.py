# SPDX-License-Identifier: AGPL-3.0-or-later
"""CI-Job „Ende zu Ende (alle Module)“ (Fachkonzept Kap. 12, M9i).

Statisch: Der Job ruft alle Schritte von ``.github/skripte/alle_module.py`` in fester Reihenfolge
auf, ohne Ausweg zum Überspringen, und der Vergleich der Stände liest jedes Modul. Den Ablauf
selbst geht der Job auf GitHub.
"""

import re
from pathlib import Path
from typing import Any, cast

import yaml

REPO = Path(__file__).resolve().parents[3]
CI = REPO / ".github" / "workflows" / "ci.yml"
SKRIPT = REPO / ".github" / "skripte" / "alle_module.py"
SCHRITTE = [
    "start",
    "haushalt",
    "zweite-person",
    "getrennt",
    "wiederherstellen",
    "entfernen",
    "protokolle",
]


def test_schritte_in_fester_reihenfolge_ohne_ausweg() -> None:
    workflow = cast(dict[Any, Any], yaml.safe_load(CI.read_text(encoding="utf-8")))
    job = cast(dict[str, Any], workflow["jobs"]["alle-module"])
    assert job["name"] == "Ende zu Ende (alle Module)"
    assert not {"if", "continue-on-error"} & job.keys()
    aufrufe = [s for s in job["steps"] if str(s.get("run", "")).startswith(".github/")]
    assert [s["run"] for s in aufrufe] == [f".github/skripte/alle_module.py {n}" for n in SCHRITTE]
    for schritt in job["steps"]:
        assert "continue-on-error" not in schritt
    for schritt in aufrufe:
        assert "if" not in schritt


def test_skript_kennt_genau_diese_schritte_und_jedes_modul() -> None:
    skript = SKRIPT.read_text(encoding="utf-8")
    verteiler = skript[skript.index("SCHRITTE = {") : skript.index('if __name__ == "__main__"')]
    assert re.findall(r'^    "([a-z-]+)":', verteiler, flags=re.MULTILINE) == SCHRITTE
    stand = skript[skript.index("def stand(") : skript.index("def unveraendert(")]
    for modul in ("verbindlichkeiten", "konten", "forderungen", "depot", "liquiditaet"):
        assert f"/api/{modul}" in stand, modul
    haushalt = skript[skript.index("def haushalt(") : skript.index("def zweite_person(")]
    assert "_rufe_kurse_ab(ich, papier)" in haushalt
    assert "_lies_auszug_ein(ich)" in haushalt
    assert "_rufe_dollarkurs_ab(ich, " in haushalt
    assert "/auszug/vorschau" in stand
