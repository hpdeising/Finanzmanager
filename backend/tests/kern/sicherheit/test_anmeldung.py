# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer, Anmeldung, Sperre und Sitzungen (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

Läuft als Laufzeitrolle gegen PostgreSQL; alles wird zurückgerollt. Alle Namen sind erfunden.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from argon2 import Type, extract_parameters, profiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import (
    HOECHSTDAUER,
    INAKTIV,
    SPERRDAUER,
    SPERRE_NACH,
    STANDARD_HASHER,
    Benutzer,
    BenutzerUngueltigError,
    PasswortUngueltigError,
    Sitzung,
    beende_alle_sitzungen,
    beende_sitzung,
    lege_benutzer_an,
    melde_an,
    pruefe_passwortregeln,
    pruefe_sitzung,
    starte_sitzung,
)
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT

T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEK = bytes(range(32))


def neuer_benutzer(session: Session, *, anmeldename: str = ANMELDENAME) -> Benutzer:
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    return lege_benutzer_an(
        session,
        haushalt_id=haushalt.id,
        anmeldename=anmeldename,
        passwort=PASSWORT,
        hasher=GUENSTIG,
    )


def anmelden(
    session: Session, passwort: str = PASSWORT, zeitpunkt: datetime = T0
) -> Benutzer | None:
    return melde_an(
        session, anmeldename=ANMELDENAME, passwort=passwort, hasher=GUENSTIG, zeitpunkt=zeitpunkt
    )


# --- Passwort ---------------------------------------------------------------------------------


def test_standard_hasher_nach_rfc_9106() -> None:
    """Zweite Empfehlung aus RFC 9106: Argon2id, 64 MiB, drei Durchläufe, vier Lanes."""
    parameter = extract_parameters(STANDARD_HASHER.hash("x" * 12))
    assert parameter == profiles.RFC_9106_LOW_MEMORY
    assert (parameter.type, parameter.memory_cost, parameter.time_cost, parameter.parallelism) == (
        Type.ID,
        65536,
        3,
        4,
    )


@pytest.mark.parametrize("passwort", ["x" * 11, "x" * 1025, ""])
def test_passwortregeln(passwort: str) -> None:
    with pytest.raises(PasswortUngueltigError) as fehler:
        pruefe_passwortregeln(passwort)
    assert passwort not in str(fehler.value) or not passwort


@pytest.mark.parametrize("passwort", ["x" * 12, "kurz aber 12", "ä" * 1024])
def test_passwort_ohne_regeln_zur_zusammensetzung(passwort: str) -> None:
    """NIST SP 800-63B: Länge zählt, Zusammensetzung nicht."""
    pruefe_passwortregeln(passwort)


# --- Benutzer ---------------------------------------------------------------------------------


def test_benutzer_mit_argon2id_hash(session: Session) -> None:
    benutzer = neuer_benutzer(session, anmeldename="  erika  ")
    assert benutzer.anmeldename == "erika"
    assert benutzer.passwort_hash.startswith("$argon2id$")
    assert PASSWORT not in benutzer.passwort_hash
    assert (benutzer.fehlversuche, benutzer.gesperrt_bis) == (0, None)


