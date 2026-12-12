# SPDX-License-Identifier: AGPL-3.0-or-later
"""DEK und Wiederherstellungsschlüssel eines Benutzers (Fachkonzept 11.1, E-42).

Läuft als Laufzeitrolle gegen PostgreSQL; alles wird zurückgerollt. Alle Namen sind erfunden.
"""

from datetime import UTC, datetime, timedelta

import pytest
from argon2 import PasswordHasher, extract_parameters
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import (
    LOKALES_GERAET,
    SPERRDAUER,
    SPERRE_NACH,
    Benutzer,
    Geraet,
    Geraetekennung,
    GeraeteSperre,
    PasswortUngueltigError,
    SchluesselUmschlag,
    Sitzung,
    aendere_passwort,
    bestaetige_wiederherstellung,
    erneuere_wiederherstellungsschluessel,
    lege_benutzer_an,
    lege_schluessel_an,
    pruefe_passwort,
    setze_passwort_zurueck,
    starte_sitzung,
    wiederherstellung_bestaetigt,
    zugang_nach_anmeldung,
)
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT

T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NEU = "Bratkartoffeln-mit-Ei"
# Andere, ebenfalls billige Parameter: als hätte die Anwendung die Parameter erhöht.
ANDERER_HASHER = PasswordHasher(time_cost=2, memory_cost=16, parallelism=1)
# Adressen aus dem Bereich für Dokumentation (RFC 5737).
KENNUNG = Geraetekennung(bytes(32))
TABLET = KENNUNG.geraet("192.0.2.10")
HANDY = KENNUNG.geraet("192.0.2.11")


def sperre(session: Session, benutzer: Benutzer, geraet: Geraet) -> tuple[int, datetime | None]:
    """Fehlversuche in Folge und Sperre des Benutzers auf dem Gerät; ohne Zeile (0, None)."""
    session.flush()
    zeile = session.get(GeraeteSperre, (benutzer.id, geraet.kennung), populate_existing=True)
    return (0, None) if zeile is None else (zeile.fehlversuche, zeile.gesperrt_bis)


def neuer_benutzer(session: Session) -> Benutzer:
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    return lege_benutzer_an(
        session,
        haushalt_id=haushalt.id,
        anmeldename=ANMELDENAME,
        passwort=PASSWORT,
        hasher=GUENSTIG,
    )


