# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konstruierte Golden Files als Paket übernehmen und nachrechnen (Kap. 8, 12; E-63).

Die übernommene Akte rechnet das Programm mit derselben Rechnung wie jede andere; Restschuld,
Rechenweg, Anrechnung und Erlass müssen den Erwartungswerten der Datei entsprechen. Die
Erwartungswerte bleiben unberührt (CLAUDE.md). Festschreibungen übernimmt das Programm nicht;
deshalb wird die Festschreibung hier nicht verglichen. Mit dem Erwartungswert als
``vergleichswert`` besteht die Akte auch die Gegenprobe.
"""

from datetime import date
from decimal import Decimal
from typing import cast

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage
from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.akten import lade_akte
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Herkunft
from tests.golden.test_rechnen import (
    _vergleiche,  # pyright: ignore[reportPrivateUsage]
    _zeile_anrechnung,  # pyright: ignore[reportPrivateUsage]
    _zeile_erlass,  # pyright: ignore[reportPrivateUsage]
    _zeile_rechenweg,  # pyright: ignore[reportPrivateUsage]
)
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json
from tests.module.uebernahme.pakete import GLAEUBIGER, golden_akte, golden_fall, lauf, zahlen

FAELLE = ("GK-0001", "GK-0002")


@pytest.mark.parametrize("kennung", FAELLE)
def test_golden_file_als_paket(app: Engine, person: Person, ablage: Ablage, kennung: str) -> None:
    fall = golden_fall(kennung)
    erwartung = cast("dict[str, object]", fall.daten["erwartung"])
    stichtag = cast("date", erwartung["stichtag"])
    akte = golden_akte(fall)
    akte["vergleichswert"] = {
        "stichtag": stichtag.isoformat(),
        "restschuld": cast("str", erwartung["gesamt"]),
    }
    bericht = lauf(app, person, ablage, archiv(paket_json(glaeubiger=[GLAEUBIGER], akten=[akte])))
    assert zahlen(bericht) == {"glaeubiger": (1, 1, 0, 0), "akten": (1, 1, 0, 0)}, bericht.zeilen()

    with Session(app) as session:
        akte_id = session.scalars(
            select(Herkunft.ziel).where(
                Herkunft.haushalt_id == person.haushalt_id,
                Herkunft.art == "akte",
                Herkunft.schluessel == kennung,
            )
        ).one()
        inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    ergebnis = berechne(
        inhalt.parameter,
        inhalt.bestandteile,
        inhalt.zahlungen,
        stichtag,
        lade_basiszinsreihe(),
        inhalt.erlasse,
    )
    ist = {
        "hauptforderung": ergebnis.hauptforderung,
        "zinsen": ergebnis.zinsen,
        "kosten": ergebnis.kosten,
        "gesamt": ergebnis.gesamt,
    }
    assert ist == {feld: Decimal(cast("str", erwartung[feld])) for feld in ist}
    assert fall.rechenweg is not None
    _vergleiche(fall, fall.rechenweg, [_zeile_rechenweg(a) for a in ergebnis.abschnitte])
    assert fall.anrechnung is not None
    _vergleiche(fall, fall.anrechnung, [_zeile_anrechnung(z) for z in ergebnis.anrechnungen])
    if fall.erlass is not None:
        _vergleiche(fall, fall.erlass, [_zeile_erlass(z) for z in ergebnis.erlasse])
