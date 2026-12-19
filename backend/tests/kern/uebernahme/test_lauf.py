# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ablauf der Übernahme gegen echtes PostgreSQL (Fachkonzept Kap. 8, E-55, E-63).

Probelauf und echter Lauf mit dem Testmodul: Der Probelauf schreibt nichts, auch nicht ins
Audit-Log oder an Dokumente; eine scheiternde Einheit lässt die übrigen bestehen; Bericht und
Protokoll nennen keine personenbezogenen Daten. Alle Namen und Werte sind erfunden.
"""

import io
import logging
import re
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage, lies_dokument
from app.kern.uebernahme import (
    Abschnitt,
    Abschnittsregister,
    Ausgang,
    Bericht,
    Einheit,
    EinheitGescheitertError,
    Kontext,
    uebernimm,
)
from tests.kern.uebernahme.testmodul import (
    PDF,
    PNG,
    ZU_SPAET_ABGELEHNT,
    Gruppen,
    Person,
    archiv,
    beleg,
    paket_json,
    register_des_testmoduls,
    stand,
    zeilen,
)

NAME = "Erika Musterfrau-Wolkenkuckuck"
BETRAG = "4711.42"


def lauf(
    app: Engine,
    person: Person,
    ablage: Ablage,
    roh: bytes,
    *,
    echt: bool,
    register: Abschnittsregister | None = None,
) -> Bericht:
    with Session(app) as session:
        return uebernimm(
            io.BytesIO(roh),
            session=session,
            benutzer_id=person.benutzer_id,
            dek=person.dek,
            ablage=ablage,
            echt=echt,
            register=register or register_des_testmoduls(),
        )


def dateien(ablage: Ablage) -> list[str]:
    return sorted(p.name for p in ablage.verzeichnis.iterdir())


def vollstaendig() -> bytes:
    """Zwei Gruppen mit Belegen und zwei Posten, davon einer zur zweiten Gruppe."""
    return archiv(
        paket_json(
            gruppen=[
                {"schluessel": "G-1", "name": NAME, "belege": [beleg("brief.pdf", PDF, "B-1")]},
                {"schluessel": "G-2", "name": "Max", "belege": [beleg("scan.png", PNG, "B-2")]},
            ],
            posten=[
                {"schluessel": "P-1", "gruppe": "G-1", "betrag": BETRAG},
                {"schluessel": "P-2", "gruppe": "G-2", "betrag": "0.01"},
            ],
        ),
        {"dokumente/brief.pdf": PDF, "dokumente/scan.png": PNG},
    )


def zahlen(bericht: Bericht) -> dict[str, tuple[int, int, int, int]]:
    return {
        feld: (z.gelesen, z.uebernommen, z.uebersprungen, z.gescheitert)
        for feld, z in bericht.abschnitte.items()
    }


# --- Probelauf -----------------------------------------------------------------------------------


def test_probelauf_schreibt_nichts(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    vorher = stand(owner)
    bericht = lauf(app, person, ablage, vollstaendig(), echt=False)
    assert stand(owner) == vorher  # alle Tabellen, auch audit_log und dokument
    assert dateien(ablage) == []
    assert zahlen(bericht) == {"gruppen": (2, 2, 0, 0), "posten": (2, 2, 0, 0)}
    assert not bericht.gescheitert
    assert bericht.zeilen()[-1].startswith("Probelauf: Es wurde nichts geschrieben.")


def test_probelauf_prueft_wie_ein_commit(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    """Zurückgestellte Prüfungen feuern auch im Probelauf am Ende jeder Einheit."""
    roh = archiv(
        paket_json(
            gruppen=[
                {"schluessel": "G-1", "name": ZU_SPAET_ABGELEHNT},
                {"schluessel": "G-2", "name": NAME},
            ]
        )
    )
    for echt in (False, True):
        bericht = lauf(app, person, ablage, roh, echt=echt)
        assert zahlen(bericht) == {"gruppen": (2, 1, 0, 1)}
        (meldung,) = bericht.meldungen
        assert meldung.grund == (
            "Die Datenbank lehnt ab (SQLSTATE 23514, Regel uebernahme_probe_spaet)."
        )
    assert zeilen(owner, person.haushalt_id) == [("gruppe", "G-2", NAME)]


# --- echter Lauf ---------------------------------------------------------------------------------


def test_echter_lauf_uebernimmt_mit_dem_benutzer_als_eigentuemer(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    bericht = lauf(app, person, ablage, vollstaendig(), echt=True)
    assert zahlen(bericht) == {"gruppen": (2, 2, 0, 0), "posten": (2, 2, 0, 0)}
    assert zeilen(owner, person.haushalt_id) == [
        ("beleg", "B-1", ""),
        ("beleg", "B-2", ""),
        ("gruppe", "G-1", NAME),
        ("gruppe", "G-2", "Max"),
        ("posten", "P-1", BETRAG),
        ("posten", "P-2", "0.01"),
    ]
    with owner.connect() as verbindung:
        eigentuemer = verbindung.execute(
            text("SELECT DISTINCT eigentuemer_id FROM uebernahme_probe WHERE haushalt_id = :h"),
            {"h": person.haushalt_id},
        ).scalars()
        assert list(eigentuemer) == [person.benutzer_id]
        handelnde = verbindung.execute(
            text(
                "SELECT DISTINCT benutzer_id, zugang FROM audit_log"
                " WHERE entitaet_typ = 'uebernahme_probe' AND haushalt_id = :h"
            ),
            {"h": person.haushalt_id},
        ).all()
        assert [tuple(zeile) for zeile in handelnde] == [(person.benutzer_id, "anmeldung")]
        dokumente = verbindung.execute(
            text(
                "SELECT d.id, d.dateiname FROM dokument AS d"
                " JOIN uebernahme_probe AS p ON p.dokument_id = d.id"
                " WHERE p.haushalt_id = :h ORDER BY d.dateiname"
            ),
            {"h": person.haushalt_id},
        ).all()
    assert [name for _, name in dokumente] == ["brief.pdf", "scan.png"]
    assert dateien(ablage) == sorted(str(dokument_id) for dokument_id, _ in dokumente)
    with Session(app) as session:
        _, inhalt = lies_dokument(
            session,
            ablage,
            haushalt_id=person.haushalt_id,
            dek=person.dek,
            dokument_id=dokumente[0][0],
        )
    assert inhalt == PDF


def test_scheiternde_einheit_laesst_die_uebrigen_bestehen(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    roh = archiv(
        paket_json(
            gruppen=[
                {"schluessel": "G-1", "name": NAME},
                {
                    "schluessel": "G-2",
                    "name": ZU_SPAET_ABGELEHNT,
                    "belege": [beleg("brief.pdf", PDF, "B-2")],
                },
                {"schluessel": "G-3", "name": "Max"},
            ],
            posten=[
                {"schluessel": "P-1", "gruppe": "G-2", "betrag": BETRAG},
                {"schluessel": "P-2", "gruppe": "G-3", "betrag": "1.00"},
            ],
        ),
        {"dokumente/brief.pdf": PDF},
    )
    bericht = lauf(app, person, ablage, roh, echt=True)
    assert zahlen(bericht) == {"gruppen": (3, 2, 0, 1), "posten": (2, 1, 0, 1)}
    assert [str(meldung) for meldung in bericht.meldungen] == [
        "gescheitert: /gruppen/1 (G-2): Die Datenbank lehnt ab (SQLSTATE 23514,"
        " Regel uebernahme_probe_spaet).",
        "gescheitert: /posten/0 (P-1): /posten/0/gruppe: Die genannte Gruppe ist nicht übernommen.",
    ]
    assert bericht.gescheitert
    assert zeilen(owner, person.haushalt_id) == [
        ("gruppe", "G-1", NAME),
        ("gruppe", "G-3", "Max"),
        ("posten", "P-2", "1.00"),
    ]
    # Die Datei der gescheiterten Gruppe ist wieder aus der Ablage verschwunden.
    assert dateien(ablage) == []


def test_abgelehntes_paket_schreibt_nichts(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    vorher = stand(owner)
    roh = archiv(paket_json(gruppen=[{"schluessel": "G-1", "name": NAME}], farben=[]))
    bericht = lauf(app, person, ablage, roh, echt=True)
    assert stand(owner) == vorher
    assert bericht.gescheitert
    assert bericht.zeilen() == [
        "Übernahme: Das Paket wurde abgelehnt; es wurde nichts übernommen.",
        "  /farben: Unbekanntes Feld: Kein Modul hat diesen Abschnitt angemeldet.",
    ]


# --- Bericht und Protokoll -----------------------------------------------------------------------


def _explodiert(kontext: Kontext) -> Ausgang:
    del kontext
    raise RuntimeError(NAME)


def _einheiten(wert: Gruppen) -> Iterator[Einheit]:
    for nummer, gruppe in enumerate(wert.root):
        yield Einheit(f"/gruppen/{nummer}", _explodiert, gruppe.schluessel)


def test_unerwarteter_fehler_nennt_nur_seine_art(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    register = Abschnittsregister()
    register.melde_an(Abschnitt("gruppen", Gruppen, _einheiten))
    roh = archiv(paket_json(gruppen=[{"schluessel": "G-1", "name": NAME}]))
    bericht = lauf(app, person, ablage, roh, echt=True, register=register)
    assert [str(meldung) for meldung in bericht.meldungen] == [
        "gescheitert: /gruppen/0 (G-1): Unerwarteter Fehler (RuntimeError)."
    ]


def _meldet_hinweis(stelle: str, *, scheitert: bool) -> Callable[[Kontext], Ausgang]:
    def uebernimm(kontext: Kontext) -> Ausgang:
        kontext.melde_hinweis("Erfundener Hinweis.", stelle=stelle + "/name")
        if scheitert:
            raise EinheitGescheitertError("Erfundener Grund.")
        return Ausgang.UEBERNOMMEN

    return uebernimm


def _einheiten_mit_hinweis(wert: Gruppen) -> Iterator[Einheit]:
    """G-1 wird mit Hinweis übernommen; G-2 meldet einen und scheitert danach."""
    for nummer, gruppe in enumerate(wert.root):
        stelle = f"/gruppen/{nummer}"
        einheit = _meldet_hinweis(stelle, scheitert=gruppe.schluessel == "G-2")
        yield Einheit(stelle, einheit, gruppe.schluessel)


@pytest.mark.parametrize("echt", [False, True])
def test_hinweis_nur_bei_uebernommener_einheit(
    app: Engine, person: Person, ablage: Ablage, caplog: pytest.LogCaptureFixture, echt: bool
) -> None:
    """Den Hinweis nennt die Ausgabe nach dem Muster eines Grunds, das Protokoll nur als Zahl.
    Scheitert die Einheit danach, zählt nur ihr Grund."""
    caplog.set_level(logging.INFO)
    register = Abschnittsregister()
    register.melde_an(Abschnitt("gruppen", Gruppen, _einheiten_mit_hinweis))
    roh = archiv(
        paket_json(
            gruppen=[{"schluessel": "G-1", "name": NAME}, {"schluessel": "G-2", "name": NAME}]
        )
    )
    bericht = lauf(app, person, ablage, roh, echt=echt, register=register)
    assert [str(meldung) for meldung in bericht.meldungen] == [
        "übernommen: /gruppen/0 (G-1): /gruppen/0/name: Erfundener Hinweis.",
        "gescheitert: /gruppen/1 (G-2): Erfundener Grund.",
    ]
    zahlen_ = "2 gelesen, 1 übernommen, davon 1 mit Hinweis, 0 übersprungen, 1 gescheitert"
    assert f"  gruppen: {zahlen_}" in bericht.zeilen()
    art = "echt" if echt else "probelauf"
    assert bericht.protokoll() == f"Übernahme ({art}): gruppen: {zahlen_}"
    assert "Erfundener Hinweis" not in caplog.text


@pytest.mark.parametrize("echt", [False, True])
def test_bericht_und_protokoll_ohne_personenbezogene_daten(
    app: Engine,
    person: Person,
    ablage: Ablage,
    caplog: pytest.LogCaptureFixture,
    echt: bool,
) -> None:
    caplog.set_level(logging.DEBUG)
    roh = archiv(
        paket_json(
            gruppen=[
                {"schluessel": "G-1", "name": NAME, "belege": [beleg("Musterfrau.pdf", PDF)]},
                {"schluessel": "G-2", "name": ZU_SPAET_ABGELEHNT},
            ],
            posten=[
                {"schluessel": "P-1", "gruppe": "G-1", "betrag": BETRAG},
                {"schluessel": "P-2", "gruppe": "G-9", "betrag": BETRAG},
            ],
        ),
        {"dokumente/Musterfrau.pdf": PDF},
    )
    bericht = lauf(app, person, ablage, roh, echt=echt)
    ausgabe = "\n".join([*bericht.zeilen(), caplog.text])
    for wert in ("Erika", "Musterfrau", BETRAG, ZU_SPAET_ABGELEHNT):
        assert wert not in ausgabe
    protokoll = [r.getMessage() for r in caplog.records if r.name == "app.kern.uebernahme.lauf"]
    zahlen_ = r"\d+ gelesen, \d+ übernommen, \d+ übersprungen, \d+ gescheitert"
    assert len(protokoll) == 1
    assert re.fullmatch(
        rf"Übernahme \((echt|probelauf)\): gruppen: {zahlen_}; posten: {zahlen_}", protokoll[0]
    )


def test_zurueckstellbare_pruefungen_sind_alle_initially_deferred(app_engine: Engine) -> None:
    """Der Probelauf stellt nach jeder Einheit alle Prüfungen auf DEFERRED zurück.

    Das stimmt nur, solange keine zurückstellbare Prüfung ``INITIALLY IMMEDIATE`` ist.
    """
    with app_engine.connect() as verbindung:
        constraints = verbindung.execute(
            text(
                "SELECT conname FROM pg_constraint WHERE condeferrable AND NOT condeferred"
                " AND connamespace = 'public'::regnamespace"
            )
        ).scalars()
        trigger = verbindung.execute(
            text(
                "SELECT t.tgname FROM pg_trigger AS t JOIN pg_class AS c ON c.oid = t.tgrelid"
                " WHERE t.tgdeferrable AND NOT t.tginitdeferred"
                " AND c.relnamespace = 'public'::regnamespace"
            )
        ).scalars()
        assert (list(constraints), list(trigger)) == ([], [])
