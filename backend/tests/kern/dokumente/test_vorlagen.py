# SPDX-License-Identifier: AGPL-3.0-or-later
"""Füllen von Word-Vorlagen mit docxtpl (Fachkonzept Kap. 9).

Die Vorlagen entstehen im Test mit python-docx; alle Namen sind erfunden.
"""

import io
from pathlib import Path

import pytest
from docx import Document

from app.kern.dokumente import VorlagenError, fuelle_vorlage


def vorlage(pfad: Path, *absaetze: str, kopf: str = "", fuss: str = "") -> Path:
    dokument = Document()
    for absatz in absaetze:
        dokument.add_paragraph(absatz)
    abschnitt = dokument.sections[0]
    if kopf:
        abschnitt.header.paragraphs[0].text = kopf
    if fuss:
        abschnitt.footer.paragraphs[0].text = fuss
    datei = pfad / "vorlage.docx"
    dokument.save(str(datei))
    return datei


def texte(docx: bytes) -> tuple[list[str], str, str]:
    dokument = Document(io.BytesIO(docx))
    abschnitt = dokument.sections[0]
    return (
        [p.text for p in dokument.paragraphs],
        abschnitt.header.paragraphs[0].text,
        abschnitt.footer.paragraphs[0].text,
    )


def test_platzhalter_in_text_kopf_und_fuss(tmp_path: Path) -> None:
    datei = vorlage(
        tmp_path,
        "Sehr geehrte Damen und Herren der {{ glaeubiger }},",
        "{% for zeile in zeilen %}{{ zeile }}; {% endfor %}",
        kopf="Az. {{ aktenzeichen }}",
        fuss="Vor Versand prüfen",
    )
    absaetze, kopf, fuss = texte(
        fuelle_vorlage(
            datei,
            {"glaeubiger": "Muster Inkasso GmbH", "aktenzeichen": "AZ-7", "zeilen": ["a", "b"]},
        )
    )
    assert absaetze == ["Sehr geehrte Damen und Herren der Muster Inkasso GmbH,", "a; b; "]
    assert kopf == "Az. AZ-7"
    assert fuss == "Vor Versand prüfen"


def test_sonderzeichen_bleiben_text(tmp_path: Path) -> None:
    """Eingaben mit &, < und > zerstören das XML nicht und erscheinen unverändert."""
    datei = vorlage(tmp_path, "{{ name }}")
    absaetze, _, _ = texte(fuelle_vorlage(datei, {"name": 'A & B <x> "y"'}))
    assert absaetze == ['A & B <x> "y"']


def test_fehlender_platzhalter_ist_ein_fehler(tmp_path: Path) -> None:
    """Ein Schreiben mit leerer Stelle statt Aktenzeichen darf nicht entstehen."""
    datei = vorlage(tmp_path, "Az. {{ aktenzeichen }}")
    with pytest.raises(VorlagenError, match="aktenzeichen"):
        fuelle_vorlage(datei, {})


def test_vorlage_kann_nicht_aus_der_sandbox(tmp_path: Path) -> None:
    """Vorlagen pflegen Menschen in Word; sie dürfen keinen Python-Code erreichen."""
    datei = vorlage(tmp_path, "{{ name.__class__.__mro__ }}")
    with pytest.raises(VorlagenError, match="unzulässig"):
        fuelle_vorlage(datei, {"name": "x"})


def test_kaputte_vorlage(tmp_path: Path) -> None:
    datei = vorlage(tmp_path, "{% if %}")
    with pytest.raises(VorlagenError):
        fuelle_vorlage(datei, {})


def test_keine_docx_datei(tmp_path: Path) -> None:
    datei = tmp_path / "vorlage.docx"
    datei.write_bytes(b"kein zip")
    with pytest.raises(VorlagenError):
        fuelle_vorlage(datei, {})


def test_fehlende_datei(tmp_path: Path) -> None:
    with pytest.raises(VorlagenError, match="nicht gefunden"):
        fuelle_vorlage(tmp_path / "fehlt.docx", {})
