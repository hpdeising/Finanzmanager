# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten und Umsätze in Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44, E-62, E-68).

Alle Daten sind erfunden.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.kern.sicherheit import person, schluesselbund_des_benutzers
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.module.konten.auszug.einlesen import lies_ein
from app.module.konten.auszug.plan import Auszug
from app.module.konten.auszug.revolut import VORLAGE
from app.module.konten.db import Gegenseitenantwort, Kontotyp, UmsatzZeile
from app.module.konten.gegenseiten import (
    Gegenseitenwahl,
    beantworte,
    lies_uebersicht,
    nenne_namen,
)
from app.module.konten.konten import Kontoangaben, kontenliste, lege_bankkonto_an
from app.module.konten.umsaetze import Umsatzangaben, Umsatzfilter, erfasse_umsatz, umsatzliste
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her
from tests.module.konten.revolutdatei import Auszugsbau

pytestmark = pytest.mark.usefixtures("pg_bin")

TAG = date(2025, 2, 3)


def mit_konto(instanz: Instanz) -> None:
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        konto_id = lege_bankkonto_an(
            session,
            person=wer,
            bund=bund,
            angaben=Kontoangaben(
                Kontotyp.GIRO, "Haushaltskonto", Decimal(100), TAG - timedelta(days=1)
            ),
        )
        erfasse_umsatz(
            session,
            person=wer,
            bund=bund,
            konto_id=konto_id,
            angaben=Umsatzangaben(TAG, Decimal("-9.95"), gegenueber="Musterladen"),
        )
        session.commit()


def test_konto_und_umsatz_kommen_zurueck(instanz: Instanz) -> None:
    mit_konto(instanz)
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        [konto] = kontenliste(session, person=wer, bund=bund, stichtag=TAG)
        [umsatz] = umsatzliste(session, person=wer, bund=bund, filter_=Umsatzfilter()).umsaetze
    assert (konto.name, konto.stand) == ("Haushaltskonto", Decimal("90.05"))
    assert (konto.bekannter_stand, konto.bekannt_am) == (Decimal(100), TAG - timedelta(days=1))
    assert (umsatz.gegenueber, umsatz.betrag) == ("Musterladen", Decimal("-9.95"))


def test_unterkonten_und_merkmale_kommen_zurueck(instanz: Instanz) -> None:
    """Danach erkennt das Programm denselben Auszug samt Konten und Töpfen wieder (E-78)."""
    bau = Auszugsbau(Giro="100.00").sparen("20.00", "Urlaub").zeile("-5.00")
    auszug = Auszug(VORLAGE.lies(bau.daten()))
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        assert lies_ein(session, person=wer, bund=bund, auszug=auszug).neu == 3
        vorher = kontenliste(session, person=wer, bund=bund, stichtag=date(2025, 3, 4))
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        assert kontenliste(session, person=wer, bund=bund, stichtag=date(2025, 3, 4)) == vorher
        noch_einmal = lies_ein(session, person=wer, bund=bund, auszug=auszug)
        assert (noch_einmal.neu, len(noch_einmal.konten)) == (0, 2)
        assert len(kontenliste(session, person=wer, bund=bund, stichtag=TAG)) == len(vorher) == 3


def test_eigene_konten_als_gegenseite_kommen_zurueck(instanz: Instanz) -> None:
    """Danach ordnet das Programm nach der alten Antwort weiter ein (E-80)."""
    bau = Auszugsbau(Giro="100.00").zeile("-20.00", "Auf Anlagekonto")
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        lies_ein(session, person=wer, bund=bund, auszug=Auszug(VORLAGE.lies(bau.daten())))
        for name in ("Erika Muster", "Erika Maria Muster"):
            nenne_namen(session, person=wer, bund=bund, name=name)
        [vorschlag] = lies_uebersicht(session, person=wer, bund=bund).vorschlaege
        neu = Kontoangaben(Kontotyp.SPAREN, "Anlage", waehrung="EUR")
        wahl = Gegenseitenwahl(vorschlag.hinweis.kennung, Gegenseitenantwort.KONTO, neu=neu)
        beantworte(session, person=wer, bund=bund, antwort=wahl)
        vorher = lies_uebersicht(session, person=wer, bund=bund)
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        wer = person(session, instanz.benutzer_id)
        bund = schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek)
        assert lies_uebersicht(session, person=wer, bund=bund) == vorher
        weiter = Auszugsbau("2025-04-01", Giro="80.00").zeile("-5.00", "Auf Anlagekonto").daten()
        lies_ein(session, person=wer, bund=bund, auszug=Auszug(VORLAGE.lies(weiter)))
        danach = lies_uebersicht(session, person=wer, bund=bund)
        assert (danach.vorschlaege, danach.beantwortet[0].umsaetze) == ((), 2)


def test_unlesbarer_umsatz_haelt_die_wiederherstellung_an(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Alle Texte prüfen: Mit den Kategorien gibt es mehr davon, als eine Stichprobe zieht.
    monkeypatch.setattr("app.kern.texte.bestand.STICHPROBE", 1000)
    mit_konto(instanz)
    with instanz.sitzung() as session:
        session.execute(update(UmsatzZeile).values(gegenueber=b"\x00" * 40))
        session.commit()
    datei = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, datei, nur_pruefen=True)
    assert any("umsatz.gegenueber" in befund for befund in fehler.value.befunde)
