# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zugang des Kursabrufs in Wiederherstellung und beim Entfernen einer Person (E-73).

Fachkonzept 11.1: Der API-Schlüssel verschwindet in denselben Fällen wie der des Chats. Alle
Daten sind erfunden.
"""

import uuid

import pytest

from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.einrichtung import Quellenangaben, schalte_ein
from tests.kern.sicherung.instanz import T0, Instanz, lade_zweite_person_ein, stelle_her
from tests.kern.sicherung.test_mehrere_personen import entferne
from tests.kern.sicherung.test_rundlauf import sichere

pytestmark = pytest.mark.usefixtures("pg_bin")

ZUGAENGE = "SELECT benutzer_id FROM kursquelle"


def einschalten(instanz: Instanz, benutzer_id: uuid.UUID) -> None:
    with instanz.sitzung() as session:
        schalte_ein(
            session,
            benutzer_id=benutzer_id,
            bund=Schluesselbund(version=1, dek=instanz.dek),
            angaben=Quellenangaben(Quellenart.EODHD, schluessel="erfundener-schluessel"),
            zeitpunkt=T0,
        )
        session.commit()


def test_wiederherstellung_loescht_alle_zugaenge(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    einschalten(instanz, instanz.benutzer_id)
    einschalten(instanz, jonas)
    datei = sichere(instanz)
    bericht = stelle_her(instanz, datei, nur_pruefen=True)
    assert bericht.umgeschaltet is False
    assert len(instanz.zeilen(ZUGAENGE)) == 2
    stelle_her(instanz, datei)
    assert instanz.zeilen(ZUGAENGE) == []


def test_entfernen_loescht_den_zugang(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    einschalten(instanz, instanz.benutzer_id)
    einschalten(instanz, jonas)
    entferne(instanz, jonas)
    assert instanz.zeilen(ZUGAENGE) == [(instanz.benutzer_id,)]
