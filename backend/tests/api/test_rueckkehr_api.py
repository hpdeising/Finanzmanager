# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hinweis an den Verwalter nach einer Wiederherstellung (Fachkonzept 11.1, E-56).

Bringt eine Wiederherstellung eine entfernte Person zurück, trägt sie das ins Audit-Log ein
(``app.kern.sicherung.rueckkehr``). Die Liste der Benutzer sagt es dem Verwalter, bis er die
Person erneut entfernt oder bewusst behalten hat (Entscheidung vom 15.12.2026); anderen sagt
sie es nicht. Die Wiederherstellung selbst prüfen
``tests/kern/sicherung/test_mehrere_personen.py``. Alle Daten sind erfunden.
"""

import uuid

from sqlalchemy import func, select, text, update

from app.kern.audit import BENUTZER_EINSTELLUNG, WIEDERHERSTELLEN, AuditEintrag
from app.kern.sicherheit import Benutzer, jetzt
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
    """Die Einträge, die die Wiederherstellung schreibt, wenn sie ``zurueck`` zurückbringt.

    Die Tests laufen in einer äußeren Transaktion, in der ``now()`` stehen bleibt; der Zeitpunkt
    wird deshalb ausdrücklich gesetzt, wie er bei einer echten Wiederherstellung später läge."""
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
                    zeitpunkt=jetzt(),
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


# --- Behalten (Entscheidung vom 15.12.2026) -----------------------------------------------------


def _behalte(umgebung: Umgebung, name: str) -> int:
    ziel = benutzer_id(umgebung.client, name)
    return umgebung.client.post(f"/api/benutzer/{ziel}/behalten").status_code


def _zurueckgebracht(umgebung: Umgebung) -> str:
    """Verwalter, jonas und lena; eine Wiederherstellung hat jonas zurückgebracht."""
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", "haushalt_gemeinsam")
    lade_ein(client, "lena", None)
    jonas = benutzer_id(client, "jonas")
    _wie_nach_der_wiederherstellung(umgebung, jonas)
    return jonas


def test_verwalter_behaelt_die_person(umgebung: Umgebung) -> None:
    _zurueckgebracht(umgebung)
    assert _behalte(umgebung, "jonas") == 204
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": False, "lena": False}
    # Ein zweites Mal gibt es nichts zu behalten.
    assert _behalte(umgebung, "jonas") == 409


def test_nur_der_verwalter_behaelt(umgebung: Umgebung) -> None:
    jonas = _zurueckgebracht(umgebung)
    als(umgebung.client, "lena")
    antwort = umgebung.client.post(f"/api/benutzer/{jonas}/behalten")
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": "Nur ein Verwalter kann eine Person behalten."}
    als(umgebung.client, "jonas")
    assert umgebung.client.post(f"/api/benutzer/{jonas}/behalten").status_code == 403
    als(umgebung.client, ANMELDENAME)
    assert _zurueckgekehrt(umgebung)["jonas"] is True


def test_nur_wen_eine_wiederherstellung_zurueckgebracht_hat(umgebung: Umgebung) -> None:
    _zurueckgebracht(umgebung)
    for name in ("lena", ANMELDENAME):
        antwort = umgebung.client.post(
            f"/api/benutzer/{benutzer_id(umgebung.client, name)}/behalten"
        )
        assert antwort.status_code == 409, name
        assert antwort.json() == {
            "detail": "Diese Person hat keine Wiederherstellung zurückgebracht."
        }
    assert umgebung.client.post(f"/api/benutzer/{uuid.uuid4()}/behalten").status_code == 404


def test_entfernte_person_laesst_sich_nicht_behalten(umgebung: Umgebung) -> None:
    jonas = _zurueckgebracht(umgebung)
    assert entferne(umgebung.client, "jonas").status_code == 200
    als(umgebung.client, ANMELDENAME)
    assert umgebung.client.post(f"/api/benutzer/{jonas}/behalten").status_code == 409


def test_spaetere_rueckkehr_zeigt_den_hinweis_wieder(umgebung: Umgebung) -> None:
    """Behalten, erneut entfernt, und eine spätere Wiederherstellung bringt die Person zurück.

    Die Wiederherstellung bringt ``benutzer`` im Stand der Sicherung zurück, hier aus der Zeit
    nach dem Behalten, also mit ``behalten_am``; entscheidend ist ihr jüngerer Eintrag."""
    jonas = _zurueckgebracht(umgebung)
    assert _behalte(umgebung, "jonas") == 204
    assert entferne(umgebung.client, "jonas").status_code == 200
    with umgebung.fabrik() as session:
        session.execute(
            update(Benutzer).where(Benutzer.id == uuid.UUID(jonas)).values(deaktiviert_am=None)
        )
        session.commit()
    als(umgebung.client, ANMELDENAME)
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": False, "lena": False}
    _wie_nach_der_wiederherstellung(umgebung, jonas)
    assert _zurueckgekehrt(umgebung) == {ANMELDENAME: False, "jonas": True, "lena": False}
    assert _behalte(umgebung, "jonas") == 204
    assert _zurueckgekehrt(umgebung)["jonas"] is False


def test_stand_von_vor_dem_behalten_bringt_den_hinweis_zurueck(umgebung: Umgebung) -> None:
    """Eine Wiederherstellung aus der Zeit vor dem Behalten bringt ``behalten_am`` leer zurück;
    mit dem Stand kehrt die offene Entscheidung zurück (Fachkonzept 11.1)."""
    jonas = _zurueckgebracht(umgebung)
    assert _behalte(umgebung, "jonas") == 204
    assert _zurueckgekehrt(umgebung)["jonas"] is False
    with umgebung.fabrik() as session:
        session.execute(
            update(Benutzer).where(Benutzer.id == uuid.UUID(jonas)).values(behalten_am=None)
        )
        session.commit()
    assert _zurueckgekehrt(umgebung)["jonas"] is True


def test_behalten_steht_im_audit_log(umgebung: Umgebung) -> None:
    """Über den Trigger auf ``benutzer``, mit dem Feldnamen und ohne Wert (E-55).

    Ausstehende Trigger auslösen wie in test_betriebsart_api: Die Tests laufen in einer
    äußeren Transaktion, und das Audit-Log schreibt erst beim Festschreiben."""
    jonas = _zurueckgebracht(umgebung)
    assert _behalte(umgebung, "jonas") == 204
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, "", True)))
        verwalter = session.scalars(
            select(Benutzer.id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()
        eintraege = session.execute(
            select(AuditEintrag.benutzer_id, AuditEintrag.felder).where(
                AuditEintrag.entitaet_typ == "benutzer",
                AuditEintrag.entitaet_id == uuid.UUID(jonas),
                AuditEintrag.aktion == "aendern",
                AuditEintrag.felder.any_() == "behalten_am",
            )
        ).all()
        session.commit()
    assert [(b, f) for b, f in eintraege] == [(verwalter, ["behalten_am"])]
