# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zugang eines Sprachmodells in Sicherung, Wiederherstellung und beim Entfernen (M9c).

Fachkonzept 11.1, technische Festlegungen im Rahmen von E-64: Der Umschlag des Zugangs steht
nicht im Kopf einer Sicherung; eine Wiederherstellung schaltet alle Zugänge ab, damit eine
ältere Sicherung keinen widerrufenen Zugang zurückbringt; das Entfernen einer Person (E-52)
beendet ihren Zugang. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, select, text

from app.kern.db import erzeuge_engine
from app.kern.sicherheit import Benutzer, SchluesselUmschlag
from app.kern.sicherheit.sprachmodell import oeffne_zugang, schalte_frei
from app.kern.sicherung.format import oeffne
from app.kern.sicherung.pruefung import pruefe_umschlaege
from tests.anmeldung import PASSWORT
from tests.kern.sicherung.instanz import (
    T0,
    ZWEITES_PASSWORT,
    Instanz,
    lade_zweite_person_ein,
    stelle_her,
)
from tests.kern.sicherung.test_mehrere_personen import entferne
from tests.kern.sicherung.test_rundlauf import sichere

pytestmark = pytest.mark.usefixtures("pg_bin")

ZUGAENGE = "SELECT count(*) FROM sprachmodell_zugang"


def freischalten(
    instanz: Instanz, passwort: str = PASSWORT, benutzer_id: uuid.UUID | None = None
) -> str:
    with instanz.sitzung() as session:
        benutzer = session.get_one(Benutzer, benutzer_id or instanz.benutzer_id)
        token = schalte_frei(
            session, benutzer=benutzer, passwort=passwort, zeitpunkt=T0
        ).zugangstoken
        session.commit()
    return token


@pytest.fixture
def eigentuemer(instanz: Instanz) -> Iterator[Connection]:
    engine = erzeuge_engine(instanz.datenbank.owner_url)
    try:
        with engine.connect() as verbindung:
            verbindung.begin()
            yield verbindung
            verbindung.rollback()
    finally:
        engine.dispose()


def test_kopf_ohne_umschlag_des_sprachmodells(instanz: Instanz, eigentuemer: Connection) -> None:
    freischalten(instanz)
    datei = sichere(instanz)
    with oeffne(datei) as inhalt:
        kopf = inhalt.kopf
    assert sorted(u.art for u in kopf.umschlaege) == ["passwort", "wiederherstellung"]
    # Der Prüflauf vergleicht nur, was der Kopf tragen soll; der Zugang ist kein Befund.
    assert pruefe_umschlaege(eigentuemer, kopf) == []


def test_wiederherstellung_schaltet_alle_zugaenge_ab(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    freischalten(instanz)
    freischalten(instanz, ZWEITES_PASSWORT, jonas)
    datei = sichere(instanz)
    assert instanz.zeilen(ZUGAENGE) == [(2,)]
    stelle_her(instanz, datei)
    assert instanz.zeilen(ZUGAENGE) == [(0,)]
    assert instanz.zeilen(
        "SELECT count(*) FROM schluessel_umschlag WHERE art = 'sprachmodell'"
    ) == [(0,)]


def test_entfernen_beendet_den_zugang(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    token_jonas = freischalten(instanz, ZWEITES_PASSWORT, jonas)
    token_erika = freischalten(instanz)
    entferne(instanz, jonas)
    # Das Ende steht unter der Verwalterin im Audit-Log, nicht nur als Kaskade.
    assert instanz.zeilen(
        "SELECT benutzer_id, entitaet_id FROM audit_log"
        " WHERE entitaet_typ = 'sprachmodell_zugang' AND aktion = 'loeschen'"
    ) == [(instanz.benutzer_id, jonas)]
    with instanz.sitzung() as session:
        assert oeffne_zugang(session, token_jonas) is None
        assert (
            session.scalars(
                select(SchluesselUmschlag).where(SchluesselUmschlag.benutzer_id == jonas)
            ).all()
            == []
        )
        # Der Zugang der Verwalterin bleibt und öffnet den DEK der neuen Schlüsselversion
        # (E-52): Er umschließt ihren privaten Schlüssel, nicht den DEK.
        geoeffnet = oeffne_zugang(session, token_erika)
        assert geoeffnet is not None
        assert geoeffnet.schluesselversion == 2
        assert geoeffnet.dek != instanz.dek
        assert (
            session.execute(
                text("SELECT max(schluesselversion) FROM dek_umschlag WHERE benutzer_id = :b"),
                {"b": instanz.benutzer_id},
            ).scalar_one()
            == 2
        )
