# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beispielakte des Testbetriebs: der konstruierte Fall GK-0001 (README, „Ausprobieren“).

Die Akte muss dieselben Eingaben haben wie das Golden File; dann ergibt sie zum Stichtag des
Falls dessen Erwartungswerte. Die Erwartungswerte selbst bleiben im Golden File.
"""

from decimal import Decimal
from typing import cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten import beispiel
from app.module.verbindlichkeiten.akten import lade_akte
from app.module.verbindlichkeiten.beispiel import (
    AKTENZEICHEN,
    BESTANDTEILE,
    PARAMETER,
    ZAHLUNGEN,
    lege_beispielakte_an,
)
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Akte
from tests.datenbank import person
from tests.golden.faelle import GOLDEN, eingaben, lies_fall

FALL = lies_fall(GOLDEN / "verbindlichkeiten" / "konstruiert" / "GK-0001.yaml")


def test_eingaben_wie_im_golden_file() -> None:
    e = eingaben(FALL)
    assert e.parameter == PARAMETER
    assert tuple(e.bestandteile) == BESTANDTEILE
    assert tuple(e.zahlungen) == ZAHLUNGEN
    assert FALL.id == AKTENZEICHEN


def kein_haushalt(_: Session) -> None:
    return None


def test_ohne_haushalt(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(beispiel, "installierter_haushalt", kein_haushalt)
    with pytest.raises(SystemExit, match="Bundesland"):
        beispiel.im_haushalt_der_installation(session)


def test_ohne_person_im_haushalt(session: Session) -> None:
    """Die Akte gehört dem ersten Verwalter (ab M9a); ohne Person keine Beispielakte."""
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    with pytest.raises(SystemExit, match="Bundesland"):
        lege_beispielakte_an(session, haushalt_id=haushalt.id)


def test_anlegen_und_wiederholen(session: Session) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
    eigentuemer_id = person(session, haushalt.id)
    akte_id, neu = lege_beispielakte_an(session, haushalt_id=haushalt.id)
    assert neu
    assert lege_beispielakte_an(session, haushalt_id=haushalt.id) == (akte_id, False)
    anzahl = session.scalar(
        select(func.count()).select_from(Akte).where(Akte.haushalt_id == haushalt.id)
    )
    assert anzahl == 1
    akte = session.get_one(Akte, akte_id)
    assert akte.eigentuemer_id == eigentuemer_id

    inhalt = lade_akte(session, haushalt_id=haushalt.id, akte_id=akte_id)
    assert inhalt.kopf.aktenzeichen_glaeubiger == AKTENZEICHEN
    e = eingaben(FALL)
    ergebnis = berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, e.stichtag, lade_basiszinsreihe()
    )
    erwartung = cast("dict[str, str]", FALL.daten["erwartung"])
    assert (ergebnis.hauptforderung, ergebnis.zinsen, ergebnis.kosten, ergebnis.gesamt) == (
        Decimal(erwartung["hauptforderung"]),
        Decimal(erwartung["zinsen"]),
        Decimal(erwartung["kosten"]),
        Decimal(erwartung["gesamt"]),
    )
