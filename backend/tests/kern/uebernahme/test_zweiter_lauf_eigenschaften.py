# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaft: Ein zweiter Lauf desselben Übernahmepakets legt nichts an und ändert nichts
(Fachkonzept Kap. 12, E-63).

Geprüft mit dem Testmodul gegen echtes PostgreSQL: beliebige Pakete aus Gruppen mit Belegen
und Posten, darunter Einheiten, die scheitern. Nach dem ersten echten Lauf bleiben beim zweiten
alle Tabellen samt Audit-Log und Dokumenten und die Dateien der Ablage gleich; nichts wird
übernommen, übersprungen wird genau das, was der erste Lauf übernommen hat. Die Beispielzahl
steuert das Profil aus ``FINANZMANAGER_HYPOTHESIS_DB_PROFIL`` (tests/datenbank.py). Alle Werte
sind erfunden.
"""

import io

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage
from app.kern.uebernahme import Bericht, uebernimm
from tests.datenbank import DB_EINSTELLUNGEN
from tests.kern.uebernahme.testmodul import (
    PDF,
    PNG,
    ZU_SPAET_ABGELEHNT,
    Person,
    archiv,
    beleg,
    neue_person,
    paket_json,
    register_des_testmoduls,
    stand,
    zeilen,
)

SCHLUESSEL = st.from_regex(r"[A-Za-z0-9_-]{1,8}", fullmatch=True)
NAMEN = st.sampled_from(["Erika Musterfrau", "Max Mustermann", ZU_SPAET_ABGELEHNT])
BETRAG = st.decimals(min_value=0, max_value=10_000, places=2).map(str)


@st.composite
def pakete(draw: st.DrawFn) -> bytes:
    gruppen_schluessel = draw(st.lists(SCHLUESSEL, max_size=4, unique=True))
    dateien: dict[str, bytes] = {}
    gruppen: list[dict[str, object]] = []
    for nummer, schluessel in enumerate(gruppen_schluessel):
        belege: list[dict[str, str]] = []
        for zaehler in range(draw(st.integers(0, 2))):
            inhalt = draw(st.sampled_from([PDF, PNG])) + draw(st.binary(max_size=32))
            name = f"beleg-{nummer}-{zaehler}.pdf"
            dateien[f"dokumente/{name}"] = inhalt
            belege.append(beleg(name, inhalt, f"B{nummer}-{zaehler}"))
        gruppen.append({"schluessel": schluessel, "name": draw(NAMEN), "belege": belege})
    ziele = st.sampled_from([*gruppen_schluessel, "fehlt"])
    posten = [
        {"schluessel": schluessel, "gruppe": draw(ziele), "betrag": draw(BETRAG)}
        for schluessel in draw(st.lists(SCHLUESSEL, max_size=4, unique=True))
    ]
    return archiv(paket_json(gruppen=gruppen, posten=posten), dateien)


def lauf(app: Engine, person: Person, ablage: Ablage, roh: bytes) -> Bericht:
    with Session(app) as session:
        return uebernimm(
            io.BytesIO(roh),
            session=session,
            benutzer_id=person.benutzer_id,
            dek=person.dek,
            ablage=ablage,
            echt=True,
            register=register_des_testmoduls(),
        )


@DB_EINSTELLUNGEN
@given(roh=pakete())
def test_zweiter_lauf_legt_nichts_an_und_aendert_nichts(
    app: Engine, owner: Engine, tmp_path_factory: pytest.TempPathFactory, roh: bytes
) -> None:
    person = neue_person(app)
    ablage = Ablage(tmp_path_factory.mktemp("ablage"))

    def bestand() -> object:
        return (
            stand(owner),
            sorted(p.name for p in ablage.verzeichnis.iterdir()),
            zeilen(owner, person.haushalt_id),
        )

    erster = lauf(app, person, ablage, roh)
    nach_erstem = bestand()
    zweiter = lauf(app, person, ablage, roh)
    assert bestand() == nach_erstem
    assert set(zweiter.abschnitte) == set(erster.abschnitte)
    for feld, zaehler in zweiter.abschnitte.items():
        assert zaehler.uebernommen == 0
        assert zaehler.uebersprungen == erster.abschnitte[feld].uebernommen
        assert zaehler.gescheitert == erster.abschnitte[feld].gescheitert
