# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abschnitt ``liquiditaet``: Ein Stand mit demselben Eigentümer und Stichtag wird übersprungen,
nicht geändert (Kap. 8; E-61, E-63). Alle Werte sind erfunden."""

from datetime import date
from decimal import Decimal

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.dokumente import Ablage
from app.kern.sicherheit import person as person_von
from app.kern.sicherheit import schluesselbund
from app.module.liquiditaet.staende import Standangaben, lege_stand_an, staende
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json
from tests.module.uebernahme.pakete import lauf, zahlen


def werte(app: Engine, wer: Person) -> list[tuple[date, Decimal | None, str | None]]:
    with Session(app) as session:
        bund = schluesselbund(session, wer.haushalt_id, wer.dek)
        return [
            (s.werte.stichtag, s.werte.einmalsumme, s.notiz)
            for s in staende(session, person=person_von(session, wer.benutzer_id), bund=bund)
        ]


def test_gleicher_stichtag_wird_uebersprungen_nicht_geaendert(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    with Session(app) as session:
        handle_als(session, person.benutzer_id)
        lege_stand_an(
            session,
            person=person_von(session, person.benutzer_id),
            bund=schluesselbund(session, person.haushalt_id, person.dek),
            angaben=Standangaben(
                stichtag=date(2022, 5, 1),
                pfaendbares_einkommen=None,
                einmalsumme=Decimal("100.00"),
                quote_insolvenzplan=None,
                notiz="In der Oberfläche erfasst.",
            ),
        )
        session.commit()
    paket = paket_json(
        glaeubiger=[],
        akten=[],
        liquiditaet=[
            {"stichtag": "2022-05-01", "einmalsumme": "300.00", "notiz": "Aus dem Paket."},
            {"stichtag": "2022-06-01", "quote_insolvenzplan": "12.5"},
        ],
    )
    bericht = lauf(app, person, ablage, archiv(paket))
    assert zahlen(bericht)["liquiditaet"] == (2, 1, 1, 0)
    assert werte(app, person) == [
        (date(2022, 6, 1), None, None),
        (date(2022, 5, 1), Decimal("100.0000"), "In der Oberfläche erfasst."),
    ]


def test_stand_ohne_angaben_scheitert_mit_bericht(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    """Die Schnittstelle verlangt mindestens eine Angabe; das Paket auch (keine zweite Fassung)."""
    bericht = lauf(
        app,
        person,
        ablage,
        archiv(paket_json(glaeubiger=[], akten=[], liquiditaet=[{"stichtag": "2022-05-01"}])),
    )
    assert bericht.abgelehnt, bericht.zeilen()
    assert all(b.stelle.startswith("/liquiditaet/0") for b in bericht.abgelehnt)
    assert werte(app, person) == []
