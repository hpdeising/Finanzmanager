# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Forderungen in Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44, E-62, E-70).

Alle Daten sind erfunden.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.kern.mcp.server import lade_stammdaten
from app.kern.sicherheit import person, schluesselbund_des_benutzers
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.module.forderungen.angaben import (
    Bestandteilangaben,
    Forderungsangaben,
    Schuldnerangaben,
)
from app.module.forderungen.db import Schuldner
from app.module.forderungen.forderungen import (
    erfasse_zahlung,
    lege_forderung_an,
    lege_schuldner_an,
)
from app.module.forderungen.inhalt import lade, rechne
from app.rechenwerk import Bestandteilart, Zahlung
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")


def test_forderung_kommt_mit_zurueck_und_ist_in_der_stichprobe(instanz: Instanz) -> None:
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        schuldner_id = lege_schuldner_an(
            session, person=wer, bund=bund, angaben=Schuldnerangaben("Max Muster")
        )
        forderung_id = lege_forderung_an(
            session,
            person=wer,
            bund=bund,
            angaben=Forderungsangaben(schuldner_id, "Darlehen Fahrrad"),
            bestandteile=[
                Bestandteilangaben(
                    Bestandteilart.HAUPTFORDERUNG,
                    Decimal("500.00"),
                    entstanden_am=date(2025, 2, 1),
                )
            ],
        )
        erfasse_zahlung(
            session,
            person=wer,
            forderung_id=forderung_id,
            zahlung=Zahlung(date(2025, 5, 1), Decimal("100.00")),
        )
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        [inhalt] = lade(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
        assert (inhalt.id, inhalt.schuldner.name, inhalt.bezeichnung) == (
            forderung_id,
            "Max Muster",
            "Darlehen Fahrrad",
        )
        assert rechne(inhalt, date(2025, 6, 30), lade_stammdaten()).offen == Decimal("400.00")
        session.execute(update(Schuldner).values(name=b"\x00" * 40))
        session.commit()
    unlesbar = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0 + timedelta(days=1),
    ).pfad
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, unlesbar, nur_pruefen=True)
    assert any("schuldner.name" in befund for befund in fehler.value.befunde)
