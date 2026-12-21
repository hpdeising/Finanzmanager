# SPDX-License-Identifier: AGPL-3.0-or-later
"""CI-Job „Ende zu Ende (Sprachmodell)“ (Fachkonzept Kap. 11.1 und 12, M9c, E-64).

Statisch: Der Job ruft alle Schritte von ``.github/skripte/sprachmodell-pruefen.sh`` in fester
Reihenfolge auf, ohne Ausweg zum Überspringen. Das Token kommt nur über die Umgebung an den
Server, direkt und über SSH, nie über eine Befehlszeile, und die Prüfung der Protokolle sucht nach
jedem geschützten Wert des Ablaufs, ohne ihn auszugeben. Den Ablauf selbst geht der Job auf GitHub.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

import yaml

REPO = Path(__file__).resolve().parents[3]
CI = REPO / ".github" / "workflows" / "ci.yml"
SKRIPT = REPO / ".github" / "skripte" / "sprachmodell-pruefen.sh"
CLIENT = REPO / ".github" / "skripte" / "sprachmodell_client.py"
SCHRITTE = ("start", "einrichten", "mcp", "ssh", "oberflaeche", "widerruf", "protokolle")
# Hilfsschritt, den der Client während der Verbindung aufruft; kein Schritt des Jobs.
HILFSSCHRITTE = ("widerrufen",)
# Konstanten des Skripts, die nichts Geschütztes sind: Pfade, Adresse, Namen, Port, Präfix.
TECHNISCH = {"QUELLE", "ARBEIT", "ADRESSE", "ZIEL", "V", "TOKEN_VARIABLE", "SSH_PORT", "SERVER"}


def _job() -> dict[str, Any]:
    workflow = cast(dict[Any, Any], yaml.safe_load(CI.read_text(encoding="utf-8")))
    return cast(dict[str, Any], workflow["jobs"]["sprachmodell"])


def _skript() -> str:
    return SKRIPT.read_text(encoding="utf-8")


def test_job_ohne_ausweg() -> None:
    job = _job()
    assert job["name"] == "Ende zu Ende (Sprachmodell)"
    assert "if" not in job
    assert "continue-on-error" not in job


def test_schritte_in_fester_reihenfolge() -> None:
    schritte = _job()["steps"]
    aufrufe = [
        cast(str, s["run"]) for s in schritte if str(s.get("run", "")).startswith(".github/")
    ]
    assert aufrufe == [f".github/skripte/sprachmodell-pruefen.sh {name}" for name in SCHRITTE]
    for schritt in schritte:
        assert "continue-on-error" not in schritt
        if str(schritt.get("run", "")).startswith(".github/"):
            assert "if" not in schritt


def test_skript_kennt_genau_diese_schritte() -> None:
    skript = _skript()
    verteiler = skript[skript.index('case "${1:-}" in') :]
    gefunden = re.findall(r"^    ([a-z]+)\) schritt_", verteiler, flags=re.MULTILINE)
    assert sorted(gefunden) == sorted(SCHRITTE + HILFSSCHRITTE)
    assert "set -euo pipefail" in skript
    assert skript.startswith("#!/usr/bin/env bash\n# SPDX-License-Identifier: AGPL-3.0-or-later\n")
    assert CLIENT.read_text(encoding="utf-8").startswith(
        "# SPDX-License-Identifier: AGPL-3.0-or-later\n"
    )


def test_token_nur_ueber_die_umgebung() -> None:
    """Server-Befehl wie in der README: ``-e NAME`` ohne Wert; über SSH mit ``SendEnv`` und
    ``AcceptEnv``. Das Token steht im Skript nur in der Zuweisung an die Umgebung."""
    skript = _skript()
    assert (
        'SERVER=(docker compose -f "$QUELLE/docker-compose.yml" exec -T -e "$TOKEN_VARIABLE"'
        " backend finanzmanager-mcp)"
    ) in skript
    assert 'ssh -o "SendEnv=$TOKEN_VARIABLE" -T rechner "${SERVER[@]}"' in skript
    assert "AcceptEnv $TOKEN_VARIABLE" in skript
    verwendungen = [z.strip() for z in skript.splitlines() if '"$(a token)"' in z]
    for zeile in verwendungen:
        assert (
            zeile.startswith('FINANZMANAGER_MCP_TOKEN="$(cat "$(a token)")"')
            or zeile.startswith('jq -r .zugangstoken "$(a freischaltung.json)" > "$(a token)"')
            or zeile.startswith('test "$(stat -c %a "$(a token)")" = 600')
            or zeile.startswith("grep -Eq ")
            or zeile.startswith('"$(cat "$(a token)")" "$PERSON"')
        ), zeile
    # Der Client prüft die Prozessliste, solange die Verbindung steht.
    client = CLIENT.read_text(encoding="utf-8")
    assert '"Das Token steht in der Prozessliste."' in client
    assert "env={TOKEN_VARIABLE: token}" in client


def test_protokolle_suchen_jeden_geschuetzten_wert() -> None:
    """Jede erfundene Angabe aus dem Kopf des Skripts steht in der Liste, nach der die
    Prüfung der Protokolle sucht; eine neue Angabe ohne Eintrag dort fällt hier auf."""
    skript = _skript()
    konstanten = set(re.findall(r'^([A-Z][A-Z0-9_]*)=["(]', skript, flags=re.MULTILINE))
    geschuetzt = konstanten - TECHNISCH
    assert {"PERSON", "PASSWORT", "ANWEISUNG", "GLAEUBIGER", "AKTENZEICHEN"} <= geschuetzt
    pruefung = skript[skript.index("schritt_protokolle() {") :]
    liste = pruefung[pruefung.index("local geheimnisse=(") : pruefung.index("\n    )\n")]
    for name in sorted(geschuetzt):
        assert f'"${name}"' in liste, name
    for datei in ("token", "einmalcode", "schluessel"):
        assert f'"$(cat "$(a {datei})")"' in liste, datei
    # Gesucht wird in allen Diensten, in den Mitschriften des MCP-Servers, im Protokoll des
    # sshd und im Audit-Log, ohne Rücksicht auf Groß- und Kleinschreibung; ein Treffer nennt
    # den Wert nicht.
    assert "docker compose logs --no-color >" in pruefung
    assert 'cat "$ARBEIT"/*.err >>' in pruefung
    assert 'sudo cat "$ARBEIT/ssh/sshd.log" >>' in pruefung
    assert "FROM audit_log" in pruefung
    assert "zugang = 'sprachmodell' AND aktion = 'lesen'" in pruefung
    assert "grep -qiF --" in pruefung
    assert 'enthält einen geschützten Wert.\\n\' "$datei" >&2' in pruefung
