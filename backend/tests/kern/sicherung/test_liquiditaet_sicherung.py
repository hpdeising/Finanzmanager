# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand und Posten der Liquidität in Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44,
E-61, E-62, E-69).

Das Modul Liquidität meldet seine Texte beim Kern an; die Stichprobe der Wiederherstellung
öffnet sie wie die Texte des Moduls Verbindlichkeiten. Alle Daten sind erfunden.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.kern.rhythmus import Rhythmus
from app.kern.sicherheit import person, schluesselbund_des_benutzers
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.module.liquiditaet import Standangaben, lege_stand_an, staende
from app.module.liquiditaet.db import (
    Liquiditaetsposten,
    Liquiditaetsstand,
    Postenrichtung,
)
from app.module.liquiditaet.posten import Postenangaben, lege_posten_an, posten
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")

ANGABEN = Standangaben(
    stichtag=date(2026, 11, 30),
    pfaendbares_einkommen=Decimal("350.25"),
    notiz="erfundene Notiz zum Stand",
)


def mit_stand(instanz: Instanz) -> uuid.UUID:
    with instanz.sitzung() as session:
        stand_id = lege_stand_an(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            angaben=ANGABEN,
        )
        session.commit()
    return stand_id


def test_notiz_kommt_mit_zurueck(instanz: Instanz) -> None:
    mit_stand(instanz)
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        [stand] = staende(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
    assert (stand.werte.stichtag, stand.werte.pfaendbares_einkommen) == (
        ANGABEN.stichtag,
        ANGABEN.pfaendbares_einkommen,
    )
    assert (stand.notiz, stand.notiz_nicht_lesbar) == (ANGABEN.notiz, False)


def test_unlesbare_notiz_haelt_die_wiederherstellung_an(instanz: Instanz) -> None:
    """Die Stichprobe erfasst die Notiz: Ist sie der einzige Text, wird sie geöffnet."""
    stand_id = mit_stand(instanz)
    with instanz.sitzung() as session:
        session.execute(update(Liquiditaetsstand).values(notiz=b"\x00" * 40))
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, datei, nur_pruefen=True)
    befund = (
        f"Der Text liquiditaetsstand.notiz der Zeile {stand_id} lässt sich nicht entschlüsseln."
    )
    assert befund in fehler.value.befunde


def mit_posten(instanz: Instanz) -> uuid.UUID:
    with instanz.sitzung() as session:
        posten_id = lege_posten_an(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            angaben=Postenangaben(
                "Miete Musterweg",
                Postenrichtung.AUSGABE,
                Decimal("650.25"),
                Rhythmus.WOECHENTLICH,
                date(2026, 1, 1),
            ),
        )
        session.commit()
    return posten_id


def test_posten_kommt_mit_zurueck_und_ist_in_der_stichprobe(instanz: Instanz) -> None:
    posten_id = mit_posten(instanz)
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        [zeile] = posten(
            session,
            person=person(session, instanz.benutzer_id),
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
        assert (zeile.id, zeile.bezeichnung, zeile.betrag, zeile.rhythmus) == (
            posten_id,
            "Miete Musterweg",
            Decimal("650.25"),
            Rhythmus.WOECHENTLICH,
        )
        session.execute(update(Liquiditaetsposten).values(bezeichnung=b"\x00" * 40))
        session.commit()
    unlesbar = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0 + timedelta(days=1),
    ).pfad
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, unlesbar, nur_pruefen=True)
    assert any("liquiditaet_posten.bezeichnung" in befund for befund in fehler.value.befunde)
