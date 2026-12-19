# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gegenprobe einer übernommenen Akte gegen ihren ``vergleichswert`` (Kap. 5.2, 8; E-62, E-63).

Gleich: Die Akte wird übernommen. Abweichend: Sie wird nicht übernommen, die Differenz steht nur
in der Ausgabe des Skripts, nie im Protokoll. Abweichend mit Bestätigung: Sie wird übernommen,
die Begründung steht verschlüsselt in der Notiz, die Ausgabe nennt die Abweichung in einer
Zeile. Fehlt ein Stammdatensatz zum Stichtag, scheitert die Akte; geschätzt wird nie. Eine
scheiternde Akte lässt die übrigen stehen. Grundlage ist der konstruierte Fall GK-0001 mit der
Restschuld 1794.57 zum 31.08.2025. Alle Werte sind erfunden.
"""

import logging

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage
from app.kern.sicherheit import schluesselbund
from app.module.verbindlichkeiten.akten import lies_aktentexte
from app.module.verbindlichkeiten.db import Akte, Herkunft
from app.module.verbindlichkeiten.uebernahme.einheiten import STAMMDATEN_FEHLEN
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json
from tests.module.uebernahme.pakete import GLAEUBIGER, golden_akte, golden_fall, lauf, zahlen

RESTSCHULD = "1794.57"
STICHTAG = "2025-08-31"
BEGRUENDUNG = "Die Aufstellung des Gläubigers rechnet einen Tag mehr Zinsen."


def akte(
    herkunft: str = "A-1",
    *,
    restschuld: str = RESTSCHULD,
    stichtag: str = STICHTAG,
    **vergleich: object,
) -> dict[str, object]:
    ergebnis = golden_akte(golden_fall("GK-0001"))
    ergebnis["herkunft"] = herkunft
    ergebnis["vergleichswert"] = {"stichtag": stichtag, "restschuld": restschuld, **vergleich}
    return ergebnis


def paket(*akten: dict[str, object]) -> bytes:
    return archiv(paket_json(glaeubiger=[GLAEUBIGER], akten=list(akten)))


def uebernommen(app: Engine, person: Person) -> list[str]:
    with Session(app) as session:
        return sorted(
            session.scalars(
                select(Herkunft.schluessel).where(
                    Herkunft.haushalt_id == person.haushalt_id, Herkunft.art == "akte"
                )
            )
        )


def anzahl_akten(app: Engine, person: Person) -> int:
    with Session(app) as session:
        return (
            session.scalar(
                select(func.count()).select_from(Akte).where(Akte.haushalt_id == person.haushalt_id)
            )
            or 0
        )


def test_gleich_wird_uebernommen(app: Engine, person: Person, ablage: Ablage) -> None:
    bericht = lauf(app, person, ablage, paket(akte()))
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    assert uebernommen(app, person) == ["A-1"]


@pytest.mark.parametrize("echt", [False, True])
def test_abweichend_wird_nicht_uebernommen(
    app: Engine, person: Person, ablage: Ablage, caplog: pytest.LogCaptureFixture, echt: bool
) -> None:
    caplog.set_level(logging.DEBUG)
    bericht = lauf(app, person, ablage, paket(akte(restschuld="1794.56")), echt=echt)
    assert zahlen(bericht)["akten"] == (1, 0, 0, 1)
    (meldung,) = bericht.meldungen
    assert meldung.zeiger == "/akten/0"
    assert meldung.grund is not None
    assert meldung.grund.startswith("/akten/0/vergleichswert/restschuld: Gegenprobe:")
    assert "um 0.01 Euro" in meldung.grund
    # Die Differenz steht nur in der Ausgabe des Skripts, nie im Protokoll.
    assert any("um 0.01 Euro" in zeile for zeile in bericht.zeilen())
    assert "0.01" not in bericht.protokoll()
    assert "0.01" not in caplog.text
    assert "1794" not in caplog.text
    assert uebernommen(app, person) == []
    assert anzahl_akten(app, person) == 0


@pytest.mark.parametrize("echt", [False, True])
def test_bestaetigte_abweichung_steht_als_zeile_in_der_ausgabe(
    app: Engine, person: Person, ablage: Ablage, caplog: pytest.LogCaptureFixture, echt: bool
) -> None:
    """Entscheidung vom 18.12.2026: eine Zeile mit dem Herkunftsschlüssel, nach dem Muster der
    abgelehnten Abweichung; im Protokoll nur als Zahl."""
    caplog.set_level(logging.DEBUG)
    eingabe = akte(restschuld="1800.00", abweichung_bestaetigt=True, begruendung=BEGRUENDUNG)
    bericht = lauf(app, person, ablage, paket(eingabe), echt=echt)
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    assert (
        "  übernommen: /akten/0 (A-1): /akten/0/vergleichswert/restschuld: Gegenprobe: Die"
        " berechnete Restschuld weicht um -5.43 Euro ab. Übernommen mit abweichung_bestaetigt."
    ) in bericht.zeilen()
    assert "akten: 1 gelesen, 1 übernommen, davon 1 mit Hinweis, 0 übersprungen, 0 gescheitert" in (
        bericht.protokoll()
    )
    for text in (bericht.protokoll(), caplog.text):
        assert "5.43" not in text
        assert "1800" not in text
        assert "1794" not in text
        assert BEGRUENDUNG not in text


def test_gleich_mit_bestaetigung_ohne_zeile(app: Engine, person: Person, ablage: Ablage) -> None:
    eingabe = akte(abweichung_bestaetigt=True, begruendung=BEGRUENDUNG)
    bericht = lauf(app, person, ablage, paket(eingabe))
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    assert bericht.meldungen == []
    assert "Hinweis" not in bericht.protokoll()


def test_abweichend_mit_bestaetigung_wird_uebernommen(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    eingabe = akte(restschuld="1800.00", abweichung_bestaetigt=True, begruendung=BEGRUENDUNG)
    eingabe["notiz"] = "Erfundene Notiz."
    bericht = lauf(app, person, ablage, paket(eingabe))
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    with Session(app) as session:
        akte_id = session.scalars(
            select(Herkunft.ziel).where(
                Herkunft.haushalt_id == person.haushalt_id, Herkunft.schluessel == "A-1"
            )
        ).one()
        bund = schluesselbund(session, person.haushalt_id, person.dek)
        texte = lies_aktentexte(session, haushalt_id=person.haushalt_id, akte_id=akte_id, bund=bund)
        roh = session.get_one(Akte, akte_id).notiz
    assert texte.notiz == f"Erfundene Notiz.\n\n{BEGRUENDUNG}"
    assert roh is not None
    assert b"Aufstellung" not in bytes(roh)


def test_ohne_stammdaten_scheitert_die_akte(app: Engine, person: Person, ablage: Ablage) -> None:
    """Ein Stichtag hinter den Basiszinssätzen: kein Satz, also keine Schätzung."""
    bericht = lauf(app, person, ablage, paket(akte(stichtag="2099-12-31")))
    assert zahlen(bericht)["akten"] == (1, 0, 0, 1)
    (meldung,) = bericht.meldungen
    assert meldung.grund == f"/akten/0/vergleichswert/stichtag: {STAMMDATEN_FEHLEN}"
    assert anzahl_akten(app, person) == 0


def test_scheiternde_akte_laesst_die_uebrigen_stehen(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    bericht = lauf(
        app,
        person,
        ablage,
        paket(akte("A-1"), akte("A-2", restschuld="0.00"), akte("A-3")),
    )
    assert zahlen(bericht) == {"glaeubiger": (1, 1, 0, 0), "akten": (3, 2, 0, 1)}
    (meldung,) = bericht.meldungen
    assert (meldung.zeiger, meldung.schluessel) == ("/akten/1", "A-2")
    assert uebernommen(app, person) == ["A-1", "A-3"]
    assert anzahl_akten(app, person) == 2
