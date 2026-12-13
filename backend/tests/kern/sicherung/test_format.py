# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufbau einer Sicherungsdatei (Fachkonzept 11.1, E-44). Alle Daten sind erfunden."""

import io
import tarfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.kern.sicherung.format import (
    DOKUMENT_HOECHSTENS,
    Kopf,
    SicherungUngueltigError,
    UmschlagKopf,
    dateiname,
    info,
    oeffne,
    schreibe,
    zeitpunkt_aus_name,
)

ZEITPUNKT = datetime(2026, 12, 8, 18, 30, 5, tzinfo=UTC)
DOKUMENT = uuid.UUID("4f3e2d1c-0b9a-4876-9543-210fedcba987")


def kopf(dokumente: int = 1, **werte: object) -> Kopf:
    felder: dict[str, object] = {
        "erstellt_am": ZEITPUNKT,
        "revision": "0010",
        "haushalt_id": uuid.UUID("0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11"),
        "umschlaege": [
            UmschlagKopf(
                benutzer_id=uuid.UUID("9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"),
                art="passwort",
                salz=bytes(16),
                kdf_speicher=64,
                kdf_durchlaeufe=1,
                kdf_parallel=1,
                umschlag=bytes(60),
            )
        ],
        "sicherungsschluessel": bytes(32),
        "privat": bytes(60),
        "dokumente": dokumente,
    }
    felder.update(werte)
    return Kopf.model_validate(felder)


def archiv(pfad: Path, eintraege: list[tuple[str, bytes]]) -> Path:
    with tarfile.open(pfad, "w", format=tarfile.PAX_FORMAT) as tar:
        for name, daten in eintraege:
            eintrag = tarfile.TarInfo(name)
            eintrag.size = len(daten)
            tar.addfile(eintrag, io.BytesIO(daten))
    return pfad


def test_dateiname_und_zeitpunkt() -> None:
    name = dateiname(ZEITPUNKT)
    assert name == "finanzmanager-20261208T183005Z.sicherung"
    assert zeitpunkt_aus_name(name) == ZEITPUNKT
    for fremd in ("finanzmanager-20261308T183005Z.sicherung", f"{name}.neu", f".{name}", "x"):
        assert zeitpunkt_aus_name(fremd) is None


def test_hin_und_zurueck(tmp_path: Path) -> None:
    datei = tmp_path / "dokument"
    datei.write_bytes(b"verschluesselt")
    k = kopf()
    ziel = tmp_path / "s.sicherung"
    with ziel.open("wb") as aus:
        schreibe(aus, k.als_bytes(), b"dump", [(DOKUMENT, datei)])
    with oeffne(ziel) as inhalt:
        assert inhalt.kopf == k
        assert inhalt.kopf_bytes == k.als_bytes()
        assert inhalt.datenbank == b"dump"
        assert [(d, f.read()) for d, f in inhalt.dokumente()] == [(DOKUMENT, b"verschluesselt")]


def test_kopf_ohne_personenbezug() -> None:
    """Der Kopf ist Klartext; er nennt nur IDs, Zeitpunkte und Schlüsselmaterial."""
    assert set(kopf().model_dump()) == {
        "format",
        "version",
        "erstellt_am",
        "revision",
        "haushalt_id",
        "umschlaege",
        "dek_umschlaege",
        "sicherungsschluessel",
        "privat",
        "dokumente",
    }


def test_info_bindet_den_kopf() -> None:
    assert info(kopf().als_bytes()) != info(kopf(revision="0009").als_bytes())


@pytest.mark.parametrize(
    "eintraege",
    [
        [],
        [("datenbank.hpke", b"d"), ("kopf.json", b"k")],
        [("kopf.json", b"{}"), ("datenbank.hpke", b"d")],
        [("kopf.json", None), ("anders", b"d")],
        [("kopf.json", None), ("datenbank.hpke", b"d"), ("../ausserhalb", b"x")],
        [("kopf.json", None), ("datenbank.hpke", b"d"), ("dokumente/../../x", b"x")],
        [("kopf.json", None), ("datenbank.hpke", b"d"), ("dokumente/kein-uuid", b"x")],
        [
            ("kopf.json", None),
            ("datenbank.hpke", b"d"),
            (f"dokumente/{str(DOKUMENT).upper()}", b"x"),
        ],
        [
            ("kopf.json", None),
            ("datenbank.hpke", b"d"),
            (f"dokumente/{DOKUMENT}", b"x"),
            (f"dokumente/{DOKUMENT}", b"x"),
        ],
        [("kopf.json", None), ("datenbank.hpke", b"d")],
        [
            ("kopf.json", None),
            ("datenbank.hpke", b"d"),
            (f"dokumente/{DOKUMENT}", b"x"),
            ("rest", b"x"),
        ],
    ],
)
def test_lehnt_fremden_aufbau_ab(tmp_path: Path, eintraege: list[tuple[str, bytes | None]]) -> None:
    gueltig = kopf().als_bytes()
    pfad = archiv(tmp_path / "s", [(n, gueltig if d is None else d) for n, d in eintraege])
    with pytest.raises(SicherungUngueltigError), oeffne(pfad) as inhalt:
        list(inhalt.dokumente())


def test_lehnt_verknuepfung_ab(tmp_path: Path) -> None:
    pfad = tmp_path / "s"
    with tarfile.open(pfad, "w", format=tarfile.PAX_FORMAT) as tar:
        for name, daten in (("kopf.json", kopf().als_bytes()), ("datenbank.hpke", b"d")):
            eintrag = tarfile.TarInfo(name)
            eintrag.size = len(daten)
            tar.addfile(eintrag, io.BytesIO(daten))
        link = tarfile.TarInfo(f"dokumente/{DOKUMENT}")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    with pytest.raises(SicherungUngueltigError), oeffne(pfad) as inhalt:
        list(inhalt.dokumente())


def test_lehnt_zu_grosses_dokument_ab(tmp_path: Path) -> None:
    datei = tmp_path / "gross"
    with datei.open("wb") as aus:
        aus.truncate(DOKUMENT_HOECHSTENS + 1)
    with (tmp_path / "s").open("wb") as aus, pytest.raises(SicherungUngueltigError):
        schreibe(aus, kopf().als_bytes(), b"d", [(DOKUMENT, datei)])


def test_keine_tar_datei(tmp_path: Path) -> None:
    pfad = tmp_path / "s"
    pfad.write_bytes(b"kein Archiv" * 100)
    with pytest.raises(SicherungUngueltigError), oeffne(pfad):
        pass
