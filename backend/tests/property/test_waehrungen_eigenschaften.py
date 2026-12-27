# SPDX-License-Identifier: AGPL-3.0-or-later
"""Je Währung ist die Summe aller Postings null (Fachkonzept Kap. 4.2, 5.9, 12; E-77).

hypothesis erzeugt eine beliebige Folge von Umsätzen, Umbuchungen und Umtauschen, mit und ohne
Gebühr, wieder getrennt oder storniert, auf Konten in Euro, Dollar, Yen und Dinar.
"""

import secrets
from collections import defaultdict
from contextlib import suppress
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, func, select, text

from app.kern.ledger import Konto, Posting
from app.kern.sicherheit import Schluesselbund, person
from app.module.konten.db import Bankkonto, Kategorierichtung, Kontotyp, Umbuchung, UmsatzZeile
from app.module.konten.db import Umsatzstand as Stand
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError
from app.module.konten.kategorien import kategorienliste
from app.module.konten.konten import Kontoangaben, lege_bankkonto_an
from app.module.konten.umsaetze import (
    Umsatzangaben,
    bilde_umbuchung,
    erfasse_umsatz,
    loese_zuordnung,
    storniere_umsatz,
)
from app.module.konten.verknuepfung import Gebuehr
from tests.datenbank import DB_EINSTELLUNGEN, roh_haushalt, sitzung_mit_rollback
from tests.datenbank import person as roh_person
from tests.property.test_konten_eigenschaften import ANFANG

# Zwei Eurokonten, damit auch gewöhnliche Umbuchungen vorkommen; je Konto zwei Beträge.
KONTEN = (
    ("EUR", ("5.00", "12.34")),
    ("EUR", ("5.00", "0.01")),
    ("USD", ("5.00", "99.99")),
    ("JPY", ("5", "1500")),
    ("KWD", ("5.000", "1.234")),
)
schritte = st.lists(
    st.tuples(
        st.sampled_from(["umsatz", "umsatz", "verbinden", "mit_gebuehr", "loesen", "stornieren"]),
        st.integers(0, len(KONTEN) - 1),
        st.integers(0, 30),
        st.sampled_from(["1", "0.01", "5", "0.001"]).map(Decimal),
    ),
    max_size=16,
)


@given(folge=schritte)
@DB_EINSTELLUNGEN
def test_summe_je_waehrung_ist_null(
    app_engine: Engine, folge: list[tuple[str, int, int, Decimal]]
) -> None:
    with sitzung_mit_rollback(app_engine) as session:
        haushalt_id = roh_haushalt(session)
        wer = person(session, roh_person(session, haushalt_id))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        konten = [
            lege_bankkonto_an(
                session,
                person=wer,
                bund=bund,
                angaben=Kontoangaben(Kontotyp.GIRO, "Muster", waehrung=waehrung),
            )
            for waehrung, _ in KONTEN
        ]
        ausgabe = next(
            k.id
            for k in kategorienliste(session, person=wer, bund=bund)
            if k.richtung is Kategorierichtung.AUSGABE
        )
        for art, stelle, nummer, gebuehr in folge:
            if art == "umsatz":
                betrag = Decimal(KONTEN[stelle][1][nummer // 2 % 2]) * (1 if nummer % 2 else -1)
                erfasse_umsatz(
                    session,
                    person=wer,
                    bund=bund,
                    konto_id=konten[stelle],
                    angaben=Umsatzangaben(ANFANG, betrag),
                )
                continue
            gebucht = session.scalars(
                select(UmsatzZeile.id)
                .where(UmsatzZeile.stand == Stand.GEBUCHT.value)
                .order_by(UmsatzZeile.id)
            ).all()
            if not gebucht:
                continue
            eins, zwei = (gebucht[n % len(gebucht)] for n in (nummer, nummer // 2))
            with suppress(NichtMoeglichError, EingabeUngueltigError):
                if art == "loesen":
                    loese_zuordnung(session, person=wer, umsatz_id=eins)
                elif art == "stornieren":
                    storniere_umsatz(session, person=wer, umsatz_id=eins)
                else:
                    bilde_umbuchung(
                        session,
                        person=wer,
                        umsatz_id=eins,
                        gegenumsatz_id=zwei,
                        gebuehr=Gebuehr(gebuehr, ausgabe) if art == "mit_gebuehr" else None,
                    )
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))  # die Prüfungen der Datenbank

        summen: dict[str, Decimal] = defaultdict(Decimal)
        for waehrung, rolle, summe in session.execute(
            select(Konto.waehrung, Konto.rolle, func.sum(Posting.betrag))
            .join(Posting, Posting.konto_id == Konto.id)
            .where(Konto.haushalt_id == haushalt_id)
            .group_by(Konto.waehrung, Konto.rolle)
        ):
            summen[waehrung] += summe
            # Umgebucht wird nur innerhalb einer Währung, getauscht nur zwischen zweien.
            assert rolle != "konten.umbuchung" or summe == 0
        assert not any(summen.values()), summen
        for ab, zu, enthalten in session.execute(
            select(Umbuchung.abgang_id, Umbuchung.zugang_id, Umbuchung.gebuehr)
        ):
            waehrungen = {
                session.get_one(Bankkonto, session.get_one(UmsatzZeile, u).bankkonto_id).waehrung
                for u in (ab, zu)
            }
            assert enthalten is None or len(waehrungen) == 2
