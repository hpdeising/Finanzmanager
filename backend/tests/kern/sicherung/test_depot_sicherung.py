# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depots in Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44, E-62, E-71).

Alle Daten sind erfunden.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.kern.rhythmus import Rhythmus
from app.kern.sicherheit import person, schluesselbund_des_benutzers
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.module.depot.angaben import (
    Depotangaben,
    Kursangaben,
    Sparplanangaben,
    Vorgangsangaben,
    Wertpapierangaben,
)
from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.db import WertpapierZeile
from app.module.depot.depots import (
    erfasse_vorgaenge,
    lege_depot_an,
    lege_sparplan_an,
    lege_wertpapier_an,
    setze_kurs,
)
from app.module.depot.inhalt import lade
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")


def test_depot_kommt_mit_zurueck_und_ist_in_der_stichprobe(instanz: Instanz) -> None:
    tag = date(2025, 2, 1)
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        depot_id = lege_depot_an(session, person=wer, bund=bund, angaben=Depotangaben("Vorsorge"))
        papier = lege_wertpapier_an(
            session,
            person=wer,
            bund=bund,
            angaben=Wertpapierangaben("ZZ00TESTWLT0", "Welt-Fonds", Wertpapierart.ETF),
        )
        kauf = Vorgangsangaben(
            Vorgangsart.KAUF,
            tag,
            papier,
            stueck=Decimal("2.5"),
            betrag=Decimal("100.00"),
            notiz="gespart",
        )
        erfasse_vorgaenge(session, person=wer, bund=bund, depot_id=depot_id, angaben=[kauf])
        setze_kurs(session, person=wer, wertpapier_id=papier, angaben=Kursangaben(tag, Decimal(44)))
        plan = Sparplanangaben(papier, Decimal(25), Rhythmus.MONATLICH, tag)
        lege_sparplan_an(session, person=wer, depot_id=depot_id, angaben=plan)
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        [depot] = lade(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            stichtag=tag,
        )
        assert (depot.id, depot.name, depot.kurswert) == (depot_id, "Vorsorge", Decimal(110))
        assert depot.vorgaenge[0].notiz == "gespart"
        assert depot.sparplaene[0].wertpapier.name == "Welt-Fonds"
        session.execute(update(WertpapierZeile).values(name=b"\x00" * 40))
        session.commit()
    unlesbar = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0 + timedelta(days=1),
    ).pfad
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, unlesbar, nur_pruefen=True)
    assert any("wertpapier.name" in befund for befund in fehler.value.befunde)
