# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kleine Datensätze mit dem DEK verschlüsseln (Fachkonzept 11.1)."""

import os

from hypothesis import given
from hypothesis import strategies as st

from app.kern.sicherheit.daten import (
    NONCE_LAENGE,
    TAG_LAENGE,
    entschluessele_daten,
    verschluessele_daten,
)

DEK = bytes(range(32))


@given(st.binary(max_size=2000))
def test_hin_und_zurueck(klartext: bytes) -> None:
    inhalt = verschluessele_daten(DEK, "test/zweck", klartext)
    assert len(inhalt) == NONCE_LAENGE + len(klartext) + TAG_LAENGE
    assert entschluessele_daten(DEK, "test/zweck", inhalt) == klartext


def test_jedes_mal_neue_nonce() -> None:
    a = verschluessele_daten(DEK, "test/zweck", b"Erika Musterfrau")
    b = verschluessele_daten(DEK, "test/zweck", b"Erika Musterfrau")
    assert a[:NONCE_LAENGE] != b[:NONCE_LAENGE]
    assert a != b


def test_klartext_steht_nicht_im_inhalt() -> None:
    assert b"Musterfrau" not in verschluessele_daten(DEK, "test/zweck", b"Erika Musterfrau")


def test_falscher_schluessel() -> None:
    inhalt = verschluessele_daten(DEK, "test/zweck", b"Erika")
    assert entschluessele_daten(os.urandom(32), "test/zweck", inhalt) is None


def test_anderer_zweck() -> None:
    """Ein Chiffrat aus einer anderen Zeile öffnet sich nicht."""
    inhalt = verschluessele_daten(DEK, "test/zweck/1", b"Erika")
    assert entschluessele_daten(DEK, "test/zweck/2", inhalt) is None


def test_veraenderter_inhalt() -> None:
    inhalt = bytearray(verschluessele_daten(DEK, "test/zweck", b"Erika"))
    inhalt[NONCE_LAENGE] ^= 1
    assert entschluessele_daten(DEK, "test/zweck", bytes(inhalt)) is None


def test_zu_kurz() -> None:
    assert entschluessele_daten(DEK, "test/zweck", bytes(NONCE_LAENGE + TAG_LAENGE - 1)) is None
