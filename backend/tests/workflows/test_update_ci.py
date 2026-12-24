# SPDX-License-Identifier: AGPL-3.0-or-later
"""CI-Job „Update vom letzten Release“ (Fachkonzept 11.2, „Ablauf eines Updates“).

Statisch: Der Job läuft bei jedem Pull Request und auf main, mit allen Schritten von
``.github/skripte/update-pruefen.sh`` in fester Reihenfolge und ohne Ausweg zum Überspringen.
Mit Attrappen für ``gh`` und ``docker``: Ist das Release nicht erreichbar, fehlt es oder stimmt
die Prüfsumme nicht, scheitert der Schritt, bevor Docker etwas startet. Den Weg selbst geht
der Job auf GitHub; hier wird nichts installiert.
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
CI = REPO / ".github" / "workflows" / "ci.yml"
SKRIPT = REPO / ".github" / "skripte" / "update-pruefen.sh"
TERMINAL = REPO / ".github" / "skripte" / "terminal.py"
INSTALLIEREN = REPO / "installer" / "gemeinsam" / "installieren.sh"
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = ("bash", "cat", "dirname", "grep", "mkdir", "rm", "sed", "sha256sum", "tar", "tee")

GH = """#!/bin/sh
echo "gh $*" >> "$PROTOKOLL"
case "${ATTRAPPE_GH:-da}" in
    weg) echo "gh: error connecting to api.github.com" >&2; exit 1 ;;
