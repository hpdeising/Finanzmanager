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

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.kern.import_ import Format, Richtung, Umsatz
from app.kern.ledger import Konto, Posting, salden
from app.kern.sicherheit import Schluesselbund, person
from app.module.konten.db import (
    Bankkonto,
    Kategorierichtung,
    Kontotyp,
    Umbuchung,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.einlesen import lies_ein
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
            umsaetze=[umsatz] * (nummer % 3 + 1),
            dateiformat=Format.CAMT053,
            schlusssaldo=None,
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
