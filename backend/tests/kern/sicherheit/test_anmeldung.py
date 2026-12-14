# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer, Anmeldung, Sperre und Sitzungen (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

Sperre je Gerät nach der Entscheidung vom 11.12.2026. Adressen aus den Bereichen für
Dokumentation (RFC 5737, RFC 3849).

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
    HEIMNETZ_FENSTER,
    HEIMNETZ_GRENZE,
    HOECHSTDAUER,
    INAKTIV,
    LOKALES_GERAET,
    SPERRDAUER,
    SPERRE_NACH,
    STANDARD_HASHER,
    Benutzer,
    BenutzerUngueltigError,
    Fehlversuch,
    Geraet,
    Geraetekennung,
    GeraeteSperre,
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
KENNUNG = Geraetekennung(bytes(32))
TABLET = KENNUNG.geraet("192.0.2.10")
HANDY = KENNUNG.geraet("192.0.2.11")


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
    session: Session,
    passwort: str = PASSWORT,
    zeitpunkt: datetime = T0,
    geraet: Geraet = LOKALES_GERAET,
) -> Benutzer | None:
    return melde_an(
        session,
        anmeldename=ANMELDENAME,
        passwort=passwort,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )


def sperre(session: Session, benutzer: Benutzer, geraet: Geraet) -> tuple[int, datetime | None]:
    """Fehlversuche in Folge und Sperre des Benutzers auf dem Gerät; ohne Zeile (0, None)."""
    session.flush()
    zeile = session.get(GeraeteSperre, (benutzer.id, geraet.kennung), populate_existing=True)
    return (0, None) if zeile is None else (zeile.fehlversuche, zeile.gesperrt_bis)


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
    assert benutzer.heimnetz_gesperrt_bis is None
    assert sperre(session, benutzer, LOKALES_GERAET) == (0, None)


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
        melde_an(
            session,
            anmeldename=" ERIKA ",
            passwort=PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0,
            geraet=LOKALES_GERAET,
        )
        is benutzer
    )


@pytest.mark.parametrize(
    ("anmeldename", "passwort"),
    [(ANMELDENAME, "falsches Passwort"), ("max", PASSWORT), ("", PASSWORT), ("x" * 200, PASSWORT)],
)
def test_fehlschlag(session: Session, anmeldename: str, passwort: str) -> None:
    neuer_benutzer(session)
    gefunden = melde_an(
        session,
        anmeldename=anmeldename,
        passwort=passwort,
        hasher=GUENSTIG,
        zeitpunkt=T0,
        geraet=TABLET,
    )
    assert gefunden is None


def test_unbekannter_name_zaehlt_nirgends(session: Session) -> None:
    neuer_benutzer(session)
    for _ in range(SPERRE_NACH):
        melde_an(
            session,
            anmeldename="max",
            passwort=PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0,
            geraet=TABLET,
        )
    session.flush()
    assert session.scalars(select(GeraeteSperre)).all() == []
    assert session.scalars(select(Fehlversuch)).all() == []


@pytest.mark.parametrize("geraet", [LOKALES_GERAET, TABLET], ids=["lokal", "heimnetz"])
def test_sperre_nach_fuenf_fehlversuchen(session: Session, geraet: Geraet) -> None:
    """Nach fünf Fehlversuchen in Folge von einem Gerät ist es 15 Minuten gesperrt, auch für das
    richtige Passwort; Versuche während der Sperre zählen nicht."""
    assert (5, timedelta(minutes=15)) == (SPERRE_NACH, SPERRDAUER)
    benutzer = neuer_benutzer(session)
    for versuch in range(1, SPERRE_NACH):
        assert anmelden(session, "falsch", geraet=geraet) is None
        assert sperre(session, benutzer, geraet) == (versuch, None)
    assert anmelden(session, "falsch", geraet=geraet) is None
    assert sperre(session, benutzer, geraet) == (0, T0 + SPERRDAUER)
    spaeter = T0 + SPERRDAUER - timedelta(seconds=1)
    assert anmelden(session, zeitpunkt=spaeter, geraet=geraet) is None
    assert anmelden(session, "falsch", zeitpunkt=T0 + timedelta(minutes=1), geraet=geraet) is None
    assert sperre(session, benutzer, geraet) == (0, T0 + SPERRDAUER)
    assert anmelden(session, zeitpunkt=T0 + SPERRDAUER, geraet=geraet) is benutzer
    assert sperre(session, benutzer, geraet) == (0, None)


