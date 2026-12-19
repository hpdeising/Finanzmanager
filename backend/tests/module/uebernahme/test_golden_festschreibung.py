# SPDX-License-Identifier: AGPL-3.0-or-later
"""Festschreibungen eines Golden Files speichern, buchen und nachlesen (Kap. 5.2 Schritt 7, 12).

Die Akte kommt über die Übernahme in die Datenbank (E-63), die selbst keine Festschreibung
übernimmt. Danach schreibt der Test die Festschreibungen des Falls nacheinander fest, jede am
Tag ihrer Erfassung aus der Datei. Die gebuchten Beträge, aus dem Ledger zurückgelesen, müssen
der Datei ``<id>.festschreibung.csv`` Zeile für Zeile entsprechen. Die Erwartungswerte bleiben
unberührt (CLAUDE.md).
"""

from datetime import date
from typing import cast

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.dokumente import Ablage
from app.kern.ledger import Buchung
from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.akten import festschreibe, gebuchte_posten
from app.module.verbindlichkeiten.db import Festschreibung, FestschreibungBuchung, Herkunft
from tests.golden.faelle import eingaben
from tests.golden.test_rechnen import (
    _kontonamen,  # pyright: ignore[reportPrivateUsage]
    _vergleiche,  # pyright: ignore[reportPrivateUsage]
    _zeile_festschreibung,  # pyright: ignore[reportPrivateUsage]
)
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json
from tests.module.uebernahme.pakete import GLAEUBIGER, golden_akte, golden_fall, lauf, zahlen


def test_gk_0002_festschreibungen_im_ledger(app: Engine, person: Person, ablage: Ablage) -> None:
    fall = golden_fall("GK-0002")
    assert fall.festschreibung is not None
    bericht = lauf(
        app, person, ablage, archiv(paket_json(glaeubiger=[GLAEUBIGER], akten=[golden_akte(fall)]))
    )
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    termine = [
        (cast("date", f["stichtag"]), cast("date", f["erfasst_am"]))
        for f in cast("list[dict[str, object]]", fall.daten["festschreibungen"])
    ]
    assert [t[0] for t in termine] == [date(2024, 6, 30), date(2024, 12, 31)]

    with Session(app) as session:
        akte_id = session.scalars(
            select(Herkunft.ziel).where(
                Herkunft.haushalt_id == person.haushalt_id,
                Herkunft.art == "akte",
                Herkunft.schluessel == fall.id,
            )
        ).one()
        # Die Übernahme bringt keine Festschreibung mit (E-63).
        assert (
            session.scalars(select(Festschreibung).where(Festschreibung.akte_id == akte_id)).all()
            == []
        )
        for stichtag, erfasst_am in termine:
            handle_als(session, person.benutzer_id)
            festschreibe(
                session,
                haushalt_id=person.haushalt_id,
                akte_id=akte_id,
                stichtag=stichtag,
                heute=erfasst_am,
                reihe=lade_basiszinsreihe(),
            )
            session.commit()

        posten = gebuchte_posten(session, akte_id=akte_id)
        _vergleiche(
            fall,
            fall.festschreibung,
            [_zeile_festschreibung(p, _kontonamen(eingaben(fall))) for p in posten],
        )
        # Jede Buchung einer Festschreibung ist nicht stornierbar und steht am Stichtag (E-28).
        buchungen = session.scalars(
            select(Buchung).join(
                FestschreibungBuchung, FestschreibungBuchung.buchung_id == Buchung.id
            )
        ).all()
        assert buchungen
        assert all(not b.stornierbar and b.buchungsdatum == b.wertstellung for b in buchungen)
