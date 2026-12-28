# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quellarchive am Release (Fachkonzept 11.3, Entscheidung vom 22.12.2026).

Die Liste ``.github/skripte/quellarchive.toml`` läuft hier gegen die installierten Pakete und gegen
``uv.lock``: Weicht eine Fassung ab oder kommt eine Bibliothek unter LGPL oder GPL dazu, scheitert
schon die CI und nicht erst das Veröffentlichen. Geladen wird hier nichts; das prüft der Probelauf.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import tomllib
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from app.kern.web.lizenzen import lizenzhinweise

REPO = Path(__file__).resolve().parents[3]
SKRIPTE = REPO / ".github" / "skripte"
WORKFLOW = REPO / ".github" / "workflows" / "veroeffentlichen.yml"
INHALT = b"erfundenes Archiv"


def _modul(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, SKRIPTE / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul  # dataclass schlägt das Modul dort nach
    spec.loader.exec_module(modul)
    return modul


quellarchive = _modul("quellarchive")
nativ = _modul("stueckliste_nativ")


def _lock() -> dict[str, dict[str, Any]]:
    lock = tomllib.loads((REPO / "backend" / "uv.lock").read_text(encoding="utf-8"))
    return {paket["name"]: paket for paket in lock["package"]}


@pytest.fixture
def image(tmp_path: Path) -> list[Any]:
    """Dieselben Angaben, die ``quellarchive.sh`` aus dem Image holt.

    psycopg-c ist nur dort installiert (E-48); seine Fassung legt ``uv.lock`` fest.
    """
    hinweise = lizenzhinweise()
    pakete = [[h.name, h.version, h.lizenz] for h in hinweise]
    if "psycopg-c" not in {h.name for h in hinweise}:
        pakete.append(["psycopg-c", _lock()["psycopg-c"]["version"], "LGPL-3.0-only"])
    bausteine = nativ.aus_paketen([metadata.distribution(h.name) for h in hinweise])
    (tmp_path / "pakete.json").write_text(json.dumps(pakete), encoding="utf-8")
    (tmp_path / "nativ.json").write_text(
        json.dumps([{"paket": paket, "baustein": baustein} for paket, baustein in bausteine]),
        encoding="utf-8",
    )
    return quellarchive.lies_image(tmp_path / "nativ.json", tmp_path / "pakete.json")


# --- Liste ----------------------------------------------------------------------------------


def test_liste_passt_zu_den_installierten_paketen(image: list[Any]) -> None:
    quellarchive.pruefe_fassungen(quellarchive.lies_liste(), image)


def test_liste_nennt_alles_fuer_den_neubau_von_lxml() -> None:
    teile = {archiv.teil for archiv in quellarchive.lies_liste()}
    assert teile == {
        ("lxml", ""),
        ("lxml", "libiconv"),
        ("lxml", "libxml2"),
        ("lxml", "libxslt"),
        ("lxml", "zlib"),
        ("psycopg", ""),
        ("psycopg-c", ""),
        ("docxtpl", ""),
    }
    # Diesen Patch verlangt der Bau, das Archiv von lxml enthält ihn nicht.
    assert "libxml2-2.14.6-backport1.patch" in {a.datei for a in quellarchive.lies_liste()}


def test_eintraege_sind_festgeschrieben() -> None:
    archive = quellarchive.lies_liste()
    namen = [archiv.datei for archiv in archive]
    assert len(set(namen)) == len(namen)
    for archiv in archive:
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]+", archiv.datei)
        assert not archiv.datei.startswith("finanzmanager-")
        assert archiv.fassung in archiv.datei
        assert re.fullmatch(r"[0-9a-f]{64}", archiv.sha256)
        assert archiv.quellen
        assert all(url.startswith("https://") for url in archiv.quellen)


@pytest.mark.parametrize("paket", ["lxml", "psycopg-c", "docxtpl"])
def test_archive_von_pypi_gleich_uv_lock(paket: str) -> None:
    [archiv] = [a for a in quellarchive.lies_liste() if a.teil == (paket, "")]
    sdist = _lock()[paket]["sdist"]
    assert f"sha256:{archiv.sha256}" == sdist["hash"]
    assert archiv.quellen[0] == sdist["url"]


def test_keine_archive_im_repository() -> None:
    namen = {archiv.datei for archiv in quellarchive.lies_liste()}
    assert not [pfad for pfad in SKRIPTE.iterdir() if pfad.name in namen]


# --- Abweichungen -----------------------------------------------------------------------------


def _geaendert(image: list[Any], teil: tuple[str, str], fassung: str) -> list[Any]:
    return [replace(e, fassung=fassung) if e.teil == teil else e for e in image]


def test_andere_fassung_der_libiconv_bricht_ab(image: list[Any]) -> None:
    anders = _geaendert(image, ("lxml", "libiconv"), "1.19")
    with pytest.raises(quellarchive.QuellarchivError, match=r"libiconv-1\.18.*im Image 1\.19"):
        quellarchive.pruefe_fassungen(quellarchive.lies_liste(), anders)