def mit_schluessel(session: Session) -> tuple[Benutzer, bytes, str]:
    benutzer = neuer_benutzer(session)
    zugang = lege_schluessel_an(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.wiederherstellungsschluessel is not None
    return benutzer, zugang.dek, zugang.wiederherstellungsschluessel


def zuruecksetzen(
    session: Session,
    schluessel: str,
    *,
    zeitpunkt: datetime = T0,
    neues_passwort: str = NEU,
    geraet: Geraet = TABLET,
) -> tuple[Benutzer, bytes] | None:
    ergebnis = setze_passwort_zurueck(
        session,
        anmeldename=ANMELDENAME,
        wiederherstellungsschluessel=schluessel,
        neues_passwort=neues_passwort,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    return None if ergebnis is None else (ergebnis[0], ergebnis[1].dek)


def test_schluessel_der_einrichtung(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    umschlaege = session.scalars(select(SchluesselUmschlag)).all()
    assert sorted(u.art for u in umschlaege) == ["passwort", "wiederherstellung"]
    assert all(u.benutzer_id == benutzer.id for u in umschlaege)
    assert len({u.salz for u in umschlaege}) == 2
    assert not wiederherstellung_bestaetigt(session, benutzer.id)
    # Weder der DEK noch der Wiederherstellungsschlüssel stehen irgendwo im Klartext.
    roh = session.execute(text("SELECT CAST(u AS text) FROM schluessel_umschlag AS u")).scalars()
    for zeile in roh:
        assert dek.hex() not in zeile
        assert schluessel.replace("-", "") not in zeile


def test_anmeldung_oeffnet_den_dek(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.dek == dek
    assert zugang.wiederherstellungsschluessel is None


def test_benutzer_ohne_schluessel_bekommt_ihn_bei_der_anmeldung(session: Session) -> None:
    """Benutzer aus Migration 0006 haben noch keinen DEK (Entscheidung vom 08.12.2026)."""
    benutzer = neuer_benutzer(session)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.wiederherstellungsschluessel is not None
    wieder = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert (wieder.dek, wieder.wiederherstellungsschluessel) == (zugang.dek, None)


def test_neue_parameter_umschliessen_neu(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=ANDERER_HASHER, zeitpunkt=T0
    )
    assert zugang.dek == dek
    umschlag = session.get_one(SchluesselUmschlag, (benutzer.id, "passwort"))
    assert (umschlag.kdf_speicher, umschlag.kdf_durchlaeufe) == (16, 2)


def test_umschlag_laesst_sich_nicht_umlegen(session: Session) -> None:
    """Die Zusatzdaten nennen die Art: Der Passwort-Umschlag taugt nicht als Wiederherstellung."""
    benutzer, _, schluessel = mit_schluessel(session)
    passwort = session.get_one(SchluesselUmschlag, (benutzer.id, "passwort"))
    wiederherstellung = session.get_one(SchluesselUmschlag, (benutzer.id, "wiederherstellung"))
    wiederherstellung.umschlag = passwort.umschlag
    wiederherstellung.salz = passwort.salz
    session.flush()
    assert zuruecksetzen(session, PASSWORT) is None
    assert zuruecksetzen(session, schluessel) is None


def test_bestaetigung_durch_erneute_eingabe(session: Session) -> None:
    benutzer, _, schluessel = mit_schluessel(session)
    falsch = "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA"
    assert not bestaetige_wiederherstellung(
        session, benutzer_id=benutzer.id, eingabe=falsch, zeitpunkt=T0
    )
    assert not bestaetige_wiederherstellung(
        session, benutzer_id=benutzer.id, eingabe="kein Schlüssel", zeitpunkt=T0
    )
    assert not wiederherstellung_bestaetigt(session, benutzer.id)
    eingabe = schluessel.lower().replace("-", " ")
    assert bestaetige_wiederherstellung(
        session, benutzer_id=benutzer.id, eingabe=eingabe, zeitpunkt=T0
    )
    assert wiederherstellung_bestaetigt(session, benutzer.id)


def test_neuer_wiederherstellungsschluessel_ersetzt_den_alten(session: Session) -> None:
    benutzer, dek, alt = mit_schluessel(session)
    bestaetige_wiederherstellung(session, benutzer_id=benutzer.id, eingabe=alt, zeitpunkt=T0)
    neu = erneuere_wiederherstellungsschluessel(
        session, benutzer_id=benutzer.id, dek=dek, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert neu != alt
    assert not wiederherstellung_bestaetigt(session, benutzer.id)
    assert not bestaetige_wiederherstellung(
        session, benutzer_id=benutzer.id, eingabe=alt, zeitpunkt=T0
    )
    assert zuruecksetzen(session, alt) is None
    ergebnis = zuruecksetzen(session, neu)
    assert ergebnis is not None
    assert ergebnis[1] == dek


def test_passwortwechsel_umschliesst_nur_neu(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=dek, zeitpunkt=T0)
    alter_hash = benutzer.passwort_hash
    aendere_passwort(
        session, benutzer=benutzer, neues_passwort=NEU, dek=dek, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert benutzer.passwort_hash != alter_hash
    assert session.scalars(select(Sitzung)).all() == []
    assert (
        zugang_nach_anmeldung(
            session, benutzer=benutzer, passwort=NEU, hasher=GUENSTIG, zeitpunkt=T0
        ).dek
        == dek
    )
    with pytest.raises(RuntimeError):
        zugang_nach_anmeldung(
            session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
        )


def test_passwortwechsel_prueft_die_regeln(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    with pytest.raises(PasswortUngueltigError):
        aendere_passwort(
            session,
            benutzer=benutzer,
            neues_passwort="kurz",
            dek=dek,
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )


def test_passwort_vergessen(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=dek, zeitpunkt=T0)
    ergebnis = zuruecksetzen(session, schluessel.lower())
    assert ergebnis == (benutzer, dek)
    assert session.scalars(select(Sitzung)).all() == []
    assert wiederherstellung_bestaetigt(session, benutzer.id)
    assert GUENSTIG.verify(benutzer.passwort_hash, NEU)
    assert extract_parameters(benutzer.passwort_hash).type.name == "ID"


@pytest.mark.parametrize("schluessel", ["AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA", "", "x"])
def test_falscher_wiederherstellungsschluessel_zaehlt(session: Session, schluessel: str) -> None:
    benutzer, _, _ = mit_schluessel(session)
    assert zuruecksetzen(session, schluessel) is None
    assert sperre(session, benutzer, TABLET) == (1, None)
    assert GUENSTIG.verify(benutzer.passwort_hash, PASSWORT)


def test_sperre_gilt_auch_fuer_die_wiederherstellung(session: Session) -> None:
    """E-42: Die Sperre je Gerät gilt auch für diesen Weg (Fachkonzept 11.1)."""
    benutzer, dek, schluessel = mit_schluessel(session)
    for _ in range(SPERRE_NACH):
        assert zuruecksetzen(session, "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA") is None
    assert sperre(session, benutzer, TABLET) == (0, T0 + SPERRDAUER)
    assert zuruecksetzen(session, schluessel) is None
    assert zuruecksetzen(session, schluessel, zeitpunkt=T0 + SPERRDAUER) == (benutzer, dek)


def test_sperre_der_wiederherstellung_nur_fuer_dieses_geraet(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    for _ in range(SPERRE_NACH):
        zuruecksetzen(session, "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA")
    assert zuruecksetzen(session, schluessel, geraet=HANDY) == (benutzer, dek)


def test_unbekannter_name(session: Session) -> None:
    _, _, schluessel = mit_schluessel(session)
    ergebnis = setze_passwort_zurueck(
        session,
        anmeldename="max",
        wiederherstellungsschluessel=schluessel,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0,
        geraet=TABLET,
    )
    assert ergebnis is None


def test_neues_passwort_wird_vor_dem_versuch_geprueft(session: Session) -> None:
    benutzer, _, schluessel = mit_schluessel(session)
    with pytest.raises(PasswortUngueltigError):
        zuruecksetzen(session, schluessel, neues_passwort="kurz")
    assert sperre(session, benutzer, TABLET) == (0, None)


def pruefen(
    session: Session,
    benutzer: Benutzer,
    passwort: str,
    zeitpunkt: datetime = T0,
    geraet: Geraet = LOKALES_GERAET,
) -> Benutzer | None:
    return pruefe_passwort(
        session,
        benutzer_id=benutzer.id,
        passwort=passwort,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )


def test_passwort_erneut_pruefen_mit_sperre(session: Session) -> None:
    benutzer, _, _ = mit_schluessel(session)
    for versuch in range(1, SPERRE_NACH):
        assert pruefen(session, benutzer, "falsch") is None
        assert sperre(session, benutzer, LOKALES_GERAET) == (versuch, None)
    pruefen(session, benutzer, "falsch")
    assert sperre(session, benutzer, LOKALES_GERAET) == (0, T0 + SPERRDAUER)
    assert pruefen(session, benutzer, PASSWORT, T0 + timedelta(minutes=1)) is None
    assert pruefen(session, benutzer, PASSWORT, T0 + timedelta(minutes=1), TABLET) is benutzer
    assert pruefen(session, benutzer, PASSWORT, T0 + SPERRDAUER) is benutzer
