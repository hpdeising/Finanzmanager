# SPDX-License-Identifier: AGPL-3.0-or-later
"""Werkzeug „schreiben_entwerfen“ über den MCP-Server (M9c, PR 5; Kap. 9, E-64).

Der Entwurf ist derselbe Text wie im Word-Dokument, das die Schnittstelle mit denselben Angaben
erzeugt; die Tests vergleichen beide. Er wird nicht abgelegt und erzeugt kein Ereignis (S4).
Die Akte ist die Beispielakte des Testbetriebs; alle Namen und Anschriften sind erfunden.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

import mcp_types as types
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Dokument, text_aus_word
from app.kern.mcp.server import NICHT_GEFUNDEN, UNGUELTIG, Verbindung
from app.kern.web import installierter_haushalt
from app.module.verbindlichkeiten.api import schreiben as schreiben_api
from app.module.verbindlichkeiten.beispiel import lege_beispielakte_an
from app.module.verbindlichkeiten.db import EreignisZeile
from app.module.verbindlichkeiten.schreiben import V06_HINWEIS
from tests.anmeldung import GUENSTIG, PASSWORT, richte_ein
from tests.kern.mcp.conftest import rufe, text_von

V = "/api/verbindlichkeiten"
HEUTE: Final = date(2026, 12, 8)
ABSENDER: Final = {
    "name": "Erika Beispiel",
    "zeilen": ["Musterweg 1"],
    "plz": "12345",
    "ort": "Beispielstadt",
}
EIGENER_EMPFAENGER: Final = {
    "name": "Muster Kanzlei",
    "zeilen": ["Postfach 9"],
    "plz": "54321",
    "ort": "Musterort",
}


@dataclass(frozen=True)
class Bestand:
    client: TestClient
    fabrik: sessionmaker[Session]
    verbindung: Verbindung
    akte_id: str


@pytest.fixture
def bestand(app_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bestand]:
    monkeypatch.setattr(schreiben_api, "heute", lambda: HEUTE)
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as client:
                richte_ein(client)
                with fabrik() as session:
                    haushalt = installierter_haushalt(session)
                    assert haushalt is not None
                    akte_id, _ = lege_beispielakte_an(session, haushalt_id=haushalt.id)
                    session.commit()
                antwort = client.post("/api/zugang/sprachmodell", json={"passwort": PASSWORT})
                assert antwort.status_code == 201, antwort.text
                geoeffnet = Verbindung.oeffne(fabrik, antwort.json()["zugangstoken"])
                assert geoeffnet is not None
                yield Bestand(client, fabrik, geoeffnet, str(akte_id))
        finally:
            transaktion.rollback()


def _entwurf(bestand: Bestand, **argumente: Any) -> types.CallToolResult:
    return rufe(
        bestand.verbindung, "schreiben_entwerfen", {"akte_id": bestand.akte_id, **argumente}
    )


def _daten(ergebnis: types.CallToolResult) -> dict[str, Any]:
    assert not ergebnis.is_error, text_von(ergebnis)
    return json.loads(text_von(ergebnis))["daten"]


def _vorschlag(bestand: Bestand, nummer: str, kennung: str) -> dict[str, Any]:
    antwort = bestand.client.get(f"{V}/akten/{bestand.akte_id}/schreiben/{nummer}")
    assert antwort.status_code == 200, antwort.text
    [vorschlag] = [v for v in antwort.json()["empfaenger"] if v["kennung"] == kennung]
    return vorschlag


def _word_der_api(bestand: Bestand, nummer: str, **body: Any) -> str:
    antwort = bestand.client.post(
        f"{V}/akten/{bestand.akte_id}/schreiben/{nummer}", json=body, params={"format": "docx"}
    )
    assert antwort.status_code == 200, antwort.text
    return text_aus_word(antwort.content)


def _anzahl(fabrik: sessionmaker[Session]) -> tuple[int, int]:
    with fabrik() as session:
        return (
            session.scalar(select(func.count()).select_from(Dokument)) or 0,
            session.scalar(select(func.count()).select_from(EreignisZeile)) or 0,
        )


def _gelesen(fabrik: sessionmaker[Session]) -> list[str]:
    with fabrik() as session:
        return list(
            session.scalars(
                select(AuditEintrag.entitaet_typ).where(
                    AuditEintrag.zugang == "sprachmodell", AuditEintrag.aktion == "lesen"
                )
            )
        )


def test_entwurf_gleich_dem_word_dokument_der_oberflaeche(bestand: Bestand) -> None:
    daten = _daten(_entwurf(bestand, nummer="V-01", absender=ABSENDER))
    vorschlag = _vorschlag(bestand, "V-01", "glaeubiger")

    assert daten["empfaenger"] == "glaeubiger"
    assert daten["text"] == _word_der_api(
        bestand,
        "V-01",
        absender=ABSENDER,
        empfaenger=vorschlag["anschrift"],
        zeichen=vorschlag["zeichen"] or "",
        felder={},
    )
    assert "Beispielstadt, 08.12.2026" in daten["text"]
    assert "Vor Versand prüfen" in daten["text"]


def test_entwurf_mit_feldern_gleich_dem_der_oberflaeche(bestand: Bestand) -> None:
    felder = {"rate": "50.00", "beginn": "2027-01-01"}
    daten = _daten(
        _entwurf(bestand, nummer="V-02", absender=ABSENDER, felder=felder, zeichen="AZ 9")
    )

    assert daten["text"] == _word_der_api(
        bestand,
        "V-02",
        absender=ABSENDER,
        empfaenger=_vorschlag(bestand, "V-02", "glaeubiger")["anschrift"],
        zeichen="AZ 9",
        felder=felder,
    )
    assert {f["name"]: f["wert"] for f in daten["felder"]} == felder
    assert "Raten von 50,00\u00a0€" in daten["text"]


def test_eigener_empfaenger(bestand: Bestand) -> None:
    daten = _daten(
        _entwurf(bestand, nummer="V-01", absender=ABSENDER, empfaenger_anschrift=EIGENER_EMPFAENGER)
    )

    assert daten["empfaenger"] is None
    assert "Muster Kanzlei" in daten["text"]


def test_kein_ereignis_und_keine_ablage(bestand: Bestand) -> None:
    vorher = _anzahl(bestand.fabrik)
    _daten(_entwurf(bestand, nummer="V-01", absender=ABSENDER))
    assert _anzahl(bestand.fabrik) == vorher


def test_gemerkter_absender(bestand: Bestand) -> None:
    gemerkt = bestand.client.put(f"{V}/absender", json=ABSENDER)
    assert gemerkt.status_code == 204, gemerkt.text

    daten = _daten(_entwurf(bestand, nummer="V-01"))

    assert "Erika Beispiel" in daten["text"]
    assert sorted(_gelesen(bestand.fabrik)) == ["absender", "akte"]


def test_ohne_absender_eine_verstaendliche_meldung(bestand: Bestand) -> None:
    ergebnis = _entwurf(bestand, nummer="V-01")

    assert ergebnis.is_error
    assert text_von(ergebnis) == "Kein Absender gemerkt; absender angeben."
    assert _gelesen(bestand.fabrik) == []


def test_fehlendes_pflichtfeld(bestand: Bestand) -> None:
    ergebnis = _entwurf(bestand, nummer="V-02", absender=ABSENDER, felder={"beginn": "2027-01-01"})

    assert ergebnis.is_error
    assert text_von(ergebnis) == "Monatliche Rate fehlt."


def test_v06_nennt_den_hinweis_und_entsteht_erst_nach_bestaetigung(bestand: Bestand) -> None:
    ohne = _entwurf(bestand, nummer="V-06", absender=ABSENDER)
    assert ohne.is_error
    assert V06_HINWEIS in text_von(ohne)

    daten = _daten(_entwurf(bestand, nummer="V-06", absender=ABSENDER, bestaetigt=True))
    assert daten["bestaetigung"] == V06_HINWEIS


def test_ohne_vorausgewaehlten_empfaenger_nennt_die_vorschlaege(bestand: Bestand) -> None:
    ergebnis = _entwurf(bestand, nummer="V-05", absender=ABSENDER)
    assert ergebnis.is_error
    assert "Kein Empfänger vorausgewählt" in text_von(ergebnis)

    unbekannt = _entwurf(bestand, nummer="V-05", absender=ABSENDER, empfaenger="gibt.es.nicht")
    assert unbekannt.is_error
    assert "auskunftei." in text_von(unbekannt)


@pytest.mark.parametrize(
    "argumente",
    [
        {"nummer": "V-07"},
        {"nummer": "V-01", "empfaenger": "glaeubiger", "empfaenger_anschrift": ABSENDER},
        {"nummer": "V-01", "absender": {**ABSENDER, "telefon": "0"}},
        {"nummer": "V-01", "ablegen": True},
    ],
    ids=["unbekanntes-schreiben", "zwei-empfaenger", "unbekanntes-feld-anschrift", "ablegen"],
)
def test_ungueltige_eingabe(bestand: Bestand, argumente: dict[str, Any]) -> None:
    ergebnis = _entwurf(bestand, **argumente)
    assert ergebnis.is_error
    assert text_von(ergebnis) == UNGUELTIG


def test_unbekannte_akte(bestand: Bestand) -> None:
    ergebnis = rufe(
        bestand.verbindung,
        "schreiben_entwerfen",
        {"akte_id": "00000000-0000-4000-8000-000000000000", "nummer": "V-01", "absender": ABSENDER},
    )
    assert text_von(ergebnis) == NICHT_GEFUNDEN
