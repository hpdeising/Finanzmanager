# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hinweis an den Verwalter nach einer Wiederherstellung (Fachkonzept 11.1, E-56).

Bringt eine Wiederherstellung eine entfernte Person zurück, trägt sie das ins Audit-Log ein
(``app.kern.sicherung.rueckkehr``). Die Liste der Benutzer sagt es dem Verwalter, bis er die
Person erneut entfernt hat; anderen sagt sie es nicht. Die Wiederherstellung selbst prüfen
``tests/kern/sicherung/test_mehrere_personen.py``. Alle Daten sind erfunden.
"""

import uuid

from app.kern.audit import WIEDERHERSTELLEN, AuditEintrag
from app.kern.sicherheit import Benutzer
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_schluesselwechsel_api import (
    Umgebung,
    als,
    benutzer_id,
    entferne,
    lade_ein,
)
from tests.api.test_schluesselwechsel_api import umgebung as _umgebung

umgebung = _umgebung  # Fixture aus test_schluesselwechsel_api


def _wie_nach_der_wiederherstellung(umgebung: Umgebung, zurueck: str) -> None:
    """Die Einträge, die die Wiederherstellung schreibt, wenn sie ``zurueck`` zurückbringt."""
    with umgebung.fabrik() as session:
        verwalter = session.query(Benutzer).filter_by(anmeldename=ANMELDENAME).one()
        for typ, entitaet in (
            ("haushalt", verwalter.haushalt_id),
            ("benutzer", uuid.UUID(zurueck)),
        ):
            session.add(
                AuditEintrag(
                    haushalt_id=verwalter.haushalt_id,
                    benutzer_id=verwalter.id,
                    zugang="wiederherstellung",
                    entitaet_typ=typ,
                    entitaet_id=entitaet,
                    aktion=WIEDERHERSTELLEN,
                )
            )
        session.commit()


def _zurueckgekehrt(umgebung: Umgebung) -> dict[str, bool]:
    antwort = umgebung.client.get("/api/benutzer")
    assert antwort.status_code == 200, antwort.text
    return {b["anmeldename"]: b["zurueckgekehrt"] for b in antwort.json()}


def test_verwalter_sieht_die_zurueckgekehrte_person(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", "haushalt_gemeinsam")
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": False}
    _wie_nach_der_wiederherstellung(umgebung, benutzer_id(client, "jonas"))
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": True}


def test_andere_sehen_es_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", "haushalt_gemeinsam")
    lade_ein(client, "lena", None)
    _wie_nach_der_wiederherstellung(umgebung, benutzer_id(client, "jonas"))
    als(client, "lena")
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": False, "lena": False}


def test_nach_erneutem_entfernen_kein_hinweis(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", "haushalt_gemeinsam")
    lade_ein(client, "lena", None)
    _wie_nach_der_wiederherstellung(umgebung, benutzer_id(client, "jonas"))
    assert entferne(client, "jonas").status_code == 200
    als(client, ANMELDENAME)
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "lena": False}
