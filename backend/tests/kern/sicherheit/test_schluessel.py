# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bausteine des Schlüsselmodells ohne Datenbank (Fachkonzept 11.1, E-42)."""

import re
import uuid

import pytest
from argon2 import Type
from argon2.low_level import hash_secret_raw

from app.kern.sicherheit import STANDARD_HASHER
from app.kern.sicherheit.schluessel import (
    DEK_LAENGE,
    UMSCHLAG_LAENGE,
    KdfParameter,
    kdf_parameter,
    leite_ab,
    neuer_dek,
    neuer_wiederherstellungsschluessel,
    neues_salz,
    normalisiere_wiederherstellungsschluessel,
    oeffne,
    oeffne_aus_sitzung,
    umschliesse,
    umschliesse_fuer_sitzung,
    zusatzdaten,
)
from tests.anmeldung import GUENSTIG

BILLIG = kdf_parameter(GUENSTIG)
BENUTZER = uuid.UUID("00000000-0000-4000-8000-000000000001")
FORMAT = re.compile(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){7}")


def test_kdf_parameter_wie_der_passwort_hash() -> None:
    """RFC 9106, zweite Empfehlung: 64 MiB, drei Durchläufe, vier Lanes."""
    assert kdf_parameter(STANDARD_HASHER) == KdfParameter(speicher=65536, durchlaeufe=3, parallel=4)


def test_dek_hat_256_bit_und_ist_zufaellig() -> None:
    assert len(neuer_dek()) == DEK_LAENGE == 32
    assert neuer_dek() != neuer_dek()


def test_ableitung_ist_argon2id() -> None:
    salz = neues_salz()
    erwartet = hash_secret_raw(
        secret=b"Kartoffelsalat-42",
        salt=salz,
        time_cost=BILLIG.durchlaeufe,
        memory_cost=BILLIG.speicher,
        parallelism=BILLIG.parallel,
        hash_len=32,
        type=Type.ID,
    )
    assert leite_ab("Kartoffelsalat-42", salz, BILLIG) == erwartet
    assert leite_ab("Kartoffelsalat-42", neues_salz(), BILLIG) != erwartet
    assert leite_ab("Kartoffelsalat-43", salz, BILLIG) != erwartet


def test_umschlag_oeffnet_nur_mit_schluessel_und_zusatzdaten() -> None:
    dek = neuer_dek()
    schluessel = leite_ab("Kartoffelsalat-42", neues_salz(), BILLIG)
    zusatz = zusatzdaten("passwort", BENUTZER)
    umschlag = umschliesse(schluessel, dek, zusatz)
    assert len(umschlag) == UMSCHLAG_LAENGE == 60
    assert dek not in umschlag
    assert oeffne(schluessel, umschlag, zusatz) == dek
    assert oeffne(neuer_dek(), umschlag, zusatz) is None
    assert oeffne(schluessel, umschlag, zusatzdaten("wiederherstellung", BENUTZER)) is None
    assert oeffne(schluessel, umschlag, zusatzdaten("passwort", uuid.uuid4())) is None
    verfaelscht = bytes([umschlag[0] ^ 1]) + umschlag[1:]
    assert oeffne(schluessel, verfaelscht, zusatz) is None
    assert oeffne(schluessel, umschlag[:-1], zusatz) is None


def test_jeder_umschlag_hat_eine_eigene_nonce() -> None:
    dek = neuer_dek()
    schluessel = neuer_dek()
    zusatz = zusatzdaten("passwort", BENUTZER)
    assert umschliesse(schluessel, dek, zusatz)[:12] != umschliesse(schluessel, dek, zusatz)[:12]


def test_wiederherstellungsschluessel_format() -> None:
    schluessel = {neuer_wiederherstellungsschluessel() for _ in range(20)}
    assert len(schluessel) == 20
    assert all(FORMAT.fullmatch(s) for s in schluessel)


@pytest.mark.parametrize(
    ("eingabe", "erwartet"),
    [
        ("ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567", "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"),
        (" abcd efgh ijkl mnop qrst uvwx yz23 4567 ", "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"),
        ("0BCD-EFGH-1JKL-MNOP-QRST-UVWX-YZ23-4567", "OBCDEFGHIJKLMNOPQRSTUVWXYZ234567"),
        ("8BCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567", "BBCDEFGHIJKLMNOPQRSTUVWXYZ234567"),
        ("ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-456", None),
        ("ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-45679", None),
        ("ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4569", None),
        ("", None),
    ],
)
def test_eingabe_des_wiederherstellungsschluessels(eingabe: str, erwartet: str | None) -> None:
    assert normalisiere_wiederherstellungsschluessel(eingabe) == erwartet


def test_sitzung_oeffnet_den_dek_nur_mit_ihrem_token() -> None:
    dek = neuer_dek()
    token, anderes = "a" * 64, "b" * 64
    umschlag = umschliesse_fuer_sitzung(token, "c" * 64, dek)
    assert dek not in umschlag
    assert oeffne_aus_sitzung(token, "c" * 64, umschlag) == dek
    assert oeffne_aus_sitzung(anderes, "c" * 64, umschlag) is None
    assert oeffne_aus_sitzung(token, "d" * 64, umschlag) is None
