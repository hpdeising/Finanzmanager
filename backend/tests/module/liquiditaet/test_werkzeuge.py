# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sichtbarkeit des Werkzeugs ``liquiditaet`` je Betriebsart (Kap. 11.1, Liquiditätsstände;
E-54, E-61, E-64; M9c, PR 7).

Das Werkzeug ruft dieselbe Funktion wie ``GET /api/liquiditaet/staende`` auf. Erika und Jonas
wohnen im selben Haushalt, beide haben einen Stand; das Werkzeug läuft als Jonas. Alle Namen,
Werte und Texte sind erfunden.
"""

import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart, lege_haushalt_an
from app.kern.mcp import REGISTER, Aufruf, Ergebnis, Gelesen
from app.kern.mcp.server import lade_stammdaten
from app.kern.sicherheit import Person, Schluesselbund, person
from app.module.liquiditaet.staende import Standangaben, lege_stand_an
from app.module.liquiditaet.werkzeuge import LIQUIDITAET
from tests.datenbank import person as verwalter

STAMMDATEN = lade_stammdaten()
BUND = Schluesselbund(version=1, dek=os.urandom(32))
NOTIZ_ERIKA = "Erfundene Notiz von Erika."
NOTIZ_JONAS = "Erfundene Notiz von Jonas."


def _benutzer(session: Session, haushalt_id: uuid.UUID, name: str) -> uuid.UUID:
    return session.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash)"
            " VALUES (:h, :name, '$argon2id$attrappe') RETURNING id"
        ),
        {"h": haushalt_id, "name": name},
    ).scalar_one()


def _haushalt(
    session: Session, betriebsart: Betriebsart
) -> tuple[Person, Person, uuid.UUID, uuid.UUID]:
    """Erika und Jonas mit je einem Stand; Erikas Stand ist der jüngere."""
    haushalt_id = lege_haushalt_an(session, betriebsart=betriebsart, bundesland="SH").id
    erika = person(session, verwalter(session, haushalt_id))
    jonas = person(session, _benutzer(session, haushalt_id, "jonas"))
    stand_erika = lege_stand_an(
        session,
        person=erika,
        bund=BUND,
        angaben=Standangaben(
            stichtag=date(2026, 11, 30), einmalsumme=Decimal("800"), notiz=NOTIZ_ERIKA
        ),
    )
    stand_jonas = lege_stand_an(
        session,
        person=jonas,
        bund=BUND,
        angaben=Standangaben(
            stichtag=date(2026, 10, 31), pfaendbares_einkommen=Decimal("120.5"), notiz=NOTIZ_JONAS
        ),
    )
    return erika, jonas, stand_erika, stand_jonas


def _rufe(session: Session, als: Person) -> Ergebnis:
    aufruf = Aufruf(person=als, schluesselbund=BUND, stammdaten=STAMMDATEN)
    return LIQUIDITAET.ausfuehren(session, aufruf, LIQUIDITAET.eingabe.model_validate({}))


def _ids(ergebnis: Ergebnis) -> list[uuid.UUID]:
    return [uuid.UUID(s["id"]) for s in ergebnis.daten["staende"]]


def test_der_import_meldet_das_werkzeug_an() -> None:
    assert REGISTER.werkzeug("liquiditaet") is LIQUIDITAET


def test_unbekannte_felder_abgewiesen() -> None:
    with pytest.raises(ValueError, match="extra"):
        LIQUIDITAET.eingabe.model_validate({"benutzer_id": str(uuid.uuid4())})


def test_gemeinsam_sieht_jonas_auch_erikas_stand(session: Session) -> None:
    _, jonas, stand_erika, stand_jonas = _haushalt(session, "haushalt_gemeinsam")
    ergebnis = _rufe(session, jonas)

    assert _ids(ergebnis) == [stand_erika, stand_jonas]  # jüngster Stichtag zuerst
    assert [s["eigen"] for s in ergebnis.daten["staende"]] == [False, True]
    assert list(ergebnis.gelesen) == [
        Gelesen("liquiditaetsstand", stand_erika),
        Gelesen("liquiditaetsstand", stand_jonas),
    ]
    assert ergebnis.inhalte_dritter == {
        str(stand_erika): {"notiz": NOTIZ_ERIKA},
        str(stand_jonas): {"notiz": NOTIZ_JONAS},
    }


def test_getrennt_sieht_jonas_nur_den_eigenen(session: Session) -> None:
    _, jonas, _, stand_jonas = _haushalt(session, "haushalt_getrennt")
    ergebnis = _rufe(session, jonas)

    assert _ids(ergebnis) == [stand_jonas]
    assert list(ergebnis.gelesen) == [Gelesen("liquiditaetsstand", stand_jonas)]
    assert NOTIZ_ERIKA not in str(ergebnis.inhalte_dritter)


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_staende_einer_entfernten_person_sieht_niemand(
    session: Session, betriebsart: Betriebsart
) -> None:
    erika, jonas, _, stand_jonas = _haushalt(session, betriebsart)
    session.execute(
        text("UPDATE benutzer SET deaktiviert_am = now() WHERE id = :id"),
        {"id": erika.benutzer_id},
    )
    assert _ids(_rufe(session, jonas)) == [stand_jonas]


def test_einzel_die_eigenen_mit_werten_als_text(session: Session) -> None:
    erika, _, stand_erika, _ = _haushalt(session, "einzel")
    ergebnis = _rufe(session, erika)
    [stand] = [s for s in ergebnis.daten["staende"] if s["id"] == str(stand_erika)]
    assert stand["einmalsumme"] == "800.00"
    assert stand["eigen"] is True
    assert "notiz" not in stand
    assert stand["notiz_nicht_lesbar"] is False


def test_ohne_stand_nennt_der_aufruf_den_haushalt(session: Session) -> None:
    haushalt_id = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    erika = person(session, verwalter(session, haushalt_id))
    ergebnis = _rufe(session, erika)

    assert ergebnis.daten == {"staende": []}
    assert list(ergebnis.gelesen) == [Gelesen("haushalt", haushalt_id)]
    assert ergebnis.inhalte_dritter == {}


def test_notiz_nicht_lesbar_bleibt_in_daten(session: Session) -> None:
    erika, _, stand_erika, _ = _haushalt(session, "einzel")
    fremder = Schluesselbund(version=1, dek=os.urandom(32))
    aufruf = Aufruf(person=erika, schluesselbund=fremder, stammdaten=STAMMDATEN)
    ergebnis = LIQUIDITAET.ausfuehren(session, aufruf, LIQUIDITAET.eingabe.model_validate({}))

    [stand] = [s for s in ergebnis.daten["staende"] if s["id"] == str(stand_erika)]
    assert stand["notiz_nicht_lesbar"] is True
    assert str(stand_erika) not in ergebnis.inhalte_dritter
