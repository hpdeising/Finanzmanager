# SPDX-License-Identifier: AGPL-3.0-or-later
"""Der Stand eines Kontos ist Anfangsbestand plus gebuchte Umsätze (Fachkonzept 4.2, 8, 12; E-68).

hypothesis erzeugt eine beliebige Folge von Schritten: erfassen, stornieren, korrigieren, eine
Datei einlesen, über Dubletten entscheiden und den Anfangsbestand ändern. Nach jedem Schritt
stimmt der Saldo im Buchungskern mit der Summe der gebuchten Umsätze überein, und Einnahmen,
Ausgaben und Eröffnung erklären ihn vollständig.
"""

import secrets
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from random import Random

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.kern.import_ import Format, Richtung, Umsatz
from app.kern.ledger import Konto, Posting, salden
from app.kern.sicherheit import Person, Schluesselbund, person
from app.kern.zeit import heute
from app.module.konten.auszug import Auszug
from app.module.konten.db import (
    Bankkonto,
    Kategorierichtung,
    Kontotyp,
    Umbuchung,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.einlesen import lies_ein, zeige_vorschau
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError
from app.module.konten.kategorien import Kategorieteil, kategorienliste
from app.module.konten.konten import Kontoangaben, aendere_bankkonto, lege_bankkonto_an
from app.module.konten.monat import monatsuebersicht
from app.module.konten.umsaetze import (
    Umsatzangaben,
    bilde_umbuchung,
    entscheide_dublette,
    erfasse_umsatz,
    korrigiere_umsatz,
    loese_zuordnung,
    setze_kategorien,
    storniere_umsatz,
)
from tests.datenbank import DB_EINSTELLUNGEN, roh_haushalt, sitzung_mit_rollback
from tests.datenbank import person as roh_person

ANFANG = date(2025, 1, 1)
SPAET = date(2099, 1, 1)
# Wenige Werte, damit gleiche Umsätze und damit Dubletten oft vorkommen.
betraege = st.sampled_from(["-5.00", "-0.01", "5.00", "1234.56"]).map(Decimal)
tage = st.integers(0, 2).map(lambda n: ANFANG + timedelta(days=n))
schritte = st.lists(
    st.tuples(
        st.sampled_from(["erfassen", "stornieren", "korrigieren", "einlesen", "keine", "anfang"]),
        betraege,
        tage,
        st.integers(0, 20),
    ),
    max_size=12,
)


@dataclass
class Welt:
    session: Session
    benutzer_id: uuid.UUID
    bund: Schluesselbund
    konto_id: uuid.UUID

    def zeilen(self, *staende: Umsatzstand) -> list[UmsatzZeile]:
        return list(
            self.session.scalars(
                select(UmsatzZeile)
                .where(UmsatzZeile.stand.in_([s.value for s in staende]))
                .order_by(UmsatzZeile.buchungstag, UmsatzZeile.id)
            )
        )


def _angaben(anfang: Decimal) -> Kontoangaben:
    return Kontoangaben(Kontotyp.GIRO, "Muster", anfang, ANFANG)


def _schritt(welt: Welt, art: str, betrag: Decimal, tag: date, nummer: int) -> None:
    session, bund = welt.session, welt.bund
    wer = person(session, welt.benutzer_id)
    if art == "erfassen":
        erfasse_umsatz(
            session,
            person=wer,
            bund=bund,
            konto_id=welt.konto_id,
            angaben=Umsatzangaben(tag, betrag),
        )
    elif art == "einlesen":
        richtung = Richtung.GUTSCHRIFT if betrag > 0 else Richtung.BELASTUNG
        umsatz = Umsatz(tag, None, abs(betrag), richtung, None, None, "Zweck")
        lies_ein(
            session,
            person=wer,
            bund=bund,
            konto_id=welt.konto_id,
            auszug=Auszug([umsatz] * (nummer % 3 + 1), Format.CAMT053),
        )
    elif art == "anfang":
        aendere_bankkonto(
            session, person=wer, bund=bund, konto_id=welt.konto_id, angaben=_angaben(betrag)
        )
    elif art == "keine":
        if offen := welt.zeilen(Umsatzstand.MOEGLICHE_DUBLETTE, Umsatzstand.DUBLETTE):
            entscheide_dublette(
                session,
                person=wer,
                umsatz_id=offen[nummer % len(offen)].id,
                ist_dublette=nummer % 2 == 0,
            )
    elif gebucht := welt.zeilen(Umsatzstand.GEBUCHT):
        ziel = gebucht[nummer % len(gebucht)].id
        if art == "stornieren":
            storniere_umsatz(session, person=wer, umsatz_id=ziel)
        else:
            korrigiere_umsatz(
                session,
                person=wer,
                bund=bund,
                umsatz_id=ziel,
                angaben=Umsatzangaben(tag, betrag),
            )


def _rollen(session: Session, haushalt_id: uuid.UUID) -> dict[str, Decimal]:
    zeilen = session.execute(
        select(Konto.rolle, func.sum(Posting.betrag))
        .join(Posting, Posting.konto_id == Konto.id)
        .where(Konto.haushalt_id == haushalt_id)
        .group_by(Konto.rolle)
    ).all()
    return {zeile[0]: zeile[1] for zeile in zeilen}


@given(folge=schritte, anfang=betraege)
@DB_EINSTELLUNGEN
def test_stand_ist_die_summe_der_gebuchten_umsaetze(
    app_engine: Engine,
    folge: list[tuple[str, Decimal, date, int]],
    anfang: Decimal,
) -> None:
    with sitzung_mit_rollback(app_engine) as session:
        haushalt_id = roh_haushalt(session)
        benutzer_id = roh_person(session, haushalt_id)
        bund = Schluesselbund(1, secrets.token_bytes(32))
        konto_id = lege_bankkonto_an(
            session, person=person(session, benutzer_id), bund=bund, angaben=_angaben(anfang)
        )
        welt = Welt(session, benutzer_id, bund, konto_id)
        for art, betrag, tag, nummer in folge:
            _schritt(welt, art, betrag, tag, nummer)
            konto = session.get_one(Bankkonto, konto_id)
            gebucht = [z.betrag for z in welt.zeilen(Umsatzstand.GEBUCHT)]
            stand = salden(session, konto_ids=[konto.konto_id], stichtag=SPAET)[konto.konto_id]
            assert stand == konto.anfangsbestand + sum(gebucht, Decimal(0))
            rollen = _rollen(session, haushalt_id)
            assert -rollen.get("konten.eroeffnung", Decimal(0)) == konto.anfangsbestand
            assert -rollen.get("konten.einnahmen", Decimal(0)) == sum(b for b in gebucht if b > 0)
            assert -rollen.get("konten.ausgaben", Decimal(0)) == sum(b for b in gebucht if b < 0)


@given(cent=st.lists(st.integers(1, 100_000), min_size=1, max_size=5), ausgabe=st.booleans())
@DB_EINSTELLUNGEN
def test_kategorien_ergeben_den_betrag_und_die_monatssumme(
    app_engine: Engine, cent: list[int], *, ausgabe: bool
) -> None:
    """Beliebig aufgeteilt: Die Teile ergeben den Umsatz, ihre Summen den Monat."""
    zeichen = -1 if ausgabe else 1
    betraege = [Decimal(zeichen * c) / 100 for c in cent]
    richtung = Kategorierichtung.AUSGABE if ausgabe else Kategorierichtung.EINNAHME
    with sitzung_mit_rollback(app_engine) as session:
        benutzer_id = roh_person(session, roh_haushalt(session))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        wer = person(session, benutzer_id)
        konto_id = lege_bankkonto_an(session, person=wer, bund=bund, angaben=_angaben(Decimal(0)))
        umsatz_id = erfasse_umsatz(
            session,
            person=wer,
            bund=bund,
            konto_id=konto_id,
            angaben=Umsatzangaben(ANFANG, sum(betraege, Decimal(0))),
        )
        ids = [
            k.id for k in kategorienliste(session, person=wer, bund=bund) if k.richtung is richtung
        ]
        teile = [Kategorieteil(k, b) for k, b in zip(ids, betraege, strict=False)]
        setze_kategorien(session, person=wer, umsatz_id=umsatz_id, teile=teile)
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))  # die Prüfung der Datenbank
        uebersicht = monatsuebersicht(session, person=wer, bund=bund, monat=ANFANG)
        gesamt = uebersicht.ausgaben if ausgabe else uebersicht.einnahmen
        assert gesamt == sum(z.betrag for z in uebersicht.zeilen) == abs(sum(betraege, Decimal(0)))


