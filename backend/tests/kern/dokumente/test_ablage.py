# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ablage der verschlüsselten Dateien im Dateisystem (Fachkonzept 11.1)."""

import stat
import uuid
from pathlib import Path

import pytest

from app.kern.dokumente import ABLAGE_VARIABLE, Ablage, ablage_aus_umgebung


def test_schreiben_lesen_loeschen(tmp_path: Path) -> None:
    ablage = Ablage(tmp_path)
    dokument_id = uuid.uuid4()
    assert ablage.lies(dokument_id) is None
    ablage.schreibe(dokument_id, b"verschluesselt")
    assert ablage.lies(dokument_id) == b"verschluesselt"
    assert [p.name for p in tmp_path.iterdir()] == [str(dokument_id)]
    assert stat.S_IMODE((tmp_path / str(dokument_id)).stat().st_mode) == 0o600
    ablage.loesche(dokument_id)
    ablage.loesche(dokument_id)  # fehlt schon: nichts zu tun
    assert list(tmp_path.iterdir()) == []


def test_ueberschreibt_nie(tmp_path: Path) -> None:
    ablage = Ablage(tmp_path)
    dokument_id = uuid.uuid4()
    ablage.schreibe(dokument_id, b"erste")
    with pytest.raises(FileExistsError):
        ablage.schreibe(dokument_id, b"zweite")
    assert ablage.lies(dokument_id) == b"erste"
    assert len(list(tmp_path.iterdir())) == 1


def test_verzeichnis_muss_es_geben(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=ABLAGE_VARIABLE):
        Ablage(tmp_path / "fehlt")


def test_aus_der_umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ABLAGE_VARIABLE, raising=False)
    assert ablage_aus_umgebung() is None
    monkeypatch.setenv(ABLAGE_VARIABLE, str(tmp_path))
    ablage = ablage_aus_umgebung()
    assert ablage is not None
    assert ablage.verzeichnis == tmp_path
