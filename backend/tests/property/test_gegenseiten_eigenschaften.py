# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keine Antwort zu einem eigenen Konto als Gegenseite ändert den Stand eines vorhandenen Kontos,
und jeder Umsatz zählt höchstens einmal (Fachkonzept Kap. 5.10, 12; E-80).

hypothesis erzeugt Umsätze mit und ohne feste Texte auf zwei Konten, beantwortet die Vorschläge in
beliebiger Reihenfolge und nimmt Antworten zurück. Alle Daten sind erfunden.
"""

import secrets
import uuid
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.kern.ledger import Konto, Posting, salden
from app.kern.sicherheit import Schluesselbund, person
from app.module.konten.buchung import Weise
from app.module.konten.db import (
    Bankkonto,
    Gegenseite,
    Gegenseitenantwort,
    Kontotyp,
    Umbuchung,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import NichtMoeglichError
from app.module.konten.gegenseiten import (
    Gegenseitenwahl,
    beantworte,
    lies_uebersicht,
    nimm_zurueck,
)
from app.module.konten.konten import Kontoangaben, lege_bankkonto_an
from app.module.konten.umsaetze import Umsatzangaben, erfasse_umsatz, ordne_als_umschichtung_ein
from tests.datenbank import DB_EINSTELLUNGEN, roh_haushalt, sitzung_mit_rollback
from tests.datenbank import person as roh_person

TAG = date(2025, 3, 3)
SPAET = date(2099, 1, 1)
TEXTE = ("Auf Anlagekonto", "Von Anlagekonto", "To Robo portfolio", "Musterladen")
zeilen = st.lists(
    st.tuples(
        st.integers(0, 1),  # Konto
        st.sampled_from(["-5.00", "5.00", "-7.50", "7.50"]),
        st.sampled_from(TEXTE),
        st.integers(0, 7),
        st.booleans(),  # schon Umschichtung
    ),
    min_size=1,
    max_size=10,
)
schritte = st.lists(
    st.tuples(
        st.sampled_from(["neu", "vorhanden", "umschichtung", "fremd", "zurueck"]),
        st.integers(0, 5),
        st.booleans(),
    ),
    min_size=1,
    max_size=6,
)


@given(zeilen=zeilen, schritte=schritte)
@DB_EINSTELLUNGEN
def test_kein_stand_aendert_sich_und_nichts_zaehlt_doppelt(
    app_engine: Engine,
    zeilen: list[tuple[int, str, str, int, bool]],
    schritte: list[tuple[str, int, bool]],
) -> None:
    with sitzung_mit_rollback(app_engine) as session:
        wer = person(session, roh_person(session, roh_haushalt(session)))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        konten = [
            lege_bankkonto_an(
                session,
                person=wer,
                bund=bund,
                angaben=Kontoangaben(Kontotyp.GIRO, name, Decimal(100), TAG - timedelta(days=1)),
            )
            for name in ("Eins", "Zwei")
        ]
        for konto, betrag, gegenueber, tage, umgeschichtet in zeilen:
            umsatz_id = erfasse_umsatz(
                session,
                person=wer,
                bund=bund,
                konto_id=konten[konto],
                angaben=Umsatzangaben(
                    TAG + timedelta(days=tage), Decimal(betrag), gegenueber=gegenueber
                ),
            )
            if umgeschichtet:
                ordne_als_umschichtung_ein(session, person=wer, umsatz_ids=[umsatz_id])
        vorher = _staende(session, konten)
        weisen = _haushalt(session)
        for art, wahl, mitnehmen in schritte:
            uebersicht = lies_uebersicht(session, person=wer, bund=bund)
            if art == "zurueck":
                if uebersicht.beantwortet:
                    eintrag = uebersicht.beantwortet[wahl % len(uebersicht.beantwortet)]
                    nimm_zurueck(session, person=wer, gegenseite_id=eintrag.id)
            elif uebersicht.vorschlaege:
                vorschlag = uebersicht.vorschlaege[wahl % len(uebersicht.vorschlaege)]
                neu = Kontoangaben(Kontotyp.SPAREN, "Neu", waehrung="EUR")
                antwort = Gegenseitenwahl(
                    vorschlag.hinweis.kennung,
                    Gegenseitenantwort.KONTO
                    if art in ("neu", "vorhanden")
                    else Gegenseitenantwort(art),
                    neu=neu if art == "neu" else None,
                    konto=konten[wahl % 2] if art == "vorhanden" else None,
                    mitnehmen=mitnehmen,
                )
                try:
                    beantworte(session, person=wer, bund=bund, antwort=antwort)
                except NichtMoeglichError:  # Alle Umsätze stehen selbst auf dem Konto.
                    session.expire_all()
                    return
            assert _staende(session, konten) == vorher
            _pruefe(session, len(zeilen))
        for eintrag in lies_uebersicht(session, person=wer, bund=bund).beantwortet:
            nimm_zurueck(session, person=wer, gegenseite_id=eintrag.id)
        # Ganz zurückgenommen gilt wieder genau, was vorher galt.
        assert _staende(session, konten) == vorher
        assert _haushalt(session) == weisen
        assert len(session.scalars(select(Bankkonto.id)).all()) == 2
        assert session.scalars(select(Gegenseite.id)).all() == []
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def _staende(session: Session, konten: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    zeilen = session.scalars(select(Bankkonto).where(Bankkonto.id.in_(konten))).all()
    stand = salden(session, konto_ids=[k.konto_id for k in zeilen], stichtag=SPAET)
    return {k.id: stand[k.konto_id] for k in zeilen}


def _haushalt(session: Session) -> dict[str, Decimal]:
    return {
        rolle: summe
        for rolle, summe in session.execute(
            select(Konto.rolle, func.sum(Posting.betrag))
            .join(Posting, Posting.konto_id == Konto.id)
            .group_by(Konto.rolle)
        )
        if summe
    }


def _pruefe(session: Session, anzahl: int) -> None:
    """Jeder Umsatz ist entweder Einnahme oder Ausgabe, Umschichtung oder eine Seite genau einer
    Umbuchung; für das Konto der Gegenseite gibt es keinen."""
    umsaetze = session.scalars(
        select(UmsatzZeile).where(UmsatzZeile.stand == Umsatzstand.GEBUCHT.value)
    ).all()
    assert len(umsaetze) == anzahl
    paare = session.scalars(select(Umbuchung)).all()
    seiten = Counter(s for p in paare for s in (p.abgang_id, p.zugang_id))
    assert set(seiten.values()) <= {1}
    for u in umsaetze:
        assert not (u.umgeschichtet and u.id in seiten)
    erwartet: Counter[str] = Counter()
    for u in umsaetze:
        if u.id in seiten:
            continue
        weise = Weise.UMSCHICHTUNG if u.umgeschichtet else Weise.HAUSHALT
        erwartet[weise.name] += int(u.betrag * 100)
    ist = _haushalt(session)
    haushalt = ist.get("konten.einnahmen", Decimal(0)) + ist.get("konten.ausgaben", Decimal(0))
    assert -int(haushalt * 100) == erwartet[Weise.HAUSHALT.name]
    assert -int(ist.get("konten.umschichtung", Decimal(0)) * 100) == erwartet["UMSCHICHTUNG"]
    assert not ist.get("konten.umbuchung")
