# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die Word-Vorlagen V-01 bis V-06 unter ``vorlagen/verbindlichkeiten/`` (Fachkonzept Kap. 9).

Geprüft wird an den echten Dateien: Lesefassung aktuell, alle Platzhalter gefüllt, Deckblatt
„Vor Versand prüfen“, nur die Normen aus Kap. 9, der Hinweis zu V-06 im Wortlaut. Alle Namen
sind erfunden.
"""

import io
import re
from datetime import date

import pytest
from docx import Document

from app.kern.dokumente import fuelle_vorlage
from app.module.verbindlichkeiten.schreiben import (
    SCHREIBEN,
    V06_HINWEIS,
    Aktenangaben,
    Postanschrift,
    Schreibenart,
    kontext,
    schreibenart,
)
from tests.module.verbindlichkeiten.schreiben.lesefassung import lesefassung

NUMMERN = [a.nummer for a in SCHREIBEN]

FELDER: dict[str, dict[str, str | bool]] = {
    "V-01": {},
    "V-02": {"rate": "75", "beginn": "2027-01-15"},
    "V-03": {"ausgleich_am": "2026-11-30", "titel": "Vollstreckungsbescheid AG Musterort"},
    "V-04": {
        "dr_aktenzeichen": "DR II 123/26",
        "gerichtsvollzieher": "Gerichtsvollzieherin Beispiel",
        "eintragungsanordnung_am": "2025-03-01",
        "glaeubiger": "Muster Inkasso GmbH",
        "nachweis_quittung": True,
        "nachweis_titel": True,
    },
    "V-05": {"geburtsdatum": "1980-05-17", "fruehere_anschrift": "Altweg 2, 12345 Altstadt"},
    "V-06": {},
}

# Kap. 9, Spalte „Grundlage“: jede Norm, die ein Schreiben nennt; V-01 nennt keine.
NORMEN: dict[str, set[str]] = {
    "V-01": set(),
    "V-02": {"§ 366 Abs. 1 BGB"},
    "V-03": {"§ 368 BGB", "§ 371 BGB analog"},
    "V-04": {"§ 882e Abs. 3 Nr. 1 ZPO"},
    "V-05": {"Art. 15 DSGVO"},
    "V-06": {"§ 214 Abs. 1 BGB"},
}
NORM = re.compile(r"§+ [^()]*?(?:BGB|ZPO)(?: analog)?|Art\. \d+[^()]*?DSGVO")


def erzeuge(art: Schreibenart, felder: dict[str, str | bool]) -> list[str]:
    werte = kontext(
        art,
        akte=Aktenangaben("Muster Inkasso GmbH", "AZ-7"),
        absender=Postanschrift("Erika Beispiel", ("Testweg 1",), "12345", "Beispielstadt"),
        empfaenger=Postanschrift("Muster Inkasso GmbH", ("Postfach 1",), "54321", "Musterort"),
        felder=felder,
        heute=date(2026, 12, 8),
        bestaetigt=True,
    )
    dokument = Document(io.BytesIO(fuelle_vorlage(art.vorlage.pfad(), werte)))
    return [absatz.text for absatz in dokument.paragraphs]


def teile(absaetze: list[str]) -> tuple[str, str]:
    """Deckblatt und Schreiben; getrennt am Satz, der das Deckblatt beendet."""
    text = "\n".join(absaetze)
    deckblatt, _, schreiben = text.partition("nicht diese Seite.")
    return deckblatt, schreiben


@pytest.mark.parametrize("nummer", NUMMERN)
def test_lesefassung_ist_aktuell(nummer: str) -> None:
    """Die .txt neben der Vorlage ist der Text der Word-Datei (Review im Pull Request)."""
    vorlage = schreibenart(nummer).vorlage.pfad()
    assert vorlage.with_suffix(".txt").read_text(encoding="utf-8") == lesefassung(vorlage), (
        "Lesefassung veraltet: uv run python -m "
        "tests.module.verbindlichkeiten.schreiben.lesefassung"
    )


@pytest.mark.parametrize("nummer", NUMMERN)
def test_alle_platzhalter_gefuellt(nummer: str) -> None:
    text = "\n".join(erzeuge(schreibenart(nummer), FELDER[nummer]))
    assert "{{" not in text
    assert "{%" not in text
    assert "Erika Beispiel" in text
    assert "Beispielstadt, 08.12.2026" in text


@pytest.mark.parametrize("nummer", NUMMERN)
def test_deckblatt_vor_versand_pruefen(nummer: str) -> None:
    """Kap. 9: Jeder Entwurf trägt den Vermerk „Vor Versand prüfen“."""
    absaetze = erzeuge(schreibenart(nummer), FELDER[nummer])
    assert absaetze[:2] == ["Hinweis für Sie – nicht mitsenden", "Vor Versand prüfen"]
    deckblatt, schreiben = teile(absaetze)
    assert schreiben.strip()
    assert "Sehr geehrte Damen und Herren," not in deckblatt


@pytest.mark.parametrize("nummer", NUMMERN)
def test_nur_normen_aus_kapitel_9(nummer: str) -> None:
    _, schreiben = teile(erzeuge(schreibenart(nummer), FELDER[nummer]))
    assert set(NORM.findall(schreiben)) == NORMEN[nummer]


def test_v06_hinweis_im_wortlaut_auf_dem_deckblatt() -> None:
    deckblatt, schreiben = teile(erzeuge(schreibenart("V-06"), {}))
    assert V06_HINWEIS in deckblatt
    assert "Einrede der Verjährung" in schreiben


def test_v03_ohne_titel() -> None:
    """Kap. 6: Den Titel herausverlangen nur bei einem Titel."""
    _, schreiben = teile(erzeuge(schreibenart("V-03"), {"ausgleich_am": "2026-11-30"}))
    assert "Vollstreckungstitel" not in schreiben
    assert set(NORM.findall(schreiben)) == {"§ 368 BGB"}
    assert "die Quittung an die oben genannte Anschrift" in schreiben


def test_v04_hinweise_der_gerichte() -> None:
    """Merkblätter der Gerichte (Vorgabe vom 07.12.2026)."""
    deckblatt, schreiben = teile(erzeuge(schreibenart("V-04"), FELDER["V-04"]))
    assert "für jede Eintragung einen eigenen Antrag" in deckblatt
    assert "Ratenzahlungsvereinbarung oder die bloße Zustimmung" in deckblatt
    assert "mit der Post" in deckblatt
    assert "Bayern" in deckblatt
    for zeile in (
        "DR-Aktenzeichen des Gerichtsvollziehers: DR II 123/26",
        "Gerichtsvollzieher: Gerichtsvollzieherin Beispiel",
        "Datum der Eintragungsanordnung: 01.03.2025",
        "Gläubiger: Muster Inkasso GmbH",
        "– die Quittung des Gläubigers",
        "– den vom Gläubiger zurückgegebenen Vollstreckungstitel",
    ):
        assert zeile in schreiben


def test_v05_ohne_glaeubiger() -> None:
    """Die Datenkopie fragt allgemein; sie nennt der Auskunftei keine Forderung."""
    _, schreiben = teile(erzeuge(schreibenart("V-05"), FELDER["V-05"]))
    assert "Muster Inkasso" not in schreiben.split("Sehr geehrte", 1)[1]
    assert "Geburtsdatum: 17.05.1980" in schreiben
