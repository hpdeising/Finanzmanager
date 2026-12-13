# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stufe je Akte, Freigaben und Übertragung (Fachkonzept 11.1, Rechte; E-53, E-54).

Was die Schnittstelle nicht erreicht, prüft dieser Test direkt: einen deaktivierten Eigentümer
und ein deaktiviertes Ziel einer Freigabe. Alle Namen sind erfunden.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart, lege_haushalt_an
from app.kern.sicherheit import Person, person
from app.module.verbindlichkeiten.akten import (
    AkteUnbekanntError,
    FreigabeUngueltigError,
    KeinRechtError,
    akten,
    freigaben,
    gib_frei,
    lege_akte_an,
    lege_glaeubiger_an,
    pruefe_recht,
    stufe,
    stufen,
    uebertrage,
)
from tests.datenbank import person as verwalter


def benutzer(session: Session, haushalt_id: uuid.UUID, name: str) -> uuid.UUID:
    return session.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash)"
            " VALUES (:h, :name, '$argon2id$attrappe') RETURNING id"
        ),
        {"h": haushalt_id, "name": name},
    ).scalar_one()


def deaktiviere(session: Session, benutzer_id: uuid.UUID) -> None:
    session.execute(
        text("UPDATE benutzer SET deaktiviert_am = now() WHERE id = :id"), {"id": benutzer_id}
    )
    session.expire_all()


def haushalt_mit_akte(
    session: Session, betriebsart: Betriebsart
) -> tuple[Person, Person, uuid.UUID]:
    """Erika besitzt eine Akte, Jonas wohnt im selben Haushalt."""
    haushalt_id = lege_haushalt_an(session, betriebsart=betriebsart, bundesland="SH").id
    erika = verwalter(session, haushalt_id)
    jonas = benutzer(session, haushalt_id, "jonas")
    glaeubiger_id = lege_glaeubiger_an(
        session, haushalt_id=haushalt_id, angelegt_von=erika, name="Muster Inkasso"
    )
    akte_id = lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=erika, glaeubiger_id=glaeubiger_id
    )
    return person(session, erika), person(session, jonas), akte_id


@pytest.mark.parametrize(
    ("betriebsart", "erwartet"),
    [("einzel", "bearbeiten"), ("haushalt_gemeinsam", "bearbeiten"), ("haushalt_getrennt", None)],
)
def test_stufe_nach_betriebsart(
    session: Session, betriebsart: Betriebsart, erwartet: str | None
) -> None:
    erika, jonas, akte_id = haushalt_mit_akte(session, betriebsart)
    assert stufe(session, erika, akte_id) == "eigentuemer"
    assert stufe(session, jonas, akte_id) == erwartet
    assert stufen(session, jonas) == ({} if erwartet is None else {akte_id: erwartet})
    assert [a.id for a in akten(session, haushalt_id=erika.haushalt_id, person=jonas)] == (
        [] if erwartet is None else [akte_id]
    )


def test_deaktivierter_eigentuemer_nur_noch_freigaben(session: Session) -> None:
    """Gemeinsam bearbeiten alle nur die Akten aktiver Eigentümer (Kap. 11.1, Rechte)."""
    erika, jonas, akte_id = haushalt_mit_akte(session, "haushalt_gemeinsam")
    andere = person(session, benutzer(session, erika.haushalt_id, "kim"))
    gib_frei(session, person=erika, akte_id=akte_id, benutzer_id=jonas.benutzer_id, stufe="lesen")
    deaktiviere(session, erika.benutzer_id)
    assert stufe(session, jonas, akte_id) == "lesen"
    assert stufe(session, andere, akte_id) is None
    with pytest.raises(AkteUnbekanntError):
        pruefe_recht(session, andere, akte_id, "lesen")
    with pytest.raises(KeinRechtError):
        pruefe_recht(session, jonas, akte_id, "bearbeiten")


def test_keine_freigabe_an_deaktivierte(session: Session) -> None:
    erika, jonas, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    deaktiviere(session, jonas.benutzer_id)
    with pytest.raises(FreigabeUngueltigError):
        gib_frei(
            session, person=erika, akte_id=akte_id, benutzer_id=jonas.benutzer_id, stufe="lesen"
        )
    with pytest.raises(FreigabeUngueltigError):
        uebertrage(
            session, person=erika, akte_id=akte_id, an=jonas.benutzer_id, eigene_stufe="keine"
        )


def test_keine_freigabe_in_fremden_haushalt(session: Session) -> None:
    erika, _, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    fremd_haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    fremd = benutzer(session, fremd_haushalt, "fremd")
    with pytest.raises(FreigabeUngueltigError):
        gib_frei(session, person=erika, akte_id=akte_id, benutzer_id=fremd, stufe="lesen")
    fremde_person = person(session, fremd)
    with pytest.raises(AkteUnbekanntError):
        pruefe_recht(session, fremde_person, akte_id, "lesen")


def test_uebertragen_ersetzt_freigabe_des_neuen_eigentuemers(session: Session) -> None:
    erika, jonas, akte_id = haushalt_mit_akte(session, "haushalt_getrennt")
    gib_frei(
        session, person=erika, akte_id=akte_id, benutzer_id=jonas.benutzer_id, stufe="bearbeiten"
    )
    uebertrage(session, person=erika, akte_id=akte_id, an=jonas.benutzer_id, eigene_stufe="lesen")
    assert stufe(session, jonas, akte_id) == "eigentuemer"
    assert stufe(session, erika, akte_id) == "lesen"
    liste = freigaben(session, person=jonas, akte_id=akte_id)
    assert [(f.benutzer_id, f.stufe) for f in liste] == [(erika.benutzer_id, "lesen")]
    with pytest.raises(KeinRechtError):
        freigaben(session, person=erika, akte_id=akte_id)