esac
case "$*" in
    *"releases?per_page"*) printf '%s\\n' "${ATTRAPPE_TAG:-}" ;;
    *releases/tags/*) echo 7 ;;
    *releases/assets/7*) printf 'kein Archiv' ;;
    *) exit 2 ;;
esac
"""
PROTOKOLLIEREN = """#!/bin/sh
echo "$(basename "$0") $*" >> "$PROTOKOLL"
"""


def _job() -> dict[str, Any]:
    workflow = cast(dict[Any, Any], yaml.safe_load(CI.read_text(encoding="utf-8")))
    return cast(dict[str, Any], workflow["jobs"]["update"])


def test_bei_jedem_pull_request_und_auf_main() -> None:
    workflow = cast(dict[Any, Any], yaml.safe_load(CI.read_text(encoding="utf-8")))
    # PyYAML liest den Schlüssel „on“ als True.
    assert workflow[True] == {"pull_request": None, "push": {"branches": ["main"]}}
    job = _job()
    assert "if" not in job
    assert "continue-on-error" not in job


def test_schritte_in_fester_reihenfolge_ohne_ausweg() -> None:
    schritte = _job()["steps"]
    aufrufe = [
        cast(str, s["run"]) for s in schritte if str(s.get("run", "")).startswith(".github/")
    ]
    assert aufrufe == [
        f".github/skripte/update-pruefen.sh {name}"
        for name in (
            "release",
            "daten",
            "testfassung",
            "rueckweg",
            "update",
            "zweite-person",
            "windows-rueckweg",
            "windows-update",
            "alle-module",
        )
    ]
    for schritt in schritte:
        assert "continue-on-error" not in schritt
        if str(schritt.get("run", "")).startswith(".github/"):
            assert "if" not in schritt


def test_install_sh_nimmt_weiter_nur_ghcr_mit_digest() -> None:
    """Der Testweg lockert die Prüfung von bilder.env nicht (Kopf von update-pruefen.sh)."""
    text = INSTALLIEREN.read_text(encoding="utf-8")
    assert r"grep -Eqx 'ghcr\.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}'" in text
    skript = SKRIPT.read_text(encoding="utf-8")
    assert "installieren.sh" not in skript
    assert "--aus-quellcode" not in skript


def test_registry_erst_nach_dem_release() -> None:
    """Die Registry unter dem Namen ghcr.io entsteht erst im Schritt „testfassung“."""
    skript = SKRIPT.read_text(encoding="utf-8")
    release = skript.index("schritt_release() {")
    testfassung = skript.index("schritt_testfassung() {")
    # Der Kopf der Datei beschreibt den Testweg; gezählt wird der Code danach.
    for zeichen in ("/etc/hosts", "certs.d/ghcr.io", "ghcr-attrappe"):
        assert release < testfassung < skript.index(zeichen, release), zeichen


# --- mit Attrappen -----------------------------------------------------------------------------


@dataclass
class Lauf:
    code: int
    fehler: str
    aufrufe: list[str]


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


def _release(tmp_path: Path, **umgebung: str) -> Lauf:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    (bin_ / "basename").symlink_to(cast(str, shutil.which("basename", path=SYSTEMPFAD)))
    _ausfuehrbar(bin_ / "gh", GH)
    for name in ("docker", "sudo", "curl"):
        _ausfuehrbar(bin_ / name, PROTOKOLLIEREN)
    protokoll = tmp_path / "protokoll"
    env = {
        "PATH": str(bin_),
        "PROTOKOLL": str(protokoll),
        "RUNNER_TEMP": str(tmp_path / "runner"),
        "GITHUB_REPOSITORY": "Beispiel/Finanzmanager",
    }
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(bin_ / "bash"), str(SKRIPT), "release"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
        timeout=30,
    )
    aufrufe = protokoll.read_text(encoding="utf-8").splitlines() if protokoll.exists() else []
    return Lauf(code=ergebnis.returncode, fehler=ergebnis.stderr, aufrufe=aufrufe)


def _ohne_gh(lauf: Lauf) -> list[str]:
    return [a for a in lauf.aufrufe if not a.startswith("gh ")]


def test_release_nicht_erreichbar(tmp_path: Path) -> None:
    lauf = _release(tmp_path, ATTRAPPE_GH="weg")
    assert lauf.code != 0
    assert "error connecting" in lauf.fehler
    assert _ohne_gh(lauf) == []


def test_kein_release(tmp_path: Path) -> None:
    lauf = _release(tmp_path, ATTRAPPE_TAG="")
    assert lauf.code != 0
    assert "Kein veröffentlichtes Release in Beispiel/Finanzmanager." in lauf.fehler
    assert _ohne_gh(lauf) == []


def test_pruefsumme_falsch(tmp_path: Path) -> None:
    lauf = _release(tmp_path, ATTRAPPE_TAG="v0.0.1")
    assert lauf.code != 0
    laden = (
        "gh api -H Accept: application/octet-stream repos/Beispiel/Finanzmanager/releases/assets/7"
    )
    assert laden in lauf.aufrufe
    assert _ohne_gh(lauf) == []
    assert not (tmp_path / "runner" / "update" / "installation").exists()


# --- Terminal-Treiber --------------------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 3])
def test_terminal_antwortet_erst_auf_die_frage(tmp_path: Path, code: int) -> None:
    """Eingaben vor der Frage gingen verloren; der Treiber wartet, bis sie dasteht."""
    antwort = tmp_path / "antwort"
    antwort.write_text("geheim\n", encoding="utf-8")
    befehl = tmp_path / "befehl.sh"
    _ausfuehrbar(
        befehl,
        "#!/bin/sh\n"
        "stty -echo\n"
        "sleep 1\n"
        "printf 'Passwort aus der Zeit der Sicherung: '\n"
        "read -r eingabe\n"
        'echo "gelesen: $eingabe"\n'
        f"exit {code}\n",
    )
    ergebnis = subprocess.run(  # noqa: S603 - Hilfsskript aus diesem Repository
        [
            sys.executable,
            str(TERMINAL),
            "--antwort",
            "aus der Zeit der Sicherung: ",
            str(antwort),
            "--",
            str(befehl),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert ergebnis.returncode == code
    assert "gelesen: geheim" in ergebnis.stdout
    assert ergebnis.stdout.count("geheim") == 1


def test_terminal_beantwortet_die_frage_nach_der_cursorposition(tmp_path: Path) -> None:
    """PowerShell unter Unix fragt vor Read-Host die Cursorposition ab und wartet auf sie."""
    befehl = tmp_path / "befehl.sh"
    _ausfuehrbar(
        befehl,
        "#!/bin/sh\n"
        "stty raw -echo\n"
        "printf '\\033[6n'\n"
        "antwort=$(dd bs=1 count=6 2>/dev/null)\n"
        "stty sane\n"
        "printf 'Position: %s\\n' \"$(printf '%s' \"$antwort\" | od -An -c | tr -d ' ')\"\n",
    )
    ergebnis = subprocess.run(  # noqa: S603 - Hilfsskript aus diesem Repository
        [sys.executable, str(TERMINAL), "--", str(befehl)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert ergebnis.returncode == 0
    assert "Position: 033[1;1R" in ergebnis.stdout


def test_terminal_meldet_eine_frage_die_nicht_kam(tmp_path: Path) -> None:
    antwort = tmp_path / "antwort"
    antwort.write_text("geheim\n", encoding="utf-8")
    ergebnis = subprocess.run(  # noqa: S603 - Hilfsskript aus diesem Repository
        [sys.executable, str(TERMINAL), "--antwort", "Frage: ", str(antwort), "--", "true"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert ergebnis.returncode == 0
    assert "Nicht gestellt: 'Frage: '" in ergebnis.stderr
