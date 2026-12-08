# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherungsschlüssel des Haushalts (Fachkonzept 11.1, E-44). Alle Daten sind erfunden."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit.schluessel import neuer_dek
from app.kern.sicherung import Sicherungsschluessel, stelle_sicherungsschluessel_sicher
from app.kern.sicherung.schluessel import (
    entschluessele,
    neues_schluesselpaar,
    oeffne_privat,
    verschluessele,
)

HAUSHALT = uuid.UUID("0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11")


def test_paar_verschluesselt_und_oeffnet() -> None:
    dek = neuer_dek()
    oeffentlich, privat = neues_schluesselpaar(HAUSHALT, dek)
    assert (len(oeffentlich), len(privat)) == (32, 60)
    chiffrat = verschluessele(oeffentlich, b"Dump", b"kopf")
    schluessel = oeffne_privat(HAUSHALT, dek, privat)
    assert schluessel is not None
    assert entschluessele(schluessel, chiffrat, b"kopf") == b"Dump"
    assert entschluessele(schluessel, chiffrat, b"anderer kopf") is None
    assert entschluessele(schluessel, chiffrat[:-1] + bytes([chiffrat[-1] ^ 1]), b"kopf") is None


def test_privat_nur_mit_dek_und_haushalt() -> None:
    dek = neuer_dek()
    _, privat = neues_schluesselpaar(HAUSHALT, dek)
    assert oeffne_privat(HAUSHALT, neuer_dek(), privat) is None
    assert oeffne_privat(uuid.uuid4(), dek, privat) is None


def test_sicherstellen_legt_genau_ein_paar_an(session: Session) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    dek = neuer_dek()
    stelle_sicherungsschluessel_sicher(session, haushalt_id=haushalt.id, dek=dek)
    erstes = session.scalars(select(Sicherungsschluessel.oeffentlich)).one()
    stelle_sicherungsschluessel_sicher(session, haushalt_id=haushalt.id, dek=dek)
    assert session.scalar(select(func.count()).select_from(Sicherungsschluessel)) == 1
    assert session.scalars(select(Sicherungsschluessel.oeffentlich)).one() == erstes