def test_andere_fassung_eines_pakets_bricht_ab(image: list[Any]) -> None:
    anders = _geaendert(image, ("psycopg-c", ""), "99.0")
    with pytest.raises(quellarchive.QuellarchivError, match=r"psycopg_c-.*im Image 99\.0"):
        quellarchive.pruefe_fassungen(quellarchive.lies_liste(), anders)


def test_archiv_ohne_bibliothek_im_image_bricht_ab(image: list[Any]) -> None:
    ohne = [e for e in image if e.teil != ("lxml", "zlib")]
    with pytest.raises(quellarchive.QuellarchivError, match="zlib in lxml steckt nicht im Image"):
        quellarchive.pruefe_fassungen(quellarchive.lies_liste(), ohne)


def test_neue_bibliothek_unter_lgpl_bricht_ab(image: list[Any]) -> None:
    neu = quellarchive.Enthalten(("erfunden", "libneu"), "1.0", "LGPL-2.1-or-later")
    with pytest.raises(quellarchive.QuellarchivError, match=r"libneu in erfunden 1\.0 .*Archiv"):
        quellarchive.pruefe_fassungen(quellarchive.lies_liste(), [*image, neu])


@pytest.mark.parametrize(
    ("lizenz", "erwartet"),
    [
        ("LGPL-3.0-only", True),
        ("GPL-3.0-or-later", True),
        ("GNU Lesser General Public License v3 (LGPLv3)", True),
        ("MIT AND LGPL-2.1-or-later", True),
        ("Apache-2.0 OR GPL-2.0-only", False),
        ("MIT OR Apache-2.0 OR LGPL-2.1-or-later", False),
        ("BSD-3-Clause", False),
        ("MPL-2.0", False),
        ("", False),
    ],
)
def test_welche_lizenz_ein_archiv_braucht(lizenz: str, *, erwartet: bool) -> None:
    assert quellarchive.braucht_quelltext(lizenz) is erwartet


# --- Laden ------------------------------------------------------------------------------------


def _archiv(*quellen: str) -> Any:
    return quellarchive.Archiv(
        datei="erfunden-1.0.tar.gz",
        paket="erfunden",
        fassung="1.0",
        sha256=hashlib.sha256(INHALT).hexdigest(),
        quellen=quellen,
    )


def _netz(antworten: dict[str, bytes]) -> Any:
    def hole(url: str, ziel: Path) -> bool:
        if url not in antworten:
            return False
        ziel.write_bytes(antworten[url])
        return True

    return hole


def test_laedt_und_prueft(tmp_path: Path) -> None:
    quelle = quellarchive.lade(_archiv("https://a"), tmp_path, _netz({"https://a": INHALT}))
    assert quelle == "https://a"
    assert [p.name for p in tmp_path.iterdir()] == ["erfunden-1.0.tar.gz"]
    assert (tmp_path / "erfunden-1.0.tar.gz").read_bytes() == INHALT


@pytest.mark.parametrize("erste", [{}, {"https://a": b"Fehlerseite"}])
def test_spiegel_wenn_das_ursprungsprojekt_nicht_liefert(
    tmp_path: Path, erste: dict[str, bytes]
) -> None:
    netz = _netz({**erste, "https://b": INHALT})
    assert quellarchive.lade(_archiv("https://a", "https://b"), tmp_path, netz) == "https://b"


@pytest.mark.parametrize("antworten", [{}, {"https://a": b"anderer Inhalt"}])
def test_ohne_passende_pruefsumme_bleibt_nichts_liegen(
    tmp_path: Path, antworten: dict[str, bytes]
) -> None:
    with pytest.raises(quellarchive.QuellarchivError, match="keine Quelle liefert"):
        quellarchive.lade(_archiv("https://a"), tmp_path, _netz(antworten))
    assert list(tmp_path.iterdir()) == []


# --- Workflow ---------------------------------------------------------------------------------


def _schritte(job: str) -> list[dict[str, Any]]:
    workflow = cast(dict[Any, Any], yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))
    return cast(list[dict[str, Any]], workflow["jobs"][job]["steps"])


@pytest.mark.parametrize("job", ["probelauf", "veroeffentlichen"])
def test_beide_laeufe_laden_vor_allem_weiteren(job: str) -> None:
    schritte = _schritte(job)
    namen = [schritt["name"] for schritt in schritte]
    stelle = namen.index("Quellarchive laden und prüfen")
    assert namen[stelle - 1] == "Images bauen und prüfen"
    schritt = schritte[stelle]
    assert schritt["run"] == '.github/skripte/quellarchive.sh "$BACKEND:$TAG" quellarchive'
    assert "if" not in schritt
    assert "continue-on-error" not in schritt


def test_erst_laden_dann_tag_und_release() -> None:
    namen = [schritt["name"] for schritt in _schritte("veroeffentlichen")]
    assert namen.index("Quellarchive laden und prüfen") < namen.index("Tag setzen")
    assert "quellarchive/*" in _schritte("veroeffentlichen")[-1]["run"]
