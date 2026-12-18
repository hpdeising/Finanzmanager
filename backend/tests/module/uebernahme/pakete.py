# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pakete für die Tests der Abschnitte: das Beispielpaket aus ``docs/import`` und Golden Files.

Das Beispielpaket ist ``docs/import/beispiel.json`` als ``paket.json`` mit den erfundenen
Dokumenten unter ``docs/import/dokumente``. Ein Golden File wird zu einer Akte im Paket, ohne
seine Erwartungswerte zu berühren; Festschreibungen übernimmt das Programm nicht (E-63). Alle
Namen und Werte sind erfunden.
"""

import copy
import io
import json
import secrets
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, cast

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.dokumente import Ablage
from app.kern.sicherheit import jetzt
from app.kern.sicherheit.einladung import GewaehlteBetriebsart, lade_ein, nimm_an
from app.kern.sicherheit.modelle import Benutzer
from app.kern.uebernahme import Bericht, uebernimm
from app.module.verbindlichkeiten.domain import Titelart
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.golden.faelle import Fall, lies_fall
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json

IMPORT = Path(__file__).resolve().parents[4] / "docs" / "import"
GOLDEN = Path(__file__).resolve().parents[2] / "golden" / "verbindlichkeiten" / "konstruiert"


def beispiel_json() -> dict[str, Any]:
    """``docs/import/beispiel.json`` als frisches Objekt, das ein Test ändern darf."""
    return cast("dict[str, Any]", json.loads((IMPORT / "beispiel.json").read_text("utf-8")))


def beispiel_dateien() -> dict[str, bytes]:
    return {
        f"dokumente/{pfad.name}": pfad.read_bytes()
        for pfad in sorted((IMPORT / "dokumente").iterdir())
    }


def beispielpaket(paket: Mapping[str, object] | None = None) -> bytes:
    """Das Beispielpaket als ZIP; ``paket`` ersetzt ``beispiel.json``. Beigelegt werden die
    Dokumente, die das Paket nennt; eine ungenannte Datei lehnt der Rahmen ab."""
    inhalt = paket if paket is not None else beispiel_json()
    text = json.dumps(inhalt)
    return archiv(inhalt, {n: d for n, d in beispiel_dateien().items() if f'"{n}"' in text})


def lauf(app: Engine, person: Person, ablage: Ablage, roh: bytes, *, echt: bool = True) -> Bericht:
    with Session(app) as session:
        return uebernimm(
            io.BytesIO(roh),
            session=session,
            benutzer_id=person.benutzer_id,
            dek=person.dek,
            ablage=ablage,
            echt=echt,
        )


def zahlen(bericht: Bericht) -> dict[str, tuple[int, int, int, int]]:
    return {
        feld: (z.gelesen, z.uebernommen, z.uebersprungen, z.gescheitert)
        for feld, z in bericht.abschnitte.items()
    }


# --- Golden Files als Paket ----------------------------------------------------------------

GLAEUBIGER = {"herkunft": "G-GOLDEN", "name": "Muster Gläubigerin AG", "art": "originaerglaeubiger"}
_PARAMETER = ("anrechnung", "tageszaehlung", "zinsbeginn", "zahltag", "teilung", "teilungstage")
_TITELARTEN = {art.value for art in Titelart}


def _text(wert: object) -> object:
    """YAML liest Daten als ``date``; im Paket stehen sie als ``JJJJ-MM-TT``."""
    return wert.isoformat() if isinstance(wert, date) else wert


def _als_text(werte: Mapping[str, object]) -> dict[str, object]:
    return {name: _text(wert) for name, wert in werte.items()}


def golden_akte(fall: Fall) -> dict[str, object]:
    """Akte eines Golden Files für das Paket, mit Herkunft nach seiner Kennung."""
    daten = copy.deepcopy(fall.daten)
    akte = cast("dict[str, object]", daten["akte"])
    parameter: dict[str, object] = {}
    for name in _PARAMETER:
        if name in akte:
            wert = akte[name]
            parameter[name] = (
                [_text(t) for t in cast("list[object]", wert)] if isinstance(wert, list) else wert
            )
    bestandteile: list[dict[str, object]] = []
    for kennung, bestandteil in zip(
        fall.kennungen, cast("list[dict[str, object]]", daten["bestandteile"]), strict=True
    ):
        regel = cast("dict[str, object]", bestandteil.pop("zinsregel"))
        bestandteile.append(
            {"kennung": kennung, **_als_text(bestandteil), "zinsregeln": [_als_text(regel)]}
        )
    ergebnis: dict[str, object] = {
        "herkunft": fall.id,
        "glaeubiger": GLAEUBIGER["herkunft"],
        "verbraucherdarlehen": akte["verbraucherdarlehen"],
        "parameter": parameter,
        "bestandteile": bestandteile,
        "zahlungen": [
            _als_text(z) for z in cast("list[dict[str, object]]", daten.get("zahlungen", []))
        ],
        "ereignisse": [
            _als_text(e) for e in cast("list[dict[str, object]]", daten.get("ereignisse", []))
        ],
    }
    if "eroeffnet_am" in akte:
        ergebnis["eroeffnet_am"] = _text(akte["eroeffnet_am"])
    titelart = cast("str", akte["titelart"])
    if titelart in _TITELARTEN:  # sonst nicht_tituliert
        ergebnis["titel"] = [
            {
                "schluessel": "T1",
                "art": titelart,
                "stelle": "Amtsgericht Musterstadt",
                "aktenzeichen": "00-0000000-0-0",
                "nachweis": "liegt_vor",
            }
        ]
    return ergebnis


def golden_fall(kennung: str) -> Fall:
    return lies_fall(GOLDEN / f"{kennung}.yaml")


def golden_paket(*faelle: Fall, **weiteres: object) -> bytes:
    return archiv(
        paket_json(
            glaeubiger=[GLAEUBIGER],
            akten=[golden_akte(fall) for fall in faelle],
            **weiteres,
        )
    )


# --- Haushalt mit zwei Personen ------------------------------------------------------------


def zweite_person(app: Engine, erste: Person, betriebsart: GewaehlteBetriebsart) -> Person:
    """Die erste Person lädt ein, die zweite nimmt an, wie über die Oberfläche (E-53)."""
    anmeldename = f"person-{secrets.token_hex(4)}"
    with Session(app) as session:
        handle_als(session, erste.benutzer_id)
        verwalter = session.get_one(Benutzer, erste.benutzer_id)
        _, code = lade_ein(
            session,
            verwalter=verwalter,
            dek=erste.dek,
            betriebsart=betriebsart,
            hasher=GUENSTIG,
            zeitpunkt=jetzt(),
        )
        session.commit()
    with Session(app) as session:
        benutzer, zugang = nimm_an(
            session,
            code=code,
            anmeldename=anmeldename,
            passwort=PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=jetzt(),
        )
        handle_als(session, benutzer.id)
        session.commit()
        return Person(erste.haushalt_id, benutzer.id, anmeldename, zugang.dek)
