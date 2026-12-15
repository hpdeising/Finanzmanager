# SPDX-License-Identifier: AGPL-3.0-or-later
"""CI-Job „Ende zu Ende (zwei Personen)“ (Fachkonzept Kap. 12, M9a).

Statisch: Der Job ruft alle Schritte von ``.github/skripte/zwei-personen-pruefen.sh`` in fester
Reihenfolge auf, ohne Ausweg zum Überspringen, und die Prüfung der Protokolle sucht nach jedem
erfundenen Personendatum, das das Skript verwendet. Den Ablauf selbst geht der Job auf GitHub.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

import yaml

REPO = Path(__file__).resolve().parents[3]
CI = REPO / ".github" / "workflows" / "ci.yml"
SKRIPT = REPO / ".github" / "skripte" / "zwei-personen-pruefen.sh"
SCHRITTE = (
    "start",
    "einrichten",
    "einladen",
    "freigeben",
    "sichern",
    "entfernen",
    "wiederherstellen",
    "behalten",
    "protokolle",
)
# Konstanten des Skripts, die keine Personendaten sind: Pfade, Adresse, Präfix der Schnittstelle.
TECHNISCH = {"QUELLE", "ARBEIT", "ADRESSE", "ZIEL", "ABLAGE", "V"}


def _job() -> dict[str, Any]:
    workflow = cast(dict[Any, Any], yaml.safe_load(CI.read_text(encoding="utf-8")))
    return cast(dict[str, Any], workflow["jobs"]["zwei-personen"])


def _skript() -> str:
    return SKRIPT.read_text(encoding="utf-8")


def test_job_ohne_ausweg() -> None:
    job = _job()
    assert job["name"] == "Ende zu Ende (zwei Personen)"
    assert "if" not in job
    assert "continue-on-error" not in job


def test_schritte_in_fester_reihenfolge() -> None:
    schritte = _job()["steps"]
    aufrufe = [
        cast(str, s["run"]) for s in schritte if str(s.get("run", "")).startswith(".github/")
    ]
    assert aufrufe == [f".github/skripte/zwei-personen-pruefen.sh {name}" for name in SCHRITTE]
    for schritt in schritte:
        assert "continue-on-error" not in schritt
        if str(schritt.get("run", "")).startswith(".github/"):
            assert "if" not in schritt


def test_skript_kennt_genau_diese_schritte() -> None:
    skript = _skript()
    verteiler = skript[skript.index('case "${1:-}" in') :]
    assert re.findall(r"^    ([a-z]+)\) schritt_", verteiler, flags=re.MULTILINE) == list(SCHRITTE)
    assert "set -euo pipefail" in skript
    assert skript.startswith("#!/usr/bin/env bash\n# SPDX-License-Identifier: AGPL-3.0-or-later\n")


def test_protokolle_suchen_jedes_personendatum() -> None:
    """Jede erfundene Angabe aus dem Kopf des Skripts steht in der Liste, nach der die
    Prüfung der Protokolle sucht; eine neue Angabe ohne Eintrag dort fällt hier auf."""
    skript = _skript()
    konstanten = set(re.findall(r'^([A-Z][A-Z0-9_]*)="', skript, flags=re.MULTILINE))
    personendaten = konstanten - TECHNISCH
    assert {"ERSTE", "ZWEITE", "ERSTES_PASSWORT", "ZWEITES_PASSWORT", "IBAN_2"} <= personendaten
    pruefung = skript[skript.index("schritt_protokolle() {") :]
    liste = pruefung[pruefung.index("local geheimnisse=(") : pruefung.index("\n    )\n")]
    for name in sorted(personendaten):
        assert f'"${name}"' in liste, name
    # Codes und Schlüssel aus dem Ablauf gehören ebenso dazu.
    for datei in ("einmalcode", "einladungscode-1", "einladungscode-2"):
        assert f'"$(cat "$(a {datei})")"' in liste, datei
    for person in ("ERSTE", "ZWEITE"):
        assert f'"$(cat "$(a "schluessel-${person}")")"' in liste, person
    # Gesucht wird in allen Diensten und im Audit-Log, ohne Rücksicht auf Groß- und
    # Kleinschreibung.
    assert "docker compose logs --no-color >" in pruefung
    assert "FROM audit_log" in pruefung
    assert "grep -qiF --" in pruefung
