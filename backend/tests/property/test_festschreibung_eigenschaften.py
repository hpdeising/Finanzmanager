# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine Festschreibung ändert kein Rechenergebnis (Fachkonzept Kap. 5.1, 5.2 Schritt 7, 12).

Gegen echtes PostgreSQL: Eine erfundene Akte mit verzinslicher Hauptforderung und zufälligen
Zahlungen wird zu einem zufälligen Stichtag festgeschrieben. Restschuld, Zinsen und Anrechnung
sind danach zum Stichtag und zu einem späteren Tag dieselben wie vorher; berechnet wird aus der
frisch geladenen Akte. Jedes Beispiel läuft in einer eigenen Transaktion, die am Ende
zurückgerollt wird.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.akten import (
    erfasse_zahlung,
    festschreibe,
    lade_akte,
    lege_akte_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Bestandteil,
    Bestandteilart,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from tests.datenbank import DB_EINSTELLUNGEN, person, pruefe_aufgeschobene, sitzung_mit_rollback

ANFANG, ENDE = date(2024, 1, 1), date(2024, 12, 31)
SPAETER = date(2025, 6, 30)
REIHE = lade_basiszinsreihe()

ZAHLUNG = st.builds(
    Zahlung,
    st.dates(date(2024, 2, 1), ENDE),
    st.decimals(min_value=Decimal("0.01"), max_value=Decimal(800), places=2),
)


def _akte(sitzung: Session, zahlungen: list[Zahlung]) -> tuple[uuid.UUID, uuid.UUID]:
    haushalt_id = lege_haushalt_an(sitzung, betriebsart="einzel", bundesland="SH").id
    benutzer_id = person(sitzung, haushalt_id)
    glaeubiger_id = lege_glaeubiger_an(
        sitzung, haushalt_id=haushalt_id, angelegt_von=benutzer_id, name="Muster Inkasso"
    )
    akte_id = lege_akte_an(
        sitzung, haushalt_id=haushalt_id, eigentuemer_id=benutzer_id, glaeubiger_id=glaeubiger_id
    )
    lege_bestandteil_an(
        sitzung,
        akte_id=akte_id,
        bestandteil=Bestandteil(
            "hauptforderung",
            Bestandteilart.HAUPTFORDERUNG,
            Decimal("1000.00"),
            [Zinsregel(Zinsregeltyp.GESETZLICH_288_1, ab=date(2024, 1, 15))],
            date(2024, 1, 2),
        ),
    )
    for zahlung in zahlungen:
        erfasse_zahlung(sitzung, akte_id=akte_id, zahlung=zahlung)
    return haushalt_id, akte_id


def _rechne(sitzung: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, tag: date) -> Ergebnis:
    inhalt = lade_akte(sitzung, haushalt_id=haushalt_id, akte_id=akte_id)
    return berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, tag, REIHE, inhalt.erlasse
    )


def _kern(e: Ergebnis) -> tuple[object, ...]:
    return (
        e.hauptforderung,
        e.zinsen,
        e.kosten,
        e.gesamt,
        e.ueberzahlung,
        tuple(e.abschnitte),
        tuple(e.anrechnungen),
        dict(e.angerechnet_je_konto),
    )


@DB_EINSTELLUNGEN
@given(
    zahlungen=st.lists(ZAHLUNG, max_size=4),
    stichtag=st.dates(ANFANG, ENDE),
)
def test_festschreibung_aendert_kein_rechenergebnis(
    app_engine: Engine, zahlungen: list[Zahlung], stichtag: date
) -> None:
    with sitzung_mit_rollback(app_engine) as sitzung:
        haushalt_id, akte_id = _akte(sitzung, zahlungen)
        vorher = {
            tag: _kern(_rechne(sitzung, haushalt_id, akte_id, tag)) for tag in (stichtag, SPAETER)
        }
        festschreibe(
            sitzung,
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            stichtag=stichtag,
            heute=stichtag + timedelta(days=1),
            reihe=REIHE,
        )
        pruefe_aufgeschobene(sitzung)
        sitzung.expire_all()
        nachher = {
            tag: _kern(_rechne(sitzung, haushalt_id, akte_id, tag)) for tag in (stichtag, SPAETER)
        }
        assert nachher == vorher
