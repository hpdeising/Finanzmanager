# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bericht und Protokoll der Übernahme ohne personenbezogene Daten (Kap. 8, E-63; CLAUDE.md).

Weder die Ausgabe des Skripts noch das Protokoll nennen Namen, IBAN, Aktenzeichen, Texte oder
Beträge aus dem Paket, auch nicht bei gescheiterten, übersprungenen oder abgelehnten Einheiten.
Einzige Ausnahme ist die Differenz der Gegenprobe in der Ausgabe des Skripts, nie im Protokoll.
Alle Werte sind erfunden.
"""

import logging

import pytest
from sqlalchemy import Engine

from app.kern.dokumente import Ablage
from tests.kern.uebernahme.testmodul import Person
from tests.module.uebernahme.pakete import beispiel_json, beispielpaket, lauf

NAME = "Erika Musterfrau-Wolkenkuckuck"
IBAN = "DE89370400440532013000"
AKTENZEICHEN = "AZ-WOLKE-4711"
RECHTSGRUND = "Kaufvertrag über einen Wolkenkuckuck"
BETRAG = "4711.42"
GEHEIM = (NAME, IBAN, AKTENZEICHEN, RECHTSGRUND, BETRAG, "Muster Versand", "Muster Inkasso")


def paket_mit_fehlern() -> bytes:
    paket = beispiel_json()
    paket["glaeubiger"][0].update(name=NAME, iban=IBAN)
    erste = paket["akten"][0]
    erste.update(rechtsgrund=RECHTSGRUND)
    erste["aktenzeichen"][0]["aktenzeichen"] = AKTENZEICHEN
    erste["zahlungen"][0]["betrag"] = BETRAG
    # Abweichung in der Gegenprobe
    erste["vergleichswert"] = {"stichtag": "2022-07-31", "restschuld": "12.34"}
    zweite = beispiel_json()["akten"][0]
    zweite.update(herkunft="A-002", rechtsgrund=RECHTSGRUND)
    zweite["aktenzeichen"][0].update(vertreter="V-FEHLT", aktenzeichen=AKTENZEICHEN)
    paket["akten"].append(zweite)
    return beispielpaket(paket)


def pruefe(text: str) -> None:
    for wert in GEHEIM:
        assert wert not in text


@pytest.mark.parametrize("echt", [False, True])
def test_bericht_und_protokoll_ohne_personenbezug(
    app: Engine,
    person: Person,
    ablage: Ablage,
    caplog: pytest.LogCaptureFixture,
    echt: bool,
) -> None:
    caplog.set_level(logging.DEBUG)
    ausgabe = ""
    for _ in range(2):  # der zweite Lauf überspringt
        bericht = lauf(app, person, ablage, paket_mit_fehlern(), echt=echt)
        assert bericht.gescheitert
        ausgabe = "\n".join(bericht.zeilen())
        pruefe(ausgabe)
        pruefe(bericht.protokoll())
    # Die erlaubte Ausnahme: die Differenz der Gegenprobe, nur in der Ausgabe des Skripts.
    assert "weicht um -12.34 Euro ab" in ausgabe
    pruefe(caplog.text)
    assert "12.34" not in caplog.text


def test_abgelehntes_paket_ohne_personenbezug(
    app: Engine, person: Person, ablage: Ablage, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    paket = beispiel_json()
    paket["akten"][0].update(farbe=NAME, rechtsgrund=12)
    paket["akten"][0]["zahlungen"][0]["betrag"] = BETRAG + "9"
    paket["glaeubiger"][0]["iban"] = IBAN + "X"
    bericht = lauf(app, person, ablage, beispielpaket(paket))
    assert bericht.abgelehnt
    pruefe("\n".join(bericht.zeilen()))
    pruefe(bericht.protokoll())
    pruefe(caplog.text)
