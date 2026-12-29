# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand eines Geldmarktfonds = Zugänge minus Abgänge plus Nettozinsen, gleich, an welchen Stellen
die Datei zeitlich geteilt ist und in welcher Reihenfolge die Teile eingelesen werden (Fachkonzept
Kap. 5.11, 12; E-84). Fonds, Beträge und ISIN sind erfunden."""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Any

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.kern.ledger import salden
from app.kern.sicherheit import Schluesselbund, person
from app.module.konten.auszug.einlesen import lies_ein
from app.module.konten.auszug.geldmarkt import VORLAGE
from app.module.konten.auszug.plan import Auszug
from app.module.konten.db import Bankkonto
from app.module.konten.entwicklung import Entwicklung, Fondszeitraum, entwicklung
from tests.datenbank import DB_EINSTELLUNGEN, roh_haushalt, sitzung_mit_rollback
from tests.datenbank import person as roh_person
from tests.module.konten.geldmarktdatei import Fondsbau

SPAET = date(2099, 1, 1)
NULL = Decimal(0)
GEBUEHR = Decimal("0.0012")
VIEL = Decimal("100000.00")

schritte = st.lists(
    st.tuples(
        st.sampled_from(["kauf", "verkauf", "zins", "wiederanlage", "auszahlung", "offen"]),
        st.integers(1, 9),
    ),
    min_size=1,
    max_size=14,
)


@dataclass
class Lauf:
    """Die ganze Datei mit dem, was herauskommen muss, gerechnet ohne das Programm."""

    bau: Fondsbau = field(default_factory=lambda: Fondsbau().kauf(str(VIEL)))
    schnitte: list[int] = field(default_factory=list[int])
    """Vor welchen Zeilen sich die Datei teilen lässt."""
    zugaenge: Decimal = VIEL
    abgaenge: Decimal = NULL
    netto: Decimal = NULL

    def teilbar(self) -> None:
        self.schnitte.append(len(self.bau.zeilen))

    def schritt(self, art: str, n: int) -> None:
        # Käufe und Verkäufe in vollen Euro, Erträge in Cent: So ist jede Wiederanlage eindeutig.
        voll, cent = Decimal(f"{n}.00"), Decimal(n) / 100
        self.teilbar()
        if art == "kauf":
            self.bau.kauf(str(voll))
            self.zugaenge += voll
        elif art == "verkauf":
            self.bau.verkauf(str(voll))
            self.abgaenge += voll
        elif art == "zins":
            self.bau.zins(str(cent + GEBUEHR), str(GEBUEHR))
            self.netto += cent
        elif art == "auszahlung":
            self.bau.ausgezahlt(str(cent))
            self.abgaenge += cent
        else:
            self.bau.reinvestiert(str(cent))
            self.teilbar()
            if n % 3:
                self.bau.tag_spaeter(n % 3)
            if art == "wiederanlage":
                self.bau.kauf(str(cent))
            else:
                self.bau.ausgezahlt(str(cent))
                self.abgaenge += cent
        self.bau.tag_spaeter()


def _lies_teile(engine: Engine, teile: list[bytes]) -> tuple[Decimal, Entwicklung]:
    with sitzung_mit_rollback(engine) as session:
        wer = person(session, roh_person(session, roh_haushalt(session)))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        for teil in teile:
            lies_ein(session, person=wer, bund=bund, auszug=Auszug(VORLAGE.lies(teil)))
        konto = session.scalars(select(Bankkonto)).one()
        return _stand(session, konto.konto_id), entwicklung(
            session,
            person=wer,
            konto_id=konto.id,
            zeitraum=Fondszeitraum.GESAMT,
            stichtag=SPAET,
        )


def _stand(session: Session, konto_id: uuid.UUID) -> Decimal:
    return salden(session, konto_ids=[konto_id], stichtag=SPAET)[konto_id]


@given(folge=schritte, daten=st.data())
@DB_EINSTELLUNGEN
def test_stand_haengt_nicht_an_der_teilung(
    app_engine: Engine, folge: list[tuple[str, int]], daten: Any
) -> None:
    lauf = Lauf()
    for art, n in folge:
        lauf.schritt(art, n)
    grenzen = sorted(daten.draw(st.sets(st.sampled_from(lauf.schnitte), max_size=3)))
    raender = [0, *grenzen, len(lauf.bau.zeilen)]
    teile = [lauf.bau.daten(slice(a, b)) for a, b in pairwise(raender) if a < b]
    stand, e = _lies_teile(app_engine, daten.draw(st.permutations(teile)))
    assert stand == lauf.zugaenge - lauf.abgaenge + lauf.netto
    assert (e.eingezahlt, e.ausgezahlt) == (lauf.zugaenge, lauf.abgaenge)
    assert e.zinsen - e.gebuehren == lauf.netto
