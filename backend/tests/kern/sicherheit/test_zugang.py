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
    Benutzerschluessel,
    DekUmschlag,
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
from app.kern.sicherheit.schluessel import (
    Art,
    dek_info,
    kdf_parameter,
    leite_ab,
    neuer_dek,
    neuer_wiederherstellungsschluessel,
    neues_salz,
    normalisiere_wiederherstellungsschluessel,
    oeffne,
    oeffne_dek_mit,
    umschliesse,
    zusatzdaten,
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
        session, benutzer_id=benutzer.id, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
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
    starte_sitzung(session, benutzer_id=benutzer.id, dek=dek, schluesselversion=1, zeitpunkt=T0)
    alter_hash = benutzer.passwort_hash
    aendere_passwort(
        session,
        benutzer=benutzer,
        passwort=PASSWORT,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0,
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
    benutzer, _, _ = mit_schluessel(session)
    with pytest.raises(PasswortUngueltigError):
        aendere_passwort(
            session,
            benutzer=benutzer,
            passwort=PASSWORT,
            neues_passwort="kurz",
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )


def test_passwort_vergessen(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    starte_sitzung(session, benutzer_id=benutzer.id, dek=dek, schluesselversion=1, zeitpunkt=T0)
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


# --- Schlüsselpaar je Benutzer und Umstellung bei der ersten Anmeldung (E-51, E-56) ---------------


def vor_m9a(session: Session) -> tuple[Benutzer, bytes, str]:
    """Benutzer mit Umschlägen wie vor M9a: Passwort und Wiederherstellung umschließen den DEK."""
    benutzer = neuer_benutzer(session)
    dek = neuer_dek()
    schluessel = neuer_wiederherstellungsschluessel()
    parameter = kdf_parameter(GUENSTIG)
    arten: tuple[tuple[Art, str | None], ...] = (
        ("passwort", PASSWORT),
        ("wiederherstellung", normalisiere_wiederherstellungsschluessel(schluessel)),
    )
    for art, geheimnis in arten:
        assert geheimnis is not None
        salz = neues_salz()
        session.add(
            SchluesselUmschlag(
                benutzer_id=benutzer.id,
                art=art,
                inhalt="dek",
                salz=salz,
                kdf_speicher=parameter.speicher,
                kdf_durchlaeufe=parameter.durchlaeufe,
                kdf_parallel=parameter.parallel,
                umschlag=umschliesse(
                    leite_ab(geheimnis, salz, parameter), dek, zusatzdaten(art, benutzer.id)
                ),
                umschlossen_am=T0 - timedelta(days=30),
                bestaetigt_am=T0 - timedelta(days=30) if art == "wiederherstellung" else None,
            )
        )
    session.flush()
    return benutzer, dek, schluessel


def privater_schluessel(session: Session, benutzer: Benutzer, passwort: str = PASSWORT) -> bytes:
    umschlag = session.get_one(SchluesselUmschlag, (benutzer.id, "passwort"))
    assert umschlag.inhalt == "privat"
    parameter = kdf_parameter(GUENSTIG)
    privat = oeffne(
        leite_ab(passwort, umschlag.salz, parameter),
        umschlag.umschlag,
        zusatzdaten("passwort", benutzer.id, "privat"),
    )
    assert privat is not None
    return privat


def test_einrichtung_mit_schluesselpaar(session: Session) -> None:
    """Passwort und Wiederherstellung umschließen den privaten Schlüssel, der DEK liegt per HPKE
    beim öffentlichen (E-51)."""
    benutzer, dek, _ = mit_schluessel(session)
    umschlaege = session.scalars(select(SchluesselUmschlag)).all()
    assert {u.inhalt for u in umschlaege} == {"privat"}
    oeffentlich = session.get_one(Benutzerschluessel, benutzer.id).oeffentlich
    assert len(oeffentlich) == 32
    zeile = session.get_one(DekUmschlag, (benutzer.id, 1))
    info = dek_info(benutzer.haushalt_id, benutzer.id, 1)
    assert oeffne_dek_mit(privater_schluessel(session, benutzer), zeile.umschlag, info) == dek
    # Die Zustellung ist an Haushalt, Benutzer und Version gebunden.
    privat = privater_schluessel(session, benutzer)
    assert (
        oeffne_dek_mit(privat, zeile.umschlag, dek_info(benutzer.haushalt_id, benutzer.id, 2))
        is None
    )


def test_zweiter_schluessel_im_haushalt_abgelehnt(session: Session) -> None:
    """Ein weiterer Benutzer bekommt den DEK nur zugestellt, nie einen eigenen (E-51)."""
    benutzer, _, _ = mit_schluessel(session)
    zweiter = lege_benutzer_an(
        session,
        haushalt_id=benutzer.haushalt_id,
        anmeldename="max",
        passwort=PASSWORT,
        hasher=GUENSTIG,
    )
    with pytest.raises(RuntimeError):
        lege_schluessel_an(
            session, benutzer=zweiter, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
        )


def test_erste_anmeldung_nach_dem_update_stellt_um(session: Session) -> None:
    benutzer, dek, alt = vor_m9a(session)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.dek == dek
    neu = zugang.wiederherstellungsschluessel
    assert neu is not None
    assert neu != alt
    # Die Oberfläche sagt dazu, dass der alte nur noch ältere Sicherungen öffnet (E-56).
    assert zugang.umgestellt
    umschlaege = {u.art: u for u in session.scalars(select(SchluesselUmschlag)).all()}
    assert {a: u.inhalt for a, u in umschlaege.items()} == {
        "passwort": "privat",
        "wiederherstellung": "privat",
    }
    # Der neue Schlüssel ist noch nicht bestätigt; der Hinweis folgt dem Ablauf aus E-42.
    assert not wiederherstellung_bestaetigt(session, benutzer.id)
    zeile = session.get_one(DekUmschlag, (benutzer.id, 1))
    info = dek_info(benutzer.haushalt_id, benutzer.id, 1)
    assert oeffne_dek_mit(privater_schluessel(session, benutzer), zeile.umschlag, info) == dek
    # Der DEK steht in keinem Passwort-Umschlag mehr.
    roh = session.execute(text("SELECT CAST(u AS text) FROM schluessel_umschlag AS u")).scalars()
    assert all(dek.hex() not in z for z in roh)


def test_nach_der_umstellung_gilt_nur_der_neue_wiederherstellungsschluessel(
    session: Session,
) -> None:
    benutzer, dek, alt = vor_m9a(session)
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.wiederherstellungsschluessel is not None
    assert not bestaetige_wiederherstellung(
        session, benutzer_id=benutzer.id, eingabe=alt, zeitpunkt=T0
    )
    assert zuruecksetzen(session, alt) is None
    ergebnis = zuruecksetzen(
        session, zugang.wiederherstellungsschluessel, zeitpunkt=T0 + timedelta(minutes=1)
    )
    assert ergebnis is not None
    assert ergebnis[1] == dek


def test_spaetere_anmeldung_oeffnet_ueber_das_schluesselpaar(session: Session) -> None:
    benutzer, dek, _ = vor_m9a(session)
    zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    wieder = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=ANDERER_HASHER, zeitpunkt=T0
    )
    assert (wieder.dek, wieder.wiederherstellungsschluessel, wieder.umgestellt) == (
        dek,
        None,
        False,
    )
    assert session.scalars(select(DekUmschlag)).all() == [
        session.get_one(DekUmschlag, (benutzer.id, 1))
    ]


def test_passwortwechsel_vor_der_umstellung(session: Session) -> None:
    """Eine Sitzung von vor dem Update kann das Passwort noch ändern; der Umschlag bleibt beim
    DEK, und die nächste Anmeldung stellt mit dem neuen Passwort um."""
    benutzer, dek, _ = vor_m9a(session)
    aendere_passwort(
        session,
        benutzer=benutzer,
        passwort=PASSWORT,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    assert session.get_one(SchluesselUmschlag, (benutzer.id, "passwort")).inhalt == "dek"
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=NEU, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.dek == dek
    assert zugang.wiederherstellungsschluessel is not None


def test_passwort_vergessen_vor_der_umstellung(session: Session) -> None:
    """Der alte Wiederherstellungsschlüssel setzt das Passwort, solange nicht umgestellt ist."""
    benutzer, dek, alt = vor_m9a(session)
    ergebnis = zuruecksetzen(session, alt)
    assert ergebnis is not None
    assert ergebnis[1] == dek
    assert session.get_one(SchluesselUmschlag, (benutzer.id, "passwort")).inhalt == "dek"
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=NEU, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert zugang.dek == dek
    assert zugang.wiederherstellungsschluessel is not None


def test_passwortwechsel_umschliesst_den_privaten_schluessel(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    privat = privater_schluessel(session, benutzer)
    aendere_passwort(
        session,
        benutzer=benutzer,
        passwort=PASSWORT,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    assert privater_schluessel(session, benutzer, NEU) == privat
    zugang = zugang_nach_anmeldung(
        session, benutzer=benutzer, passwort=NEU, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert (zugang.dek, zugang.wiederherstellungsschluessel) == (dek, None)
    ergebnis = zuruecksetzen(session, schluessel, neues_passwort="Pellkartoffeln-mit-Quark")
    assert ergebnis is not None
    assert ergebnis[1] == dek