def test_sperre_trifft_nur_dieses_geraet(session: Session) -> None:
    """Ein Gerät im Heimnetz sperrt mit fünf falschen Passwörtern weder andere Geräte im
    Heimnetz noch den Rechner der Installation."""
    benutzer = neuer_benutzer(session)
    for _ in range(SPERRE_NACH):
        anmelden(session, "falsch", geraet=TABLET)
    assert anmelden(session, geraet=TABLET) is None
    assert anmelden(session, geraet=HANDY) is benutzer
    assert anmelden(session, geraet=LOKALES_GERAET) is benutzer
    assert sperre(session, benutzer, TABLET) == (0, T0 + SPERRDAUER)
    assert benutzer.heimnetz_gesperrt_bis is None


def test_zaehler_je_geraet(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    for _ in range(SPERRE_NACH - 1):
        anmelden(session, "falsch", geraet=TABLET)
        anmelden(session, "falsch", geraet=HANDY)
        anmelden(session, "falsch", geraet=LOKALES_GERAET)
    for geraet in (TABLET, HANDY, LOKALES_GERAET):
        assert sperre(session, benutzer, geraet) == (SPERRE_NACH - 1, None)
        assert anmelden(session, geraet=geraet) is benutzer


def test_erfolg_setzt_den_zaehler_zurueck(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    for _ in range(SPERRE_NACH - 1):
        anmelden(session, "falsch", geraet=TABLET)
    anmelden(session, "falsch", geraet=HANDY)
    assert anmelden(session, geraet=TABLET) is benutzer
    assert sperre(session, benutzer, TABLET) == (0, None)
    assert sperre(session, benutzer, HANDY) == (1, None), "nur der Zähler dieses Geräts"
    for _ in range(SPERRE_NACH - 1):
        anmelden(session, "falsch", geraet=TABLET)
    assert sperre(session, benutzer, TABLET) == (SPERRE_NACH - 1, None)


def _geraete(anzahl: int) -> list[Geraet]:
    return [KENNUNG.geraet(f"198.51.100.{nummer}") for nummer in range(1, anzahl + 1)]


def _fehlversuche_im_heimnetz(session: Session, anzahl: int, zeitpunkt: datetime = T0) -> None:
    """``anzahl`` Fehlversuche, verteilt auf Geräte mit je höchstens vier (keine Gerätesperre)."""
    je_geraet = SPERRE_NACH - 1
    geraete = _geraete(-(-anzahl // je_geraet))
    for nummer in range(anzahl):
        assert anmelden(session, "falsch", zeitpunkt, geraete[nummer // je_geraet]) is None


def test_heimnetz_gesperrt_nach_mehr_als_50_fehlversuchen(session: Session) -> None:
    """Mehr als 50 Fehlversuche in 15 Minuten sperren alle Geräte im Heimnetz 15 Minuten, auch
    für das richtige Passwort; der Rechner der Installation bleibt ausgenommen."""
    assert (50, timedelta(minutes=15)) == (HEIMNETZ_GRENZE, HEIMNETZ_FENSTER)
    benutzer = neuer_benutzer(session)
    _fehlversuche_im_heimnetz(session, HEIMNETZ_GRENZE)
    assert benutzer.heimnetz_gesperrt_bis is None
    neues_geraet = KENNUNG.geraet("2001:db8:1:2::7")
    assert anmelden(session, "falsch", geraet=neues_geraet) is None
    assert benutzer.heimnetz_gesperrt_bis == T0 + SPERRDAUER
    for geraet in (neues_geraet, TABLET, HANDY, *_geraete(3)):
        assert anmelden(session, zeitpunkt=T0 + timedelta(minutes=1), geraet=geraet) is None
    # Versuche während der Sperre zählen nicht.
    assert sperre(session, benutzer, TABLET) == (0, None)
    assert anmelden(session, zeitpunkt=T0 + timedelta(minutes=1)) is benutzer
    assert anmelden(session, zeitpunkt=T0 + SPERRDAUER, geraet=TABLET) is benutzer


def test_fehlversuche_vor_dem_fenster_zaehlen_nicht(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    _fehlversuche_im_heimnetz(session, HEIMNETZ_GRENZE)
    spaeter = T0 + HEIMNETZ_FENSTER
    assert anmelden(session, "falsch", spaeter, KENNUNG.geraet("2001:db8:9::1")) is None
    assert benutzer.heimnetz_gesperrt_bis is None
    session.flush()
    zeitpunkte = session.scalars(select(Fehlversuch.zeitpunkt)).all()
    assert zeitpunkte == [spaeter], "ältere als 15 Minuten löscht die Anwendung"


def test_fehlversuche_am_rechner_zaehlen_fuer_das_heimnetz(session: Session) -> None:
    """Gezählt wird je Benutzer, auch am Rechner der Installation; gesperrt nur das Heimnetz."""
    benutzer = neuer_benutzer(session)
    _fehlversuche_im_heimnetz(session, HEIMNETZ_GRENZE - 1)
    assert anmelden(session, "falsch") is None
    assert benutzer.heimnetz_gesperrt_bis is None
    assert anmelden(session, "falsch") is None
    assert benutzer.heimnetz_gesperrt_bis == T0 + SPERRDAUER
    assert anmelden(session) is benutzer


def test_abgelaufene_sperren_werden_geloescht(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    for _ in range(SPERRE_NACH):
        anmelden(session, "falsch", geraet=TABLET)
    assert anmelden(session, zeitpunkt=T0 + SPERRDAUER, geraet=HANDY) is benutzer
    session.flush()
    assert session.scalars(select(GeraeteSperre)).all() == []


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
            geraet=LOKALES_GERAET,
        )
        is benutzer
    )
    assert extract_parameters(benutzer.passwort_hash) == profiles.RFC_9106_LOW_MEMORY


# --- Sitzungen --------------------------------------------------------------------------------


def test_nur_der_hash_des_tokens_wird_gespeichert(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    neu = starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0
    )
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
    token = starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0
    ).token
    spaeter = T0 + INAKTIV - timedelta(seconds=1)
    assert pruefe_sitzung(session, token=token, zeitpunkt=spaeter) is not None
    noch_spaeter = spaeter + INAKTIV - timedelta(seconds=1)
    assert pruefe_sitzung(session, token=token, zeitpunkt=noch_spaeter) is not None
    assert pruefe_sitzung(session, token=token, zeitpunkt=noch_spaeter + INAKTIV) is None


def test_sitzung_endet_spaetestens_nach_zwoelf_stunden(session: Session) -> None:
    assert timedelta(hours=12) == HOECHSTDAUER
    benutzer = neuer_benutzer(session)
    token = starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0
    ).token
    zeitpunkt = T0
    while zeitpunkt < T0 + HOECHSTDAUER - timedelta(minutes=20):
        zeitpunkt += timedelta(minutes=20)
        assert pruefe_sitzung(session, token=token, zeitpunkt=zeitpunkt) is not None
    assert pruefe_sitzung(session, token=token, zeitpunkt=T0 + HOECHSTDAUER) is None


@pytest.mark.parametrize("token", ["", "abc", "g" * 64, "A" * 64, uuid.uuid4().hex * 2])
def test_unbekanntes_oder_ungueltiges_token(session: Session, token: str) -> None:
    benutzer = neuer_benutzer(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0)
    assert pruefe_sitzung(session, token=token, zeitpunkt=T0) is None


def test_abmelden(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    erste = starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0
    ).token
    zweite = starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0
    ).token
    beende_sitzung(session, token=erste)
    assert pruefe_sitzung(session, token=erste, zeitpunkt=T0) is None
    assert pruefe_sitzung(session, token=zweite, zeitpunkt=T0) is not None
    beende_alle_sitzungen(session, benutzer_id=benutzer.id)
    assert pruefe_sitzung(session, token=zweite, zeitpunkt=T0) is None


def test_abgelaufene_sitzungen_fallen_bei_neuer_anmeldung_weg(session: Session) -> None:
    benutzer = neuer_benutzer(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0)
    starte_sitzung(
        session, benutzer_id=benutzer.id, dek=DEK, schluesselversion=1, zeitpunkt=T0 + HOECHSTDAUER
    )
    assert len(session.scalars(select(Sitzung)).all()) == 1
