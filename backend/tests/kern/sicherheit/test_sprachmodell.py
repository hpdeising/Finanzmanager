# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zugang eines Sprachmodells: freischalten, öffnen, widerrufen (Fachkonzept 11.1; M9c, E-64).

Läuft als Laufzeitrolle gegen PostgreSQL; alles wird zurückgerollt. Alle Namen sind erfunden.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.sicherheit import (
    Benutzer,
    SchluesselUmschlag,
    SprachmodellZugang,
    aendere_passwort,
)
from app.kern.sicherheit.schluessel import (
    leite_aus_zugangstoken_ab,
    neues_zugangstoken,
    normalisiere_zugangstoken,
    oeffne,
    zugangstoken_hash,
    zusatzdaten,
)
from app.kern.sicherheit.sprachmodell import (
    freigeschaltet_seit,
    oeffne_zugang,
    schalte_frei,
    widerrufe,
)
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.kern.sicherheit.test_zugang import (
    NEU,
    T0,
    mit_schluessel,
    privater_schluessel,
    vor_m9a,
    zuruecksetzen,
)


def freischalten(session: Session, benutzer: Benutzer) -> str:
    handle_als(session, benutzer.id)
    return schalte_frei(session, benutzer=benutzer, passwort=PASSWORT, zeitpunkt=T0).zugangstoken


# --- Token ---------------------------------------------------------------------------------------


def test_token_hat_256_bit_in_vierergruppen() -> None:
    token = neues_zugangstoken()
    gruppen = token.split("-")
    assert [len(g) for g in gruppen] == [4] * 13
    kanonisch = normalisiere_zugangstoken(token)
    assert kanonisch is not None
    assert kanonisch == token.replace("-", "")
    assert len(kanonisch) == 52  # 256 Bit in Base32, ohne Auffüllung
    assert neues_zugangstoken() != token


def test_token_eingabe_verzeiht_schreibweisen() -> None:
    token = neues_zugangstoken()
    kanonisch = normalisiere_zugangstoken(token)
    assert normalisiere_zugangstoken(f"  {token.lower()} ") == kanonisch
    assert normalisiere_zugangstoken(token.replace("-", " ")) == kanonisch


@pytest.mark.parametrize("eingabe", ["", "x", "A" * 51, "A" * 53, "Ä" * 52])
def test_token_im_falschen_format(eingabe: str) -> None:
    assert normalisiere_zugangstoken(eingabe) is None


# --- Freischalten und öffnen ---------------------------------------------------------------------


