# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ablage der verschlüsselten Dateien im Dateisystem (Fachkonzept 11.1)."""

import stat
import uuid
from pathlib import Path
from typing import cast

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


def test_ersetzen_verwirft_einen_zwischenstand(tmp_path: Path) -> None:
    """Schlüsselwechsel (E-52): Ein abgebrochener Lauf kann einen Zwischenstand hinterlassen."""
    ablage = Ablage(tmp_path)
    dokument_id = uuid.uuid4()
    ablage.schreibe(dokument_id, b"alt")
    (tmp_path / f".{dokument_id}.neu").write_bytes(b"halb")
    ablage.ersetze(dokument_id, b"neu")
    assert ablage.lies(dokument_id) == b"neu"
    assert [p.name for p in tmp_path.iterdir()] == [str(dokument_id)]
    assert stat.S_IMODE((tmp_path / str(dokument_id)).stat().st_mode) == 0o600


def test_enthaelt_dokumente(tmp_path: Path) -> None:
    """Zwischenstände, fremde Dateien und Verzeichnisse zählen nicht (E-52, leere Ablage)."""
    ablage = Ablage(tmp_path)
    dokument_id = uuid.uuid4()
    assert ablage.enthaelt_dokumente() is False
    (tmp_path / f".{uuid.uuid4()}.neu").write_bytes(b"halb")
    (tmp_path / "lost+found").mkdir()
    (tmp_path / "notiz.txt").write_bytes(b"x")
    (tmp_path / str(uuid.uuid4())).mkdir()
    assert ablage.enthaelt_dokumente() is False
    ablage.schreibe(dokument_id, b"inhalt")
    assert ablage.enthaelt_dokumente() is True


class _FremderName:
    """Steht für eine ID, deren Text aus dem Verzeichnis führt; ein echtes UUID kann das nicht."""

    def __init__(self, text: str) -> None:
        self.text = text

    def __str__(self) -> str:
        return self.text


@pytest.mark.parametrize("text", ["../ausserhalb", "unter/ordner", "/etc/passwd", ".."])
def test_pfad_bleibt_im_verzeichnis(tmp_path: Path, text: str) -> None:
    (tmp_path / "ablage").mkdir()
    ablage = Ablage(tmp_path / "ablage")
    fremd = cast(uuid.UUID, _FremderName(text))
    with pytest.raises(ValueError, match="Ablage"):
        ablage.lies(fremd)
    with pytest.raises(ValueError, match="Ablage"):
        ablage.loesche(fremd)
    with pytest.raises(ValueError, match="Ablage"):
        ablage.schreibe(fremd, b"x")
    assert list((tmp_path / "ablage").iterdir()) == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ablage"]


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
