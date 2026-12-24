# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text aus PDFs in einem eigenen Prozess (Fachkonzept 11.1, 12; E-67). Alle Texte sind erfunden."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.kern.dokumente import pdfprozess, pdftext
from app.kern.dokumente.pdftext import Lesefehler, Lesegrenzen, PdfNichtLesbarError, lies_pdftext
from tests.kern.dokumente.pdfs import pdf_das_sich_aufblaeht, pdf_mit_text


def art(daten: bytes, grenzen: Lesegrenzen = pdftext.GRENZEN) -> Lesefehler:
    with pytest.raises(PdfNichtLesbarError) as fehler:
        lies_pdftext(daten, grenzen)
    return fehler.value.art


def test_text_je_seite() -> None:
    text = lies_pdftext(pdf_mit_text("Muster Inkasso\nForderung: 1.234,56 €", "", "Größe (müßig)"))
    assert text.seiten == ("Muster Inkasso\nForderung: 1.234,56 €", "", "Größe (müßig)")
    assert text.ohne_text == (2,)
    assert text.hat_textebene


def test_scan_hat_keine_textebene() -> None:
    text = lies_pdftext(pdf_mit_text("", ""))
    assert text.ohne_text == (1, 2)
    assert not text.hat_textebene


@pytest.mark.parametrize("daten", [b"", b"%PDF-1.7\n", b"%PDF-1.7\n" + b"\x00\xff" * 500])
def test_beschaedigtes_pdf(daten: bytes) -> None:
    assert art(daten) is Lesefehler.UNLESBAR


def test_zu_viele_seiten() -> None:
    assert len(lies_pdftext(pdf_mit_text(*["Seite"] * 50)).seiten) == 50
    assert art(pdf_mit_text(*["Seite"] * 51)) is Lesefehler.SEITEN


def test_zu_viel_text() -> None:
    assert art(pdf_mit_text("x" * 50), Lesegrenzen(zeichen=49)) is Lesefehler.ZEICHEN


def test_zu_viel_speicher() -> None:
    """Ein kleines PDF, das sich auf 1 GiB entpackt, endet an der Grenze, nicht im Backend."""
    daten = pdf_das_sich_aufblaeht(1024 * 1024 * 1024)
    assert len(daten) < 20 * 1024 * 1024
    assert art(daten) in {Lesefehler.SPEICHER, Lesefehler.UNLESBAR}


def test_zu_viel_zeit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    skript = tmp_path / "haengt.py"
    skript.write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(pdftext, "_SKRIPT", skript)
    assert art(b"%PDF-", Lesegrenzen(sekunden=1)) is Lesefehler.ZEIT


def test_kaputte_antwort_des_prozesses(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    skript = tmp_path / "luegt.py"
    monkeypatch.setattr(pdftext, "_SKRIPT", skript)
    for ausgabe in ("kein JSON", "[]", '{"seiten": []}', '{"seiten": [1]}', '{"fehler": "neu"}'):
        skript.write_text(f"print({ausgabe!r})\n")
        assert art(b"%PDF-") is Lesefehler.UNLESBAR
    skript.write_text("print('x' * 10_000_000)\n")
    assert art(b"%PDF-") is Lesefehler.ZEICHEN


def test_prozess_ohne_umgebung(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Der Prozess sieht keine Umgebungsvariable des Backends, also auch keine Zugangsdaten."""
    monkeypatch.setenv("FINANZMANAGER_DATABASE_URL", "erfunden-geheim")
    skript = tmp_path / "umgebung.py"
    skript.write_text(
        "import json, os\n"
        "namen = [n for n in os.environ if n != 'LC_CTYPE']\n"
        "print(json.dumps({'seiten': ['Namen: ' + ' '.join(namen)]}))\n"
    )
    monkeypatch.setattr(pdftext, "_SKRIPT", skript)
    assert lies_pdftext(b"%PDF-").seiten == ("Namen: ",)


def test_nach_den_grenzen_keine_datei_und_keine_verbindung() -> None:
    """Sobald der Prozess liest, kann er nichts mehr öffnen (E-67)."""
    code = (
        "import runpy, socket, sys\n"
        f"m = runpy.run_path({pdfprozess.__file__!r})\n"
        "m['lade_alles']()\n"
        "m['begrenze'](512 * 1024 * 1024, 20)\n"
        "for name, versuch in (('datei', lambda: open('/etc/hostname')),\n"
        "                      ('netz', socket.socket)):\n"
        "    try:\n"
        "        versuch()\n"
        "    except OSError as fehler:\n"
        "        print(name, fehler.errno)\n"
    )
    ergebnis = subprocess.run(  # noqa: S603 - fester Aufruf
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True, timeout=30
    )
    assert ergebnis.stdout.split() == ["datei", "24", "netz", "24"]


def test_meldungen_nennen_keinen_inhalt() -> None:
    assert set(pdftext.MELDUNGEN) == set(Lesefehler)


def test_steuerzeichen_werden_leerzeichen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    skript = tmp_path / "steuerzeichen.py"
    skript.write_text(
        "import json\nprint(json.dumps({'seiten': ['a\\x00b\\u202ec\\ud800\\nd']}))\n"
    )
    monkeypatch.setattr(pdftext, "_SKRIPT", skript)
    assert lies_pdftext(b"%PDF-").seiten == ("a b c \nd",)
