# SPDX-License-Identifier: AGPL-3.0-or-later
"""CI-Job „Backend“: Die Tests laufen in Teilen, und kein Test fällt dabei heraus.

Die Aufteilung steht in ``.github/skripte/testteile.toml``. Jede Testdatei gehört zu genau einem
Teil, die CI startet genau diese Teile, und „Backend“ ist nur grün, wenn alle grün sind.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
BACKEND = REPO / "backend"
CI = REPO / ".github" / "workflows" / "ci.yml"
SKRIPT = REPO / ".github" / "skripte" / "testteile.py"
TEILE = ("1", "2", "3", "4")


def _modul() -> Any:
    spec = importlib.util.spec_from_file_location("testteile", SKRIPT)
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


testteile = _modul()


def _jobs() -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"])


def _aufruf(*argumente: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [sys.executable, str(SKRIPT), *argumente], capture_output=True, text=True, check=False
    )


def _ablage(tmp_path: Path, *dateien: str) -> Path:
    for name in dateien:
        datei = tmp_path / name
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.touch()
    return tmp_path


def test_teile_enthalten_jede_testdatei_genau_einmal() -> None:
    """Gegen die Dateien auf der Platte, mit dem, was das Skript der CI wirklich ausgibt."""
    ausgegeben: list[str] = []
    for teil in TEILE:
        lauf = _aufruf(teil)
        assert lauf.returncode == 0, lauf.stderr
        dateien = lauf.stdout.splitlines()
        assert dateien
        ausgegeben += dateien
    vorhanden = [
        (Path(ordner) / name).relative_to(BACKEND).as_posix()
        for ordner, _, namen in os.walk(BACKEND / "tests")
        for name in namen
        if re.fullmatch(r"test_.*\.py|.*_test\.py", name)
    ]
    assert sorted(ausgegeben) == sorted(vorhanden)


def test_pytest_sammelt_mit_den_ueblichen_dateinamen() -> None:
    """Das Skript sucht nach den Vorgaben von pytest; eine eigene Einstellung gibt es nicht."""
    projekt = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    einstellung = projekt["tool"]["pytest"]["ini_options"]
    assert einstellung["testpaths"] == ["tests"]
    assert "python_files" not in einstellung


def test_datei_ohne_teil_bricht_ab(tmp_path: Path) -> None:
    ablage = _ablage(tmp_path, "tests/a/test_eins.py", "tests/b/test_zwei.py")
    with pytest.raises(testteile.TeileError, match=r"tests/b/test_zwei\.py: in keinem Teil"):
        testteile.verteile(ablage, {"1": ["tests/a/*"]})


def test_datei_in_zwei_teilen_bricht_ab(tmp_path: Path) -> None:
    ablage = _ablage(tmp_path, "tests/a/test_eins.py", "tests/a/test_zwei.py")
    with pytest.raises(testteile.TeileError, match=r"tests/a/test_zwei\.py: in Teil 1, 2"):
        testteile.verteile(ablage, {"1": ["tests/a/*"], "2": ["tests/a/test_z*"]})


def test_muster_ohne_datei_bricht_ab(tmp_path: Path) -> None:
    """Sonst bekäme pytest für einen leeren Teil keine Datei und liefe über alles."""
    ablage = _ablage(tmp_path, "tests/a/test_eins.py")
    with pytest.raises(testteile.TeileError, match=r"tests/b/\*: passt auf keine Testdatei"):
        testteile.verteile(ablage, {"1": ["tests/a/*"], "2": ["tests/b/*"]})


@pytest.mark.parametrize("argumente", [(), ("0",), ("5",), ("",)])
def test_unbekannter_teil_bricht_ab(argumente: tuple[str, ...]) -> None:
    lauf = _aufruf(*argumente)
    assert lauf.returncode != 0
    assert lauf.stdout == ""


def test_ci_startet_jeden_teil_vollstaendig() -> None:
    job = _jobs()["backend-tests"]
    assert not {"if", "continue-on-error"} & job.keys()
    assert job["strategy"] == {"fail-fast": False, "matrix": {"teil": [int(t) for t in TEILE]}}
    assert job["env"]["TEIL"] == "${{ matrix.teil }}"
    assert job["env"]["FINANZMANAGER_HYPOTHESIS_DB_PROFIL"] == "db-ci"
    for schritt in job["steps"]:
        assert not {"if", "continue-on-error"} & schritt.keys()
    (tests,) = [s["run"] for s in job["steps"] if "pytest" in str(s.get("run", ""))]
    assert tests.splitlines() == [
        'dateien="$(uv run --locked python ../.github/skripte/testteile.py "$TEIL")"',
        'mapfile -t liste <<<"$dateien"',
        'uv run --locked pytest "${liste[@]}"',
    ]


def test_pruefungen_laufen_einmal() -> None:
    jobs = _jobs()
    assert "strategy" not in jobs["backend-pruefungen"]
    laeufe = {
        name: "\n".join(str(s.get("run", "")) for s in job["steps"]) for name, job in jobs.items()
    }
    for befehl in (
        "ruff check",
        "ruff format --check",
        "run --locked pyright",
        "lint-imports",
        "alembic upgrade head",
    ):
        jobs_mit_befehl = [name for name in laeufe if befehl in laeufe[name]]
        assert jobs_mit_befehl == ["backend-pruefungen"], befehl
    for schritt in jobs["backend-pruefungen"]["steps"]:
        assert "continue-on-error" not in schritt


def test_beide_jobs_nutzen_dieselbe_datenbank() -> None:
    """Der Digest steht zweimal im Workflow und wird von Hand aktualisiert."""
    jobs = _jobs()
    pruefungen = jobs["backend-pruefungen"]["services"]["postgres"]
    assert pruefungen == jobs["backend-tests"]["services"]["postgres"]


@pytest.mark.parametrize("pruefungen", ["success", "failure", "cancelled", "skipped", ""])
@pytest.mark.parametrize("tests", ["success", "failure", "cancelled", "skipped", ""])
def test_backend_ist_nur_gruen_wenn_alles_gruen_ist(pruefungen: str, tests: str) -> None:
    """„Backend“ ist die Pflichtprüfung. Übersprungen zählte sie als bestanden, daher always()."""
    job = _jobs()["backend"]
    assert job["name"] == "Backend"
    assert job["if"] == "${{ always() }}"
    assert job["needs"] == ["backend-pruefungen", "backend-tests"]
    assert "continue-on-error" not in job
    (schritt,) = job["steps"]
    assert not {"if", "continue-on-error"} & schritt.keys()
    assert schritt["env"] == {
        "PRUEFUNGEN": "${{ needs.backend-pruefungen.result }}",
        "TESTS": "${{ needs.backend-tests.result }}",
    }
    bash = shutil.which("bash")
    assert bash is not None
    lauf = subprocess.run(  # noqa: S603 - Schritt aus ci.yml, feste Argumente
        [bash, "-e", "-c", schritt["run"]],
        env={"PATH": os.environ["PATH"], "PRUEFUNGEN": pruefungen, "TESTS": tests},
        capture_output=True,
        check=False,
    )
    assert (lauf.returncode == 0) == (pruefungen == tests == "success")
