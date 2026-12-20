# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rechte der lesenden Werkzeuge je Betriebsart (Kap. 11.1, Rechte; E-54, E-64; M9c, PR 4).

Die Werkzeuge prüfen die Rechte mit denselben Funktionen wie die API. Erika besitzt die Akte,
Jonas wohnt im selben Haushalt; die Werkzeuge laufen hier als Jonas. Alle Namen sind erfunden.
"""

import os
import uuid
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart
from app.kern.mcp import REGISTER, Aufruf, Ergebnis, Gelesen, NichtGefundenError
from app.kern.mcp.server import lade_stammdaten
from app.kern.sicherheit import Person, Schluesselbund
from app.module.verbindlichkeiten.akten import gib_frei
from app.module.verbindlichkeiten.werkzeuge import AKTEN
from tests.module.verbindlichkeiten.test_rechte import haushalt_mit_akte

STAMMDATEN = lade_stammdaten()


def _rufe(session: Session, person: Person, name: str, **argumente: Any) -> Ergebnis:
    werkzeug = REGISTER.werkzeug(name)
    assert werkzeug is not None
    aufruf = Aufruf(
        person=person,
        schluesselbund=Schluesselbund(version=1, dek=os.urandom(32)),
        stammdaten=STAMMDATEN,
    )
    return werkzeug.ausfuehren(session, aufruf, werkzeug.eingabe.model_validate(argumente))


def test_der_import_meldet_die_werkzeuge_an() -> None:
    assert REGISTER.werkzeug("akten") is AKTEN


def _ids(ergebnis: Ergebnis, liste: str) -> list[str]:
    return [str(z["id"]) for z in ergebnis.daten[liste]]


@pytest.mark.parametrize("betriebsart", ["einzel", "haushalt_gemeinsam"])
def test_im_gemeinsamen_haushalt_sieht_jeder_die_akte(
    session: Session, betriebsart: Betriebsart
) -> None:
    _, jonas, akte_id = haushalt_mit_akte(session, betriebsart)
    akten = _rufe(session, jonas, "akten")
    assert _ids(akten, "akten") == [str(akte_id)]
    assert list(akten.gelesen) == [Gelesen("akte", akte_id)]
    akte = _rufe(session, jonas, "akte", akte_id=str(akte_id))
    assert akte.daten["stufe"] == "bearbeiten"
    assert len(_ids(_rufe(session, jonas, "glaeubiger"), "glaeubiger")) == 1


@pytest.mark.parametrize(
    ("name", "schluessel"),
    [
        ("akte", "akte_id"),
        ("berechnung", "akte_id"),
        ("chronik", "akte_id"),
        ("wiedervorlagen", "akte_id"),
        ("chronik", "glaeubiger_id"),
        ("wiedervorlagen", "glaeubiger_id"),
        ("glaeubiger", "glaeubiger_id"),
    ],
)
def test_getrennter_haushalt_fremde_akte_wie_fehlende(
    session: Session, name: str, schluessel: str
) -> None:
    erika, jonas, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    glaeubiger_id = _rufe(session, erika, "akte", akte_id=str(akte_id)).daten["glaeubiger_id"]
    ids = {"akte_id": str(akte_id), "glaeubiger_id": glaeubiger_id}
    with pytest.raises(NichtGefundenError):
        _rufe(session, jonas, name, **{schluessel: ids[schluessel]})
    with pytest.raises(NichtGefundenError):
        _rufe(session, jonas, name, **{schluessel: str(uuid.uuid4())})


def test_getrennter_haushalt_leere_listen_nennen_den_haushalt(session: Session) -> None:
    _, jonas, _ = haushalt_mit_akte(session, "haushalt_getrennt")
    for name, liste in (("akten", "akten"), ("glaeubiger", "glaeubiger")):
        ergebnis = _rufe(session, jonas, name)
        assert ergebnis.daten[liste] == []
        assert list(ergebnis.gelesen) == [Gelesen("haushalt", jonas.haushalt_id)]


def test_getrennter_haushalt_mit_freigabe_zum_lesen(session: Session) -> None:
    erika, jonas, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    gib_frei(session, person=erika, akte_id=akte_id, benutzer_id=jonas.benutzer_id, stufe="lesen")
    assert _ids(_rufe(session, jonas, "akten"), "akten") == [str(akte_id)]
    akte = _rufe(session, jonas, "akte", akte_id=str(akte_id))
    assert akte.daten["stufe"] == "lesen"
    assert _rufe(session, jonas, "chronik", akte_id=str(akte_id)).daten["eintraege"] == []
    assert _rufe(session, jonas, "berechnung", akte_id=str(akte_id)).gelesen == (
        Gelesen("akte", akte_id),
    )


def test_schreiben_entwerfen_fremde_akte_wie_fehlende(session: Session) -> None:
    _, jonas, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    absender = {"name": "Jonas Beispiel", "ort": "Beispielstadt"}
    for akte in (akte_id, uuid.uuid4()):
        with pytest.raises(NichtGefundenError):
            _rufe(
                session,
                jonas,
                "schreiben_entwerfen",
                akte_id=str(akte),
                nummer="V-01",
                absender=absender,
            )
