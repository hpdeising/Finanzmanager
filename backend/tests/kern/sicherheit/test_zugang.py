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
    SPERRDAUER,
    SPERRE_NACH,
    Benutzer,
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
    session: Session, schluessel: str, *, zeitpunkt: datetime = T0, neues_passwort: str = NEU
) -> tuple[Benutzer, bytes] | None:
    ergebnis = setze_passwort_zurueck(
        session,
        anmeldename=ANMELDENAME,
        wiederherstellungsschluessel=schluessel,
        neues_passwort=neues_passwort,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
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
    assert benutzer.fehlversuche == 1
    assert GUENSTIG.verify(benutzer.passwort_hash, PASSWORT)


def test_sperre_gilt_auch_fuer_die_wiederherstellung(session: Session) -> None:
    """Entscheidung vom 08.12.2026: Die Sperre nach Fehlversuchen gilt auch für diesen Weg."""
    benutzer, dek, schluessel = mit_schluessel(session)
    for _ in range(SPERRE_NACH):
        assert zuruecksetzen(session, "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA") is None
    assert benutzer.gesperrt_bis == T0 + SPERRDAUER
    assert zuruecksetzen(session, schluessel) is None
    assert zuruecksetzen(session, schluessel, zeitpunkt=T0 + SPERRDAUER) == (benutzer, dek)


def test_unbekannter_name(session: Session) -> None:
    _, _, schluessel = mit_schluessel(session)
    ergebnis = setze_passwort_zurueck(
        session,
        anmeldename="max",
        wiederherstellungsschluessel=schluessel,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    assert ergebnis is None


def test_neues_passwort_wird_vor_dem_versuch_geprueft(session: Session) -> None:
    benutzer, _, schluessel = mit_schluessel(session)
    with pytest.raises(PasswortUngueltigError):
        zuruecksetzen(session, schluessel, neues_passwort="kurz")
    assert benutzer.fehlversuche == 0


def test_passwort_erneut_pruefen_mit_sperre(session: Session) -> None:
    benutzer, _, _ = mit_schluessel(session)
    for versuch in range(1, SPERRE_NACH):
        assert (
            pruefe_passwort(
                session, benutzer_id=benutzer.id, passwort="falsch", hasher=GUENSTIG, zeitpunkt=T0
            )
            is None
        )
        assert benutzer.fehlversuche == versuch
    pruefe_passwort(
        session, benutzer_id=benutzer.id, passwort="falsch", hasher=GUENSTIG, zeitpunkt=T0
    )
    assert benutzer.gesperrt_bis == T0 + SPERRDAUER
    spaeter = T0 + timedelta(minutes=1)
    assert (
        pruefe_passwort(
            session, benutzer_id=benutzer.id, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=spaeter
        )
        is None
    )
    assert (
        pruefe_passwort(
            session,
            benutzer_id=benutzer.id,
            passwort=PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0 + SPERRDAUER,
        )
        is benutzer
    )
