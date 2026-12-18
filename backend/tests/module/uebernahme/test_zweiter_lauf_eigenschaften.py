# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaft: Ein zweiter Lauf desselben Pakets legt nichts an und ändert nichts, mit den
echten Modulen (Fachkonzept Kap. 12, E-63).

Die Pakete entstehen aus dem Beispielpaket: beliebige Gläubiger, Vertreter, Akten, Einträge am
Gläubiger und Liquiditätsstände, darunter Verweise ohne Ziel und abweichende Gegenproben, also
Einheiten, die scheitern. Nach dem ersten echten Lauf bleiben beim zweiten alle Tabellen samt
Audit-Log und Dokumenten und die Dateien der Ablage gleich; nichts wird übernommen, was beim
ersten scheiterte, scheitert wieder. Die Beispielzahl steuert das Profil aus
``FINANZMANAGER_HYPOTHESIS_DB_PROFIL`` (tests/datenbank.py). Alle Werte sind erfunden.
"""

import copy
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine

from app.kern.dokumente import Ablage
from tests.datenbank import DB_EINSTELLUNGEN
from tests.kern.uebernahme.testmodul import neue_person, stand
from tests.module.uebernahme.pakete import beispiel_json, beispielpaket, lauf

GLAEUBIGER = ["G-1", "G-2", "G-3"]
VERTRETER = ["V-1", "V-2"]
STICHTAGE = ["2022-05-01", "2022-06-01", "2022-07-01"]


@st.composite
def pakete(draw: st.DrawFn) -> bytes:
    vorlage = beispiel_json()
    glaeubiger = draw(st.lists(st.sampled_from(GLAEUBIGER), unique=True, max_size=3))
    vertreter = draw(st.lists(st.sampled_from(VERTRETER), unique=True, max_size=2))
    paket: dict[str, Any] = {
        "format": vorlage["format"],
        "fassung": vorlage["fassung"],
        "glaeubiger": [
            {**vorlage["glaeubiger"][0], "herkunft": g, "name": f"Muster {g}"} for g in glaeubiger
        ],
        "vertreter": [{**vorlage["vertreter"][0], "herkunft": v} for v in vertreter],
        "akten": [],
    }
    for nummer in range(draw(st.integers(0, 3))):
        akte = copy.deepcopy(vorlage["akten"][0])
        akte["herkunft"] = f"A-{nummer}"
        akte["glaeubiger"] = draw(st.sampled_from([*GLAEUBIGER, "G-FEHLT"]))
        vertreter_ziel = draw(st.sampled_from([*VERTRETER, "V-FEHLT"]))
        akte["aktenzeichen"][0]["vertreter"] = vertreter_ziel
        akte["ereignisse"][0]["vertreter"] = vertreter_ziel
        restschuld = draw(st.sampled_from([None, "0.00", "12.34"]))
        if restschuld is None:
            del akte["vergleichswert"]
        else:
            akte["vergleichswert"]["restschuld"] = restschuld
        paket["akten"].append(akte)
    eintraege = draw(st.lists(st.sampled_from([*GLAEUBIGER, "G-FEHLT"]), max_size=2))
    if eintraege:
        paket["eintraege_am_glaeubiger"] = [
            {**copy.deepcopy(vorlage["eintraege_am_glaeubiger"][0]), "glaeubiger": g}
            for g in eintraege
        ]
    stichtage = draw(st.lists(st.sampled_from(STICHTAGE), max_size=3))
    if stichtage:
        paket["liquiditaet"] = [{"stichtag": s, "einmalsumme": "1.00"} for s in stichtage]
    return beispielpaket(paket)


@DB_EINSTELLUNGEN
@given(roh=pakete())
def test_zweiter_lauf_legt_nichts_an_und_aendert_nichts(
    app: Engine, owner: Engine, tmp_path_factory: pytest.TempPathFactory, roh: bytes
) -> None:
    person = neue_person(app)
    ablage = Ablage(tmp_path_factory.mktemp("ablage"))

    def bestand() -> object:
        return stand(owner), sorted(p.name for p in ablage.verzeichnis.iterdir())

    erster = lauf(app, person, ablage, roh)
    assert not erster.abgelehnt, erster.zeilen()
    nach_erstem = bestand()
    zweiter = lauf(app, person, ablage, roh)
    assert bestand() == nach_erstem
    assert set(zweiter.abschnitte) == set(erster.abschnitte)
    for feld, zaehler in zweiter.abschnitte.items():
        vorher = erster.abschnitte[feld]
        assert zaehler.uebernommen == 0, zweiter.zeilen()
        assert zaehler.uebersprungen == vorher.uebernommen + vorher.uebersprungen
        assert zaehler.gescheitert == vorher.gescheitert
