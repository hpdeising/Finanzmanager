# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die Word-Vorlagen F-01 und F-02 unter ``vorlagen/forderungen/`` (Fachkonzept Kap. 9, E-70).

Geprüft wird an den echten Dateien: Lesefassung aktuell, alle Platzhalter gefüllt, Deckblatt
„Vor Versand prüfen“, keine Norm und keine Drohung. Alle Namen sind erfunden.
"""

import io
import re

import pytest
from docx import Document

from app.module.forderungen.schreiben import VORLAGEN, als_word
from tests.module.forderungen.lesefassung import ORDNER, lesefassung

WERTE: dict[str, object] = {
    "absender": "Erika Beispiel\nTestweg 1\n12345 Teststadt",
    "absender_name": "Erika Beispiel",
    "empfaenger": "Max Muster\nMusterweg 4\n12345 Musterstadt",
    "ort": "Teststadt",
    "datum": "01.12.2026",
    "stichtag": "30.11.2026",
    "bezeichnung": "Darlehen & Zubehör",
    "rechtsgrund": "Privates Darlehen",
    "zahlbar_bis": "31.12.2026",
    "zahlungsweg": "DE02 1203 0000 0000 2020 51",
    "bestandteile": ["Hauptforderung vom 01.02.2025: 500,00 €"],
    "zinszeilen": ["Hauptforderung, 01.03.2025 bis 30.11.2026, 4 % auf 500,00 €: 35,00 €"],
    "zahlungen": ["01.05.2025: 100,00 €, angerechnet auf Hauptforderung 100,00 €"],
    "verzichte": ["01.06.2025: 10,00 €"],
    "hauptforderung": "390,00 €",
    "zinsen": "35,00 €",
    "kosten": "0,00 €",
    "offen": "425,00 €",
    "ueberzahlung": "",
}
VERBOTEN = re.compile(
    r"§|BGB|ZPO|Verzug|Mahn|Frist|Gericht|Anwalt|Inkasso|Klage|Vollstreck|Verjähr", re.IGNORECASE
)


def absaetze(nummer: str, **werte: object) -> list[str]:
    dokument = Document(io.BytesIO(als_word(nummer, WERTE | werte)))
    return [p.text for p in dokument.paragraphs]


@pytest.mark.parametrize("nummer", VORLAGEN)
def test_lesefassung_ist_aktuell(nummer: str) -> None:
    datei = ORDNER / f"{nummer}.docx"
    assert datei.with_suffix(".txt").read_text(encoding="utf-8") == lesefassung(datei)


@pytest.mark.parametrize("nummer", VORLAGEN)
def test_deckblatt_und_alle_platzhalter_gefuellt(nummer: str) -> None:
    zeilen = absaetze(nummer)
    assert zeilen[:2] == ["Hinweis für Sie – nicht mitsenden", "Vor Versand prüfen"]
    text = "\n".join(zeilen)
    assert "{" not in text
    for wert in ("Max Muster", "Darlehen & Zubehör", "425,00 €", "30.11.2026"):
        assert wert in text


@pytest.mark.parametrize("nummer", VORLAGEN)
def test_keine_norm_keine_drohung(nummer: str) -> None:
    assert VERBOTEN.search((ORDNER / f"{nummer}.txt").read_text(encoding="utf-8")) is None


def test_leere_abschnitte_entfallen() -> None:
    leer: list[str] = []
    zeilen = absaetze("F-02", zinszeilen=leer, zahlungen=leer, verzichte=leer, rechtsgrund="")
    assert not {"Zinsen", "Zahlungen", "Erlassen"} & set(zeilen)
    assert not [z for z in zeilen if z.startswith(("Grund der Forderung", "Zu viel"))]
    assert "Zu viel gezahlt: 5,00 €" in "\n".join(absaetze("F-02", ueberzahlung="5,00 €"))
    ohne = "\n".join(absaetze("F-01", zahlbar_bis="", zahlungsweg=""))
    assert "Bitte zahlen Sie den offenen Betrag." in ohne
    assert "Zahlung an" not in ohne