def test_anmeldename_ohne_unterschied_der_schreibweise_eindeutig(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    with pytest.raises(BenutzerUngueltigError, match="schon vergeben") as fehler:
        lege_benutzer_an(
            session,
            haushalt_id=benutzer.haushalt_id,
            anmeldename="ERIKA",
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
    assert "ERIKA" not in str(fehler.value)


@pytest.mark.parametrize(
    ("anmeldename", "meldung"),
    [("", "fehlt"), ("   ", "fehlt"), ("x" * 101, "100 Zeichen"), ("eri\nka", "Steuerzeichen")],
)
def test_ungueltiger_anmeldename(session: Session, anmeldename: str, meldung: str) -> None:
    with pytest.raises(BenutzerUngueltigError, match=meldung):
        neuer_benutzer(session, anmeldename=anmeldename)


def test_kurzes_passwort_wird_abgelehnt(session: Session) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel")
    with pytest.raises(PasswortUngueltigError, match="mindestens 12"):
        lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=ANMELDENAME,
            passwort="zu kurz",
            hasher=GUENSTIG,
        )


# --- Anmeldung und Sperre ---------------------------------------------------------------------


def test_anmeldung(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    assert anmelden(session) is benutzer
    assert (
        melde_an(session, anmeldename=" ERIKA ", passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0)
        is benutzer
    )


@pytest.mark.parametrize(
    ("anmeldename", "passwort"),
    [(ANMELDENAME, "falsches Passwort"), ("max", PASSWORT), ("", PASSWORT), ("x" * 200, PASSWORT)],
)
def test_fehlschlag(session: Session, anmeldename: str, passwort: str) -> None:
    neuer_benutzer(session)
    gefunden = melde_an(
        session, anmeldename=anmeldename, passwort=passwort, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert gefunden is None


def test_sperre_nach_fuenf_fehlversuchen(session: Session) -> None:
    """Nach fünf Fehlversuchen in Folge 15 Minuten gesperrt, auch für das richtige Passwort."""
    assert (5, timedelta(minutes=15)) == (SPERRE_NACH, SPERRDAUER)
    benutzer = neuer_benutzer(session)
    for versuch in range(1, SPERRE_NACH):
        assert anmelden(session, "falsch") is None
        assert (benutzer.fehlversuche, benutzer.gesperrt_bis) == (versuch, None)
    assert anmelden(session, "falsch") is None
    assert benutzer.gesperrt_bis == T0 + SPERRDAUER
    assert anmelden(session, zeitpunkt=T0 + SPERRDAUER - timedelta(seconds=1)) is None
    assert anmelden(session, "falsch", zeitpunkt=T0 + timedelta(minutes=1)) is None
    assert benutzer.fehlversuche == 0, "Versuche während der Sperre zählen nicht"
    assert anmelden(session, zeitpunkt=T0 + SPERRDAUER) is benutzer
    assert (benutzer.fehlversuche, benutzer.gesperrt_bis) == (0, None)


def test_erfolg_setzt_den_zaehler_zurueck(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    for _ in range(SPERRE_NACH - 1):
        anmelden(session, "falsch")
    assert anmelden(session) is benutzer
    assert benutzer.fehlversuche == 0
    for _ in range(SPERRE_NACH - 1):
        anmelden(session, "falsch")
    assert benutzer.gesperrt_bis is None


def test_neuer_hash_wenn_sich_die_parameter_aendern(session: Session) -> None:
    """Ein Hash mit alten Parametern wird bei der nächsten Anmeldung erneuert."""
    benutzer = neuer_benutzer(session)
    assert (
        melde_an(
            session,
            anmeldename=ANMELDENAME,
            passwort=PASSWORT,
            hasher=STANDARD_HASHER,
            zeitpunkt=T0,
        )
        is benutzer
    )
    assert extract_parameters(benutzer.passwort_hash) == profiles.RFC_9106_LOW_MEMORY


# --- Sitzungen --------------------------------------------------------------------------------


def test_nur_der_hash_des_tokens_wird_gespeichert(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    neu = starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0)
    assert len(neu.token) == len(neu.csrf_token) == 64
    assert neu.token != neu.csrf_token
    gespeichert = session.scalars(select(Sitzung)).one()
    assert gespeichert.token_hash != neu.token
    assert gespeichert.csrf_token == neu.csrf_token
    zeilen = session.execute(text("SELECT CAST(s AS text) FROM sitzung AS s")).scalars().all()
    assert all(neu.token not in zeile for zeile in zeilen)


def test_sitzung_endet_nach_inaktivitaet(session: Session) -> None:
    assert timedelta(minutes=30) == INAKTIV
    benutzer = neuer_benutzer(session)
    token = starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0).token
    spaeter = T0 + INAKTIV - timedelta(seconds=1)
    assert pruefe_sitzung(session, token=token, zeitpunkt=spaeter) is not None
    noch_spaeter = spaeter + INAKTIV - timedelta(seconds=1)
    assert pruefe_sitzung(session, token=token, zeitpunkt=noch_spaeter) is not None
    assert pruefe_sitzung(session, token=token, zeitpunkt=noch_spaeter + INAKTIV) is None


def test_sitzung_endet_spaetestens_nach_zwoelf_stunden(session: Session) -> None:
    assert timedelta(hours=12) == HOECHSTDAUER
    benutzer = neuer_benutzer(session)
    token = starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0).token
    zeitpunkt = T0
    while zeitpunkt < T0 + HOECHSTDAUER - timedelta(minutes=20):
        zeitpunkt += timedelta(minutes=20)
        assert pruefe_sitzung(session, token=token, zeitpunkt=zeitpunkt) is not None
    assert pruefe_sitzung(session, token=token, zeitpunkt=T0 + HOECHSTDAUER) is None


@pytest.mark.parametrize("token", ["", "abc", "g" * 64, "A" * 64, uuid.uuid4().hex * 2])
def test_unbekanntes_oder_ungueltiges_token(session: Session, token: str) -> None:
    benutzer = neuer_benutzer(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0)
    assert pruefe_sitzung(session, token=token, zeitpunkt=T0) is None


def test_abmelden(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    erste = starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0).token
    zweite = starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0).token
    beende_sitzung(session, token=erste)
    assert pruefe_sitzung(session, token=erste, zeitpunkt=T0) is None
    assert pruefe_sitzung(session, token=zweite, zeitpunkt=T0) is not None
    beende_alle_sitzungen(session, benutzer_id=benutzer.id)
    assert pruefe_sitzung(session, token=zweite, zeitpunkt=T0) is None


def test_abgelaufene_sitzungen_fallen_bei_neuer_anmeldung_weg(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, zeitpunkt=T0 + HOECHSTDAUER)
    assert len(session.scalars(select(Sitzung)).all()) == 1
