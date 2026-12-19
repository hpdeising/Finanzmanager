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
        "geburtsdatum": "1980-05-17",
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


def erzeuge(
    art: Schreibenart, felder: dict[str, str | bool], *, behaupteter_titel: bool = False
) -> list[str]:
    werte = kontext(
        art,
        akte=Aktenangaben("Muster Inkasso GmbH", "AZ-7", behaupteter_titel=behaupteter_titel),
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


@pytest.mark.parametrize("nummer", NUMMERN)
def test_deckblatt_ohne_normen(nummer: str) -> None:
    """Normen stehen nur im Schreiben (Vorgabe vom 08.12.2026)."""
    deckblatt, _ = teile(erzeuge(schreibenart(nummer), FELDER[nummer]))
    assert NORM.findall(deckblatt) == []
    assert "§" not in deckblatt


@pytest.mark.parametrize("nummer", ["V-01", "V-06"])
def test_kein_anerkenntnis(nummer: str) -> None:
    _, schreiben = teile(erzeuge(schreibenart(nummer), FELDER[nummer]))
    assert "Dieses Schreiben ist kein Anerkenntnis der Forderung." in schreiben


def test_v01_abtretung() -> None:
    _, schreiben = teile(erzeuge(schreibenart("V-01"), {}))
    assert (
        "– falls die Forderung abgetreten wurde: den ursprünglichen Gläubiger und das Datum "
        "der Abtretung." in schreiben
    )


KOPIE_DES_TITELS = (
    "Bitte senden Sie mir außerdem eine Kopie des Titels, auf den Sie die Forderung stützen."
)


@pytest.mark.parametrize("nummer", NUMMERN)
@pytest.mark.parametrize("behauptet", [False, True])
def test_kopie_des_titels_nur_in_v01_bei_behauptetem_titel(nummer: str, behauptet: bool) -> None:
    """Entscheidung vom 18.12.2026: V-01 bittet bei einem nur behaupteten Titel um eine Kopie
    (Kap. 5.5, E-59); ohne ihn fehlt der Satz, auch als leerer Absatz."""
    absaetze = erzeuge(schreibenart(nummer), FELDER[nummer], behaupteter_titel=behauptet)
    _, schreiben = teile(absaetze)
    erwartet = behauptet and nummer == "V-01"
    assert (KOPIE_DES_TITELS in schreiben) is erwartet
    if nummer == "V-01":
        aufstellung = absaetze.index(
            "Bitte senden Sie mir die Aufstellung an die oben genannte Anschrift."
        )
        assert absaetze[aufstellung + 1] == (
            KOPIE_DES_TITELS
            if behauptet
            else "Dieses Schreiben ist kein Anerkenntnis der Forderung."
        )


def test_v02_vollstreckung_und_hinweis_zur_verjaehrung() -> None:
    deckblatt, schreiben = teile(erzeuge(schreibenart("V-02"), FELDER["V-02"]))
    assert (
        "Solange ich die Raten vereinbarungsgemäß zahle, bitte ich Sie, von "
        "Vollstreckungsmaßnahmen abzusehen." in schreiben
    )
    assert (
        "Ein Ratenangebot und jede gezahlte Rate erkennen die Forderung an. Läuft die "
        "Verjährung noch, beginnt sie damit neu. Ist die Forderung möglicherweise schon "
        "verjährt, lassen Sie das vor dem Versand prüfen: Was Sie auf eine verjährte Forderung "
        "zahlen, bekommen Sie in der Regel nicht zurück." in deckblatt
    )
    assert "Ein Ratenangebot" not in schreiben


def test_v03_mit_titel_und_frist() -> None:
    _, schreiben = teile(erzeuge(schreibenart("V-03"), FELDER["V-03"]))
    assert (
        "– mir die vollstreckbare Ausfertigung des Vollstreckungstitels herauszugeben "
        "(§ 371 BGB analog): Vollstreckungsbescheid AG Musterort." in schreiben
    )
    assert (
        "Bitte senden Sie mir beides innerhalb von zwei Wochen nach Erhalt dieses Schreibens "
        "an die oben genannte Anschrift." in schreiben
    )


def test_v06_hinweis_im_wortlaut_auf_dem_deckblatt() -> None:
    deckblatt, schreiben = teile(erzeuge(schreibenart("V-06"), {}))
    assert V06_HINWEIS in deckblatt
    assert "Einrede der Verjährung" in schreiben


def test_v03_ohne_titel() -> None:
    """Kap. 6: Den Titel herausverlangen nur bei einem Titel."""
    _, schreiben = teile(erzeuge(schreibenart("V-03"), {"ausgleich_am": "2026-11-30"}))
    assert "Vollstreckungstitel" not in schreiben
    assert set(NORM.findall(schreiben)) == {"§ 368 BGB"}
    assert (
        "Bitte senden Sie mir die Quittung innerhalb von zwei Wochen nach Erhalt dieses "
        "Schreibens an die oben genannte Anschrift." in schreiben
    )


def test_v04_hinweise_der_gerichte() -> None:
    """Merkblätter der Gerichte (Vorgabe vom 07.12.2026)."""
    deckblatt, schreiben = teile(erzeuge(schreibenart("V-04"), FELDER["V-04"]))
    assert "für jede Eintragung einen eigenen Antrag" in deckblatt
    assert "Ratenzahlungsvereinbarung oder die bloße Zustimmung" in deckblatt
    assert "mit der Post" in deckblatt
    assert "Bayern" in deckblatt
    assert (
        "Bewahren Sie das Original des Titels auf. Verlangt das Gericht es, reichen Sie es nach."
        in deckblatt
    )
    for zeile in (
        "Schuldner: Erika Beispiel, Testweg 1, 12345 Beispielstadt",
        "Geburtsdatum: 17.05.1980",
        "DR-Aktenzeichen des Gerichtsvollziehers: DR II 123/26",
        "Gerichtsvollzieher: Gerichtsvollzieherin Beispiel",
        "Datum der Eintragungsanordnung: 01.03.2025",
        "Gläubiger: Muster Inkasso GmbH",
        "– die Quittung des Gläubigers",
        "– eine Kopie des vom Gläubiger zurückgegebenen Vollstreckungstitels",
    ):
        assert zeile in schreiben


def test_v04_geburtsdatum_freiwillig() -> None:
    felder = {k: v for k, v in FELDER["V-04"].items() if k != "geburtsdatum"}
    _, schreiben = teile(erzeuge(schreibenart("V-04"), felder))
    assert "Geburtsdatum" not in schreiben


def test_v05_ohne_glaeubiger() -> None:
    """Die Datenkopie fragt allgemein; sie nennt der Auskunftei keine Forderung."""
    _, schreiben = teile(erzeuge(schreibenart("V-05"), FELDER["V-05"]))
    assert "Muster Inkasso" not in schreiben.split("Sehr geehrte", 1)[1]
    assert "Geburtsdatum: 17.05.1980" in schreiben
    assert (
        "Bitte geben Sie dabei auch an, woher Sie die Daten haben, an wen Sie sie übermittelt "
        "haben und welche Scorewerte Sie zu meiner Person gespeichert oder übermittelt haben."
        in schreiben
    )
