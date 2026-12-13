# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einladung weiterer Benutzer (Fachkonzept 11.1, E-51, E-53).

Läuft als Laufzeitrolle gegen PostgreSQL; alles wird zurückgerollt. Alle Namen sind erfunden.
"""

import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart, Haushalt, lege_haushalt_an
from app.kern.sicherheit import (
    GUELTIGKEIT,
    LOKALES_GERAET,
    Benutzer,
    BenutzerUngueltigError,
    BetriebsartUngueltigError,
    DekUmschlag,
    Einladung,
    EinladungNichtErlaubtError,
    EinladungUngueltigError,
    PasswortUngueltigError,
    Zugang,
    lade_ein,
    lege_benutzer_an,
    lege_schluessel_an,
    nimm_an,
    offene_einladungen,
    setze_passwort_zurueck,
    ziehe_zurueck,
    zugang_nach_anmeldung,
)
from app.kern.sicherheit.einladung import einladung_zusatzdaten, neuer_einladungscode
from app.kern.sicherheit.einmalcode import normalform
from app.kern.sicherheit.modelle import SchluesselUmschlag
from app.kern.sicherheit.schluessel import KdfParameter, leite_ab, oeffne
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT

T0 = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
GAST = "jonas"
GAST_PASSWORT = "Gurkensalat-mit-Dill"
CODEFORM = re.compile(r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")


def verwalter_mit_dek(
    session: Session, betriebsart: Betriebsart = "einzel"
) -> tuple[Benutzer, bytes]:
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    benutzer = lege_benutzer_an(
        session,
        haushalt_id=haushalt.id,
        anmeldename=ANMELDENAME,
        passwort=PASSWORT,
        hasher=GUENSTIG,
    )
    zugang = lege_schluessel_an(
        session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    if betriebsart != "einzel":
        haushalt.betriebsart = betriebsart
        session.flush()
    assert benutzer.verwalter
    return benutzer, zugang.dek


def einladen(
    session: Session, verwalter: Benutzer, dek: bytes, zeitpunkt: datetime = T0
) -> tuple[Einladung, str]:
    haushalt = session.get_one(Haushalt, verwalter.haushalt_id)
    betriebsart = "haushalt_gemeinsam" if haushalt.betriebsart == "einzel" else None
    return lade_ein(
        session,
        verwalter=verwalter,
        dek=dek,
        betriebsart=betriebsart,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
    )


def annehmen(
    session: Session,
    code: str,
    *,
    anmeldename: str = GAST,
    passwort: str = GAST_PASSWORT,
    zeitpunkt: datetime = T0 + timedelta(hours=1),
) -> tuple[Benutzer, Zugang]:
    return nimm_an(
        session,
        code=code,
        anmeldename=anmeldename,
        passwort=passwort,
        hasher=GUENSTIG,
        zeitpunkt=zeitpunkt,
    )


def anzahl(session: Session) -> int:
    session.flush()
    session.expire_all()
    return len(list(session.scalars(select(Einladung.id))))


# --- Code ----------------------------------------------------------------------------------------


def test_code_hat_das_format_des_einmalcodes() -> None:
    codes = {neuer_einladungscode() for _ in range(50)}
    assert all(CODEFORM.match(code) for code in codes)
    assert len(codes) == 50


# --- Einladen ------------------------------------------------------------------------------------


def test_einladung_umschliesst_den_dek_mit_dem_code(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    einladung, code = einladen(session, verwalter, dek)
    assert einladung.gueltig_bis == T0 + GUELTIGKEIT
    assert einladung.eingeladen_von == verwalter.id
    assert einladung.betriebsart == "haushalt_gemeinsam"
    schluessel = leite_ab(
        normalform(code),
        einladung.salz,
        KdfParameter(
            speicher=einladung.kdf_speicher,
            durchlaeufe=einladung.kdf_durchlaeufe,
            parallel=einladung.kdf_parallel,
        ),
    )
    zusatz = einladung_zusatzdaten(einladung.haushalt_id, einladung.id)
    assert oeffne(schluessel, einladung.umschlag, zusatz) == dek
    # Andere Zusatzdaten öffnen ihn nicht: Der Umschlag gehört zu genau dieser Einladung.
    assert (
        oeffne(schluessel, einladung.umschlag, einladung_zusatzdaten(uuid.uuid4(), einladung.id))
        is None
    )
    assert normalform(code).encode() not in einladung.umschlag


def test_betriebsart_genau_bei_der_zweiten_person(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    with pytest.raises(BetriebsartUngueltigError):
        lade_ein(
            session, verwalter=verwalter, dek=dek, betriebsart=None, hasher=GUENSTIG, zeitpunkt=T0
        )


def test_betriebsart_spaeter_nicht_mehr(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session, "haushalt_getrennt")
    with pytest.raises(BetriebsartUngueltigError):
        lade_ein(
            session,
            verwalter=verwalter,
            dek=dek,
            betriebsart="haushalt_gemeinsam",
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )
    einladung, _ = einladen(session, verwalter, dek)
    assert einladung.betriebsart is None


def test_nur_verwalter_laden_ein(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    einladung, code = einladen(session, verwalter, dek)
    gast, _ = annehmen(session, code)
    assert not gast.verwalter
    with pytest.raises(EinladungNichtErlaubtError):
        einladen(session, gast, dek)
    with pytest.raises(EinladungNichtErlaubtError):
        ziehe_zurueck(session, verwalter=gast, einladung_id=einladung.id, zeitpunkt=T0)


def test_deaktivierter_verwalter_laedt_nicht_ein(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    verwalter.deaktiviert_am = T0
    with pytest.raises(EinladungNichtErlaubtError):
        einladen(session, verwalter, dek)


def test_offene_einladungen_ohne_abgelaufene(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    erste, _ = einladen(session, verwalter, dek)
    zweite, _ = einladen(session, verwalter, dek, T0 + timedelta(hours=1))
    assert offene_einladungen(session, verwalter.haushalt_id, T0 + timedelta(hours=2)) == [
        erste,
        zweite,
    ]
    assert offene_einladungen(session, verwalter.haushalt_id, T0 + GUELTIGKEIT) == [zweite]


def test_abgelaufene_entfallen_beim_naechsten_einladen(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    einladen(session, verwalter, dek)
    einladen(session, verwalter, dek, T0 + GUELTIGKEIT)
    assert anzahl(session) == 1


# --- Annehmen ------------------------------------------------------------------------------------


def test_annahme_legt_benutzer_mit_schluessel_an(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    gast, zugang = annehmen(session, code)
    assert gast.haushalt_id == verwalter.haushalt_id
    assert gast.anmeldename == GAST
    assert not gast.verwalter
    assert zugang.dek == dek
    assert zugang.wiederherstellungsschluessel is not None
    assert anzahl(session) == 0
    assert session.scalars(
        select(DekUmschlag.schluesselversion).where(DekUmschlag.benutzer_id == gast.id)
    ).all() == [1]
    inhalte = sorted(
        (u.art, u.inhalt)
        for u in session.scalars(
            select(SchluesselUmschlag).where(SchluesselUmschlag.benutzer_id == gast.id)
        )
    )
    assert inhalte == [("passwort", "privat"), ("wiederherstellung", "privat")]
    # Das Passwort öffnet danach den DEK wie bei jeder Anmeldung, ohne neuen Schlüssel.
    nachher = zugang_nach_anmeldung(
        session, benutzer=gast, passwort=GAST_PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    )
    assert nachher.dek == dek
    assert nachher.wiederherstellungsschluessel is None


def test_wiederherstellungsschluessel_des_gasts_gilt(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    _, zugang = annehmen(session, code)
    assert zugang.wiederherstellungsschluessel is not None
    ergebnis = setze_passwort_zurueck(
        session,
        anmeldename=GAST,
        wiederherstellungsschluessel=zugang.wiederherstellungsschluessel,
        neues_passwort="Rote-Grütze-mit-Sahne",
        hasher=GUENSTIG,
        zeitpunkt=T0 + timedelta(hours=2),
        geraet=LOKALES_GERAET,
    )
    assert ergebnis is not None
    assert ergebnis[1].dek == dek


def test_annahme_uebernimmt_die_betriebsart(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = lade_ein(
        session,
        verwalter=verwalter,
        dek=dek,
        betriebsart="haushalt_getrennt",
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    haushalt = session.get_one(Haushalt, verwalter.haushalt_id)
    assert haushalt.betriebsart == "einzel"
    annehmen(session, code)
    assert haushalt.betriebsart == "haushalt_getrennt"


def test_spaetere_annahme_aendert_die_betriebsart_nicht(session: Session) -> None:
    """Zwei offene Einladungen bei ``einzel``: Die erste Annahme entscheidet (E-53)."""
    verwalter, dek = verwalter_mit_dek(session)
    _, erster = lade_ein(
        session,
        verwalter=verwalter,
        dek=dek,
        betriebsart="haushalt_getrennt",
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    _, zweiter = lade_ein(
        session,
        verwalter=verwalter,
        dek=dek,
        betriebsart="haushalt_gemeinsam",
        hasher=GUENSTIG,
        zeitpunkt=T0,
    )
    annehmen(session, zweiter)
    annehmen(session, erster, anmeldename="mila")
    assert session.get_one(Haushalt, verwalter.haushalt_id).betriebsart == "haushalt_gemeinsam"


def mit_leerzeichen(code: str) -> str:
    return code.replace("-", " ")


@pytest.mark.parametrize("schreibweise", [str.lower, mit_leerzeichen, str.strip])
def test_code_wie_abgeschrieben(session: Session, schreibweise: Callable[[str], str]) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    gast, _ = annehmen(session, schreibweise(code))
    assert gast.anmeldename == GAST


def test_jeder_code_oeffnet_seine_einladung(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    erste, erster = einladen(session, verwalter, dek)
    zweite, zweiter = einladen(session, verwalter, dek)
    annehmen(session, zweiter)
    assert [e.id for e in offene_einladungen(session, verwalter.haushalt_id, T0)] == [erste.id]
    annehmen(session, erster, anmeldename="mila")
    assert anzahl(session) == 0
    assert zweite.id != erste.id


def test_falscher_code_verbraucht_nichts(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    falsch = "AAAA-AAAA-AAAA" if code != "AAAA-AAAA-AAAA" else "BBBB-BBBB-BBBB"
    with pytest.raises(EinladungUngueltigError):
        annehmen(session, falsch)
    assert anzahl(session) == 1
    annehmen(session, code)


def test_ohne_offene_einladung(session: Session) -> None:
    verwalter_mit_dek(session)
    with pytest.raises(EinladungUngueltigError):
        annehmen(session, neuer_einladungscode())


def test_code_gilt_24_stunden(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    with pytest.raises(EinladungUngueltigError):
        annehmen(session, code, zeitpunkt=T0 + GUELTIGKEIT)
    gast, _ = annehmen(session, code, zeitpunkt=T0 + GUELTIGKEIT - timedelta(seconds=1))
    assert gast.anmeldename == GAST


def test_code_gilt_einmal(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    annehmen(session, code)
    with pytest.raises(EinladungUngueltigError):
        annehmen(session, code, anmeldename="mila")


def test_code_aus_anderem_haushalt_oeffnet_dort(session: Session) -> None:
    """Der Code bestimmt den Haushalt; die Zusatzdaten binden den Umschlag an ihn."""
    erster, dek_eins = verwalter_mit_dek(session)
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="HH")
    zweiter = lege_benutzer_an(
        session, haushalt_id=haushalt.id, anmeldename="paula", passwort=PASSWORT, hasher=GUENSTIG
    )
    dek_zwei = lege_schluessel_an(
        session, benutzer=zweiter, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
    ).dek
    einladen(session, erster, dek_eins)
    _, code = einladen(session, zweiter, dek_zwei)
    gast, zugang = annehmen(session, code)
    assert gast.haushalt_id == haushalt.id
    assert zugang.dek == dek_zwei


def test_schwaches_passwort_verbraucht_nichts(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    with pytest.raises(PasswortUngueltigError):
        annehmen(session, code, passwort="kurz")
    assert anzahl(session) == 1


def test_vergebener_name_verbraucht_nichts(session: Session) -> None:
    """Der Fehler kommt nach dem Löschen; der Aufrufer rollt zurück, die Einladung bleibt."""
    verwalter, dek = verwalter_mit_dek(session)
    _, code = einladen(session, verwalter, dek)
    with pytest.raises(BenutzerUngueltigError), session.begin_nested():
        annehmen(session, code, anmeldename=ANMELDENAME.upper())
    assert anzahl(session) == 1
    gast, _ = annehmen(session, code)
    assert gast.anmeldename == GAST


def test_annahme_raeumt_abgelaufene_ab(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    einladen(session, verwalter, dek)
    _, code = einladen(session, verwalter, dek, T0 + timedelta(hours=20))
    annehmen(session, code, zeitpunkt=T0 + GUELTIGKEIT + timedelta(hours=1))
    assert anzahl(session) == 0


# --- Zurückziehen --------------------------------------------------------------------------------


def test_zurueckgezogene_einladung_oeffnet_nichts(session: Session) -> None:
    verwalter, dek = verwalter_mit_dek(session)
    einladung, code = einladen(session, verwalter, dek)
    assert ziehe_zurueck(session, verwalter=verwalter, einladung_id=einladung.id, zeitpunkt=T0)
    assert not ziehe_zurueck(session, verwalter=verwalter, einladung_id=einladung.id, zeitpunkt=T0)
    with pytest.raises(EinladungUngueltigError):
        annehmen(session, code)


def test_fremde_einladung_bleibt(session: Session) -> None:
    erster, dek = verwalter_mit_dek(session)
    einladung, _ = einladen(session, erster, dek)
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="HH")
    fremder = lege_benutzer_an(
        session, haushalt_id=haushalt.id, anmeldename="paula", passwort=PASSWORT, hasher=GUENSTIG
    )
    assert not ziehe_zurueck(session, verwalter=fremder, einladung_id=einladung.id, zeitpunkt=T0)
    assert anzahl(session) == 1