def test_token_oeffnet_den_dek(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    zugang = oeffne_zugang(session, token)
    assert zugang is not None
    assert (zugang.benutzer_id, zugang.haushalt_id, zugang.dek, zugang.schluesselversion) == (
        benutzer.id,
        benutzer.haushalt_id,
        dek,
        1,
    )
    assert freigeschaltet_seit(session, benutzer.id) == T0


def test_nur_der_hash_wird_gespeichert(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    kanonisch = normalisiere_zugangstoken(token)
    assert kanonisch is not None
    zeile = session.get_one(SprachmodellZugang, benutzer.id)
    assert zeile.token_hash == zugangstoken_hash(kanonisch)
    roh = session.execute(
        text(
            "SELECT CAST(z AS text) FROM sprachmodell_zugang AS z"
            " UNION ALL SELECT CAST(u AS text) FROM schluessel_umschlag AS u"
        )
    ).scalars()
    for wert in roh:
        assert kanonisch not in wert
        assert token not in wert
        assert dek.hex() not in wert


def test_umschlag_umschliesst_den_privaten_schluessel(session: Session) -> None:
    benutzer, _, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    kanonisch = normalisiere_zugangstoken(token)
    assert kanonisch is not None
    umschlag = session.get_one(SchluesselUmschlag, (benutzer.id, "sprachmodell"))
    assert (umschlag.inhalt, umschlag.kdf_speicher) == ("privat", None)
    schluessel = leite_aus_zugangstoken_ab(kanonisch, umschlag.salz)
    assert oeffne(
        schluessel, umschlag.umschlag, zusatzdaten("sprachmodell", benutzer.id, "privat")
    ) == privater_schluessel(session, benutzer)
    # Die Zusatzdaten binden Art und Benutzer: Als Passwort-Umschlag oder unter einem anderen
    # Benutzer öffnet derselbe Umschlag nicht.
    assert oeffne(
        schluessel, umschlag.umschlag, zusatzdaten("passwort", benutzer.id, "privat")
    ) is (None)
    assert (
        oeffne(
            schluessel,
            umschlag.umschlag,
            zusatzdaten("sprachmodell", benutzer.haushalt_id, "privat"),
        )
        is None
    )


@pytest.mark.parametrize("aenderung", ["anderes", "letztes_zeichen", "leer", "kaputt"])
def test_falsches_token_oeffnet_nichts(session: Session, aenderung: str) -> None:
    benutzer, _, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    letztes = "B" if token[-1] != "B" else "C"
    eingabe = {
        "anderes": neues_zugangstoken(),
        "letztes_zeichen": token[:-1] + letztes,
        "leer": "",
        "kaputt": token[:-2],
    }[aenderung]
    assert oeffne_zugang(session, eingabe) is None


def test_ohne_freischalten_kein_zugang(session: Session) -> None:
    benutzer, _, _ = mit_schluessel(session)
    assert freigeschaltet_seit(session, benutzer.id) is None
    assert session.scalars(select(SprachmodellZugang)).all() == []
    assert oeffne_zugang(session, neues_zugangstoken()) is None


def test_neues_freischalten_ersetzt_das_alte(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    alt = freischalten(session, benutzer)
    neu = freischalten(session, benutzer)
    assert alt != neu
    assert oeffne_zugang(session, alt) is None
    zugang = oeffne_zugang(session, neu)
    assert zugang is not None
    assert zugang.dek == dek
    assert len(session.scalars(select(SprachmodellZugang)).all()) == 1


def test_freischalten_vor_der_umstellung_auf_das_schluesselpaar(session: Session) -> None:
    """Ein Umschlag aus der Zeit vor M9a umschließt den DEK; die Anmeldung stellt ihn um. Ohne
    Umstellung gibt es keinen privaten Schlüssel, den das Token umschließen könnte."""
    benutzer, _, _ = vor_m9a(session)
    handle_als(session, benutzer.id)
    with pytest.raises(RuntimeError):
        schalte_frei(session, benutzer=benutzer, passwort=PASSWORT, zeitpunkt=T0)


# --- Ende des Zugangs ----------------------------------------------------------------------------


def test_widerruf_loescht_umschlag_und_hash(session: Session) -> None:
    benutzer, _, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    assert widerrufe(session, benutzer.id)
    assert oeffne_zugang(session, token) is None
    assert session.get(SchluesselUmschlag, (benutzer.id, "sprachmodell")) is None
    assert session.get(SprachmodellZugang, benutzer.id) is None
    assert freigeschaltet_seit(session, benutzer.id) is None
    # Ein zweiter Widerruf ändert nichts.
    assert not widerrufe(session, benutzer.id)
    # Passwort und Wiederherstellung bleiben.
    arten = session.scalars(
        select(SchluesselUmschlag.art).where(SchluesselUmschlag.benutzer_id == benutzer.id)
    ).all()
    assert sorted(arten) == ["passwort", "wiederherstellung"]


def test_passwort_vergessen_beendet_den_zugang(session: Session) -> None:
    benutzer, dek, schluessel = mit_schluessel(session)
    token = freischalten(session, benutzer)
    ergebnis = zuruecksetzen(session, schluessel)
    assert ergebnis == (benutzer, dek)
    assert oeffne_zugang(session, token) is None
    assert session.get(SprachmodellZugang, benutzer.id) is None


def test_passwortwechsel_laesst_den_zugang_bestehen(session: Session) -> None:
    benutzer, dek, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    aendere_passwort(
        session,
        benutzer=benutzer,
        passwort=PASSWORT,
        neues_passwort=NEU,
        hasher=GUENSTIG,
        zeitpunkt=T0 + timedelta(minutes=1),
    )
    zugang = oeffne_zugang(session, token)
    assert zugang is not None
    assert zugang.dek == dek


def test_deaktivierte_person_oeffnet_nichts(session: Session) -> None:
    """Das Entfernen (E-52) löscht ohnehin alle Umschläge; auch eine nur als deaktiviert
    markierte Person bekommt über ein Token keinen DEK."""
    benutzer, _, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    session.execute(
        text("UPDATE benutzer SET deaktiviert_am = :t WHERE id = :b"), {"t": T0, "b": benutzer.id}
    )
    session.expire_all()
    assert oeffne_zugang(session, token) is None


# --- Audit-Log -----------------------------------------------------------------------------------


def test_audit_log_unter_dem_benutzer(session: Session) -> None:
    """Freischalten und Widerrufen stehen im Audit-Log unter der Person, mit ihrer Anmeldung;
    das Token und sein Hash stehen nicht darin (nur Spaltennamen)."""
    benutzer, _, _ = mit_schluessel(session)
    token = freischalten(session, benutzer)
    widerrufe(session, benutzer.id)
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    zeilen = session.execute(
        text(
            "SELECT entitaet_typ, aktion, zugang, benutzer_id, entitaet_id FROM audit_log"
            " WHERE entitaet_typ IN ('sprachmodell_zugang', 'schluessel_umschlag')"
        )
    ).all()
    assert {(z[0], z[1]) for z in zeilen} == {
        ("schluessel_umschlag", "anlegen"),
        ("sprachmodell_zugang", "anlegen"),
        ("schluessel_umschlag", "loeschen"),
        ("sprachmodell_zugang", "loeschen"),
    }
    assert {(z[2], z[3], z[4]) for z in zeilen} == {("anmeldung", benutzer.id, benutzer.id)}
    roh = session.execute(text("SELECT CAST(a AS text) FROM audit_log AS a")).scalars()
    kanonisch = normalisiere_zugangstoken(token)
    assert kanonisch is not None
    assert all(zugangstoken_hash(kanonisch) not in z and kanonisch not in z for z in roh)