@given(
    folge=st.lists(
        st.tuples(
            st.sampled_from(["umsatz", "umbuchen", "loesen", "stornieren"]),
            st.sampled_from([0, 1]),
            st.integers(0, 20),
        ),
        max_size=14,
    )
)
@DB_EINSTELLUNGEN
def test_umbuchungen_gleichen_sich_immer_aus(
    app_engine: Engine, folge: list[tuple[str, int, int]]
) -> None:
    """Kap. 4.2: „Umbuchungen“ steht nach jeder Folge von Schritten auf null, und jeder gebuchte
    Umsatz ist genau eines: Einnahme oder Ausgabe oder eine Seite einer Umbuchung."""
    with sitzung_mit_rollback(app_engine) as session:
        haushalt_id = roh_haushalt(session)
        benutzer_id = roh_person(session, haushalt_id)
        bund = Schluesselbund(1, secrets.token_bytes(32))
        wer = person(session, benutzer_id)
        konten = [
            lege_bankkonto_an(session, person=wer, bund=bund, angaben=_angaben(Decimal(0)))
            for _ in range(2)
        ]
        welt = Welt(session, benutzer_id, bund, konten[0])
        for art, seite, nummer in folge:
            gebucht = welt.zeilen(Umsatzstand.GEBUCHT)
            if art == "umsatz":
                betrag = Decimal(5 if nummer % 2 else -5)
                erfasse_umsatz(
                    session,
                    person=wer,
                    bund=bund,
                    konto_id=konten[seite],
                    angaben=Umsatzangaben(ANFANG, betrag),
                )
            elif gebucht:
                eins, zwei = (gebucht[n % len(gebucht)].id for n in (nummer, nummer // 2))
                with suppress(NichtMoeglichError, EingabeUngueltigError):
                    if art == "umbuchen":
                        bilde_umbuchung(session, person=wer, umsatz_id=eins, gegenumsatz_id=zwei)
                    elif art == "loesen":
                        loese_zuordnung(session, person=wer, umsatz_id=eins)
                    else:
                        storniere_umsatz(session, person=wer, umsatz_id=eins)
            rollen = _rollen(session, haushalt_id)
            assert rollen.get("konten.umbuchung", Decimal(0)) == 0
            umgebucht = set(session.scalars(select(Umbuchung.abgang_id))) | set(
                session.scalars(select(Umbuchung.zugang_id))
            )
            frei = [z.betrag for z in welt.zeilen(Umsatzstand.GEBUCHT) if z.id not in umgebucht]
            assert -rollen.get("konten.einnahmen", Decimal(0)) == sum(b for b in frei if b > 0)
            assert -rollen.get("konten.ausgaben", Decimal(0)) == sum(b for b in frei if b < 0)


@given(
    zeilen=st.lists(
        st.tuples(st.integers(-4, 3), betraege), min_size=1, max_size=8, unique_by=lambda z: z
    ),
    reihenfolge=st.randoms(use_true_random=False),
    schnitte=st.lists(st.integers(1, 7), max_size=3),
    bekannt=st.one_of(st.none(), betraege),
)
@DB_EINSTELLUNGEN
def test_reihenfolge_des_einlesens_ist_gleichgueltig(
    app_engine: Engine,
    zeilen: list[tuple[int, Decimal]],
    reihenfolge: Random,
    schnitte: list[int],
    bekannt: Decimal | None,
) -> None:
    """Kap. 5.8, 12 (E-76): Dieselben Umsätze, beliebig auf Dateien und auf die Hand verteilt,
    ergeben denselben Beginn, Anfangsbestand und Stand an jedem Tag. Die Vorschau nennt vorher
    dieselben Werte wie das Ergebnis."""
    geordnet = sorted(zeilen)
    gemischt = list(zeilen)
    reihenfolge.shuffle(gemischt)
    grenzen = [0, *sorted({s for s in schnitte if s < len(gemischt)}), len(gemischt)]
    stapel = [gemischt[a:b] for a, b in pairwise(grenzen)]
    ergebnisse = [_lies_in_stapeln(app_engine, wahl, bekannt) for wahl in ([geordnet], stapel)]
    assert ergebnisse[0] == ergebnisse[1]
    beginn, _, staende = ergebnisse[0]
    tage_der_umsaetze = {ANFANG + timedelta(days=n) for n, _ in zeilen}
    assert beginn == min(tage_der_umsaetze | (set() if bekannt is None else {ANFANG}))
    if bekannt is not None:
        assert staende[ANFANG] == bekannt


def _lies_in_stapeln(
    app_engine: Engine, stapel: list[list[tuple[int, Decimal]]], bekannt: Decimal | None
) -> tuple[date, Decimal, dict[date, Decimal]]:
    with sitzung_mit_rollback(app_engine) as session:
        wer = person(session, roh_person(session, roh_haushalt(session)))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        angaben = Kontoangaben(
            Kontotyp.GIRO, "Muster", bekannt, None if bekannt is None else ANFANG
        )
        konto_id = lege_bankkonto_an(session, person=wer, bund=bund, angaben=angaben)
        konto = session.get_one(Bankkonto, konto_id)
        for nummer, zeilen in enumerate(stapel):
            if nummer % 2:
                for n, betrag in zeilen:
                    erfasse_umsatz(
                        session,
                        person=wer,
                        bund=bund,
                        konto_id=konto_id,
                        angaben=Umsatzangaben(ANFANG + timedelta(days=n), betrag),
                    )
                continue
            auszug = Auszug(
                [
                    Umsatz(
                        ANFANG + timedelta(days=n),
                        None,
                        abs(betrag),
                        Richtung.GUTSCHRIFT if betrag > 0 else Richtung.BELASTUNG,
                        None,
                        None,
                        f"Zweck {n}",
                    )
                    for n, betrag in zeilen
                ],
                Format.CAMT053,
            )
            plan = zeige_vorschau(session, person=wer, bund=bund, konto_id=konto_id, auszug=auszug)
            lies_ein(session, person=wer, bund=bund, konto_id=konto_id, auszug=auszug)
            session.refresh(konto)
            assert (plan.nachher.anfang_am, plan.nachher.anfangsbestand) == (
                konto.anfang_am,
                konto.anfangsbestand,
            )
            stand = salden(session, konto_ids=[konto.konto_id], stichtag=heute())
            assert plan.nachher.stand_heute == stand[konto.konto_id]
            _bestaetige_als_eigene(session, wer, konto_id)
        tage_ = [ANFANG + timedelta(days=n) for n in range(-6, 6)]
        staende = {
            tag: salden(session, konto_ids=[konto.konto_id], stichtag=tag)[konto.konto_id]
            for tag in tage_
        }
        return konto.anfang_am, konto.anfangsbestand, staende


def _bestaetige_als_eigene(session: Session, wer: Person, konto_id: uuid.UUID) -> None:
    """Alle Umsätze sind verschieden; was einem von Hand erfassten ähnelt, ist keine Dublette."""
    for umsatz_id in session.scalars(
        select(UmsatzZeile.id).where(
            UmsatzZeile.bankkonto_id == konto_id,
            UmsatzZeile.stand == Umsatzstand.MOEGLICHE_DUBLETTE.value,
        )
    ).all():
        entscheide_dublette(session, person=wer, umsatz_id=umsatz_id, ist_dublette=False)
