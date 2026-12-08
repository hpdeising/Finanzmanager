# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente ablegen, lesen und löschen (Fachkonzept 11.1; Entscheidung vom 08.12.2026).

Alle Dateien und Namen sind erfunden.
"""

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import (
    HOECHSTGROESSE,
    Ablage,
    Dateiart,
    Dokument,
    DokumentBeschaedigtError,
    DokumentUnbekanntError,
    DokumentUngueltigError,
    erkenne_dateiart,
    lege_dokument_an,
    lies_dokument,
    loesche_dokument,
    normalisiere_dateiname,
)
from app.kern.haushalt import lege_haushalt_an
from tests.kern.dokumente.beispiele import JPEG, PDF, PNG

DEK = bytes(range(32))


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    return Ablage(tmp_path)


@pytest.fixture
def haushalt_id(session: Session) -> uuid.UUID:
    return lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id


@pytest.mark.parametrize(
    ("daten", "art"),
    [
        (PDF, Dateiart.PDF),
        (JPEG, Dateiart.JPEG),
        (PNG, Dateiart.PNG),
        (b"GIF89a", None),
        (b"<html><script>", None),
        (b"PK\x03\x04", None),  # DOCX und andere ZIP-Dateien
        (b" %PDF-1.7", None),
        (b"", None),
    ],
)
def test_art_nach_dem_inhalt(daten: bytes, art: Dateiart | None) -> None:
    assert erkenne_dateiart(daten) == art


@pytest.mark.parametrize(
    ("eingabe", "erwartet"),
    [
        ("Titel.pdf", "Titel.pdf"),
        ("  Titel.pdf ", "Titel.pdf"),
        ("C:\\Users\\erika\\Scan 1.jpg", "Scan 1.jpg"),
        ("/home/erika/Bescheid.png", "Bescheid.png"),
        ("Überweisung März.pdf", "Überweisung März.pdf"),
        ("a" * 255, "a" * 255),
    ],
)
def test_dateiname(eingabe: str, erwartet: str) -> None:
    assert normalisiere_dateiname(eingabe) == erwartet


@pytest.mark.parametrize("eingabe", ["", "  ", "ordner/", "..", "a" * 256, "Zeile\nzwei.pdf"])
def test_ungueltiger_dateiname(eingabe: str) -> None:
    with pytest.raises(DokumentUngueltigError):
        normalisiere_dateiname(eingabe)


def test_ablegen_und_lesen(session: Session, ablage: Ablage, haushalt_id: uuid.UUID) -> None:
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="Titel.pdf", daten=PDF
    )
    assert (neu.art, neu.dateiname, neu.groesse, neu.schluesselversion) == (
        "pdf",
        "Titel.pdf",
        len(PDF),
        1,
    )
    assert neu.sha256 == hashlib.sha256(PDF).digest()
    gespeichert = ablage.lies(neu.id)
    assert gespeichert is not None
    assert PDF not in gespeichert
    gefunden, inhalt = lies_dokument(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dokument_id=neu.id
    )
    assert (gefunden.id, inhalt) == (neu.id, PDF)


@pytest.mark.parametrize(
    ("daten", "meldung"),
    [
        (b"", "leer"),
        (b"GIF89a", "nur PDF, JPEG und PNG"),
        (PDF + bytes(HOECHSTGROESSE), "20 MiB"),
    ],
)
def test_abgelehnte_datei_landet_nirgends(
    session: Session, ablage: Ablage, haushalt_id: uuid.UUID, daten: bytes, meldung: str
) -> None:
    with pytest.raises(DokumentUngueltigError, match=meldung):
        lege_dokument_an(
            session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="x.pdf", daten=daten
        )
    assert list(ablage.verzeichnis.iterdir()) == []
    assert session.scalars(select(Dokument)).all() == []


def test_genau_zwanzig_mib(session: Session, ablage: Ablage, haushalt_id: uuid.UUID) -> None:
    daten = PDF + bytes(HOECHSTGROESSE - len(PDF))
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="gross.pdf", daten=daten
    )
    assert neu.groesse == HOECHSTGROESSE == 20 * 1024 * 1024


def test_nur_im_eigenen_haushalt(session: Session, ablage: Ablage, haushalt_id: uuid.UUID) -> None:
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="a.png", daten=PNG
    )
    anderer = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    with pytest.raises(DokumentUnbekanntError):
        lies_dokument(session, ablage, haushalt_id=anderer, dek=DEK, dokument_id=neu.id)
    with pytest.raises(DokumentUnbekanntError):
        loesche_dokument(session, ablage, haushalt_id=anderer, dokument_id=neu.id)
    assert ablage.lies(neu.id) is not None


def test_beschaedigt_falscher_schluessel_oder_fehlende_datei(
    session: Session, ablage: Ablage, haushalt_id: uuid.UUID
) -> None:
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="a.jpg", daten=JPEG
    )
    with pytest.raises(DokumentBeschaedigtError):
        lies_dokument(session, ablage, haushalt_id=haushalt_id, dek=bytes(32), dokument_id=neu.id)
    # Eine fremde, gültig verschlüsselte Datei unter dieser ID passt nicht (Zusatzdaten).
    fremd = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="b.jpg", daten=JPEG
    )
    inhalt = ablage.lies(fremd.id)
    assert inhalt is not None
    ablage.loesche(neu.id)
    with pytest.raises(DokumentBeschaedigtError):
        lies_dokument(session, ablage, haushalt_id=haushalt_id, dek=DEK, dokument_id=neu.id)
    ablage.schreibe(neu.id, inhalt)
    with pytest.raises(DokumentBeschaedigtError):
        lies_dokument(session, ablage, haushalt_id=haushalt_id, dek=DEK, dokument_id=neu.id)


def test_loeschen_ist_endgueltig(session: Session, ablage: Ablage, haushalt_id: uuid.UUID) -> None:
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=DEK, dateiname="a.pdf", daten=PDF
    )
    loesche_dokument(session, ablage, haushalt_id=haushalt_id, dokument_id=neu.id)
    assert ablage.lies(neu.id) is None
    assert session.get(Dokument, neu.id) is None
    with pytest.raises(DokumentUnbekanntError):
        lies_dokument(session, ablage, haushalt_id=haushalt_id, dek=DEK, dokument_id=neu.id)
