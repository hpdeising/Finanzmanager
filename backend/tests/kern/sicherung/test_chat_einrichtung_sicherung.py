# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Schlüssel des Chats in Wiederherstellung und beim Entfernen einer Person (M9d, E-66).

Fachkonzept 11.1: Nach einer Wiederherstellung sind alle Schlüssel und Einstellungen weg, beim
Entfernen einer Person die ihren. Alle Daten sind erfunden.
"""

import uuid

import pytest

from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.sprachmodell.einrichtung import richte_ein
from tests.kern.sicherung.instanz import T0, Instanz, lade_zweite_person_ein, stelle_her
from tests.kern.sicherung.test_mehrere_personen import entferne
from tests.kern.sicherung.test_rundlauf import sichere

pytestmark = pytest.mark.usefixtures("pg_bin")

EINRICHTUNGEN = "SELECT benutzer_id FROM chat_einrichtung"


def einrichten(instanz: Instanz, benutzer_id: uuid.UUID) -> None:
    with instanz.sitzung() as session:
        richte_ein(
            session,
            benutzer_id=benutzer_id,
            bund=Schluesselbund(version=1, dek=instanz.dek),
            anbieter="mistral",
            adresse=None,
            schluessel="erfundener-schluessel",
            zeitpunkt=T0,
        )
        session.commit()


def test_wiederherstellung_loescht_alle_einrichtungen(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    einrichten(instanz, instanz.benutzer_id)
    einrichten(instanz, jonas)
    datei = sichere(instanz)
    assert len(instanz.zeilen(EINRICHTUNGEN)) == 2
    stelle_her(instanz, datei)
    assert instanz.zeilen(EINRICHTUNGEN) == []


def test_probe_oeffnet_auch_den_api_schluessel(instanz: Instanz) -> None:
    """Die Stichprobe geht das Register der Texte durch; der laufende Bestand bleibt."""
    einrichten(instanz, instanz.benutzer_id)
    bericht = stelle_her(instanz, sichere(instanz), nur_pruefen=True)
    assert bericht.umgeschaltet is False
    assert len(instanz.zeilen(EINRICHTUNGEN)) == 1


def test_entfernen_loescht_die_einrichtung(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    einrichten(instanz, instanz.benutzer_id)
    einrichten(instanz, jonas)
    entferne(instanz, jonas)
    assert instanz.zeilen(EINRICHTUNGEN) == [(instanz.benutzer_id,)]
    assert instanz.zeilen(
        "SELECT benutzer_id, entitaet_id FROM audit_log"
        " WHERE entitaet_typ = 'chat_einrichtung' AND aktion = 'loeschen'"
    ) == [(instanz.benutzer_id, jonas)]
