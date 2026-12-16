# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente der Akte: keine Datei ohne Eintrag (Fachkonzept 11.1). Alle Daten sind erfunden."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage, Dokument
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import Schluesselbund
from app.module.verbindlichkeiten.akten import (
    EreignisUnbekanntError,
    dokumente_der_akte,
    lege_akte_an,
    lege_aktendokument_an,
    lege_glaeubiger_an,
)
from tests.datenbank import person
from tests.kern.dokumente.beispiele import PDF

DEK = bytes(range(32))
BUND = Schluesselbund(version=1, dek=DEK)


@pytest.fixture
def akte(session: Session) -> tuple[uuid.UUID, uuid.UUID]:
    haushalt_id = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    eigentuemer_id = person(session, haushalt_id)
    glaeubiger_id = lege_glaeubiger_an(
        session, haushalt_id=haushalt_id, angelegt_von=eigentuemer_id, name="Muster Inkasso"
    )
    return haushalt_id, lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=eigentuemer_id, glaeubiger_id=glaeubiger_id
    )


def test_scheitert_der_commit_verschwindet_die_datei(
    session: Session,
    akte: tuple[uuid.UUID, uuid.UUID],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    haushalt_id, akte_id = akte
    ablage = Ablage(tmp_path)

    def scheitert() -> None:
        raise RuntimeError("Commit gescheitert")

    monkeypatch.setattr(session, "commit", scheitert)
    with pytest.raises(RuntimeError, match="Commit gescheitert"):
        lege_aktendokument_an(
            session,
            ablage,
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            dek=DEK,
            dateiname="Titel.pdf",
            daten=PDF,
        )
    assert list(tmp_path.iterdir()) == []


def test_fremdes_ereignis_vor_dem_ablegen_abgelehnt(
    session: Session, akte: tuple[uuid.UUID, uuid.UUID], tmp_path: Path
) -> None:
    haushalt_id, akte_id = akte
    with pytest.raises(EreignisUnbekanntError):
        lege_aktendokument_an(
            session,
            Ablage(tmp_path),
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            dek=DEK,
            dateiname="Titel.pdf",
            daten=PDF,
            ereignis_id=uuid.uuid4(),
        )
    assert list(tmp_path.iterdir()) == []
    assert session.scalars(select(Dokument)).all() == []
    assert dokumente_der_akte(session, haushalt_id=haushalt_id, akte_id=akte_id, bund=BUND) == []


def test_entwurf_bleibt_gekennzeichnet(
    session: Session, akte: tuple[uuid.UUID, uuid.UUID], tmp_path: Path
) -> None:
    """Ein abgelegtes Schreiben ist ein Entwurf, ein hochgeladenes Dokument nicht (Kap. 9)."""
    haushalt_id, akte_id = akte
    ablage = Ablage(tmp_path)
    for dateiname, entwurf in (("Titel.pdf", False), ("V-01 Entwurf 2026-12-08.pdf", True)):
        lege_aktendokument_an(
            session,
            ablage,
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            dek=DEK,
            dateiname=dateiname,
            daten=PDF,
            entwurf=entwurf,
        )
    gefunden = dokumente_der_akte(session, haushalt_id=haushalt_id, akte_id=akte_id, bund=BUND)
    assert sorted((d.dokument.dateiname, d.entwurf) for d in gefunden) == [
        ("Titel.pdf", False),
        ("V-01 Entwurf 2026-12-08.pdf", True),
    ]
