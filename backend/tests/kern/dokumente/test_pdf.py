# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF aus Word über Gotenberg (Fachkonzept Kap. 9).

Die Anfrage selbst prüft ein kleiner Server im Test. Die Umwandlung prüft ein echtes
Gotenberg unter ``FINANZMANAGER_TEST_GOTENBERG_URL``; fehlt die Variable, schlägt der Test
fehl und wird nicht übersprungen (CLAUDE.md, CONTRIBUTING.md „Gotenberg für Tests“).
"""

import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from email import message_from_bytes
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from docx import Document

from app.kern.dokumente import (
    GOTENBERG_URL_VARIABLE,
    Gotenberg,
    PdfError,
    fuelle_vorlage,
    gotenberg_aus_umgebung,
)

TEST_GOTENBERG_URL_VARIABLE = "FINANZMANAGER_TEST_GOTENBERG_URL"
DOCX_TYP = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class Antwort:
    status: int = 200
    inhalt: bytes = b"%PDF-1.7\n%%EOF\n"
    typ: str = "application/pdf"


@dataclass
class Aufzeichnung:
    antwort: Antwort = field(default_factory=Antwort)
    pfad: str = ""
    kopf: dict[str, str] = field(default_factory=dict[str, str])
    rumpf: bytes = b""


@pytest.fixture
def server() -> Iterator[tuple[str, Aufzeichnung]]:
    aufzeichnung = Aufzeichnung()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            laenge = int(self.headers["Content-Length"])
            aufzeichnung.pfad = self.path
            aufzeichnung.kopf = {k.lower(): v for k, v in self.headers.items()}
            aufzeichnung.rumpf = self.rfile.read(laenge)
            antwort = aufzeichnung.antwort
            self.send_response(antwort.status)
            self.send_header("Content-Type", antwort.typ)
            self.send_header("Content-Length", str(len(antwort.inhalt)))
            self.end_headers()
            self.wfile.write(antwort.inhalt)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            """Keine Ausgabe im Testprotokoll."""

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    faden = threading.Thread(target=httpd.serve_forever, daemon=True)
    faden.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", aufzeichnung
    finally:
        httpd.shutdown()
        httpd.server_close()


def teile(aufzeichnung: Aufzeichnung) -> list[Message]:
    kopf = f"Content-Type: {aufzeichnung.kopf['content-type']}\r\n\r\n".encode()
    nachricht = message_from_bytes(kopf + aufzeichnung.rumpf)
    assert nachricht.is_multipart()
    nutzlast: object = nachricht.get_payload()
    assert isinstance(nutzlast, list)
    return [teil for teil in nutzlast if isinstance(teil, Message)]  # pyright: ignore[reportUnknownVariableType]


def test_anfrage_an_libreoffice(server: tuple[str, Aufzeichnung]) -> None:
    basis, aufzeichnung = server
    pdf = Gotenberg(basis + "/").docx_zu_pdf(b"docx-inhalt")
    assert pdf.startswith(b"%PDF-")
    assert aufzeichnung.pfad == "/forms/libreoffice/convert"
    (teil,) = teile(aufzeichnung)
    assert teil.get_content_type() == DOCX_TYP
    assert teil.get_param("name", header="content-disposition") == "files"
    assert teil.get_filename() == "schreiben.docx"
    assert teil.get_payload(decode=True) == b"docx-inhalt"


def test_fehlerstatus(server: tuple[str, Aufzeichnung]) -> None:
    basis, aufzeichnung = server
    aufzeichnung.antwort = Antwort(status=503, inhalt=b"Service Unavailable", typ="text/plain")
    with pytest.raises(PdfError, match="503"):
        Gotenberg(basis).docx_zu_pdf(b"x")


def test_antwort_ist_kein_pdf(server: tuple[str, Aufzeichnung]) -> None:
    basis, aufzeichnung = server
    aufzeichnung.antwort = Antwort(inhalt=b"<html></html>", typ="text/html")
    with pytest.raises(PdfError, match="kein PDF"):
        Gotenberg(basis).docx_zu_pdf(b"x")


def test_nicht_erreichbar() -> None:
    with pytest.raises(PdfError, match="nicht erreichbar"):
        Gotenberg("http://127.0.0.1:9", zeitlimit=2).docx_zu_pdf(b"x")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://gotenberg", "gotenberg:3000", ""])
def test_nur_http_adressen(url: str) -> None:
    with pytest.raises(ValueError, match="http"):
        Gotenberg(url)


def test_adresse_aus_der_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(GOTENBERG_URL_VARIABLE, "http://gotenberg:3000")
    assert gotenberg_aus_umgebung() == Gotenberg("http://gotenberg:3000")
    monkeypatch.delenv(GOTENBERG_URL_VARIABLE)
    with pytest.raises(PdfError, match=GOTENBERG_URL_VARIABLE):
        gotenberg_aus_umgebung()


@pytest.fixture(scope="session")
def gotenberg() -> Gotenberg:
    url = os.environ.get(TEST_GOTENBERG_URL_VARIABLE)
    if not url:
        pytest.fail(
            f"{TEST_GOTENBERG_URL_VARIABLE} fehlt. Gotenberg starten und die Variable setzen "
            "(CONTRIBUTING.md, Abschnitt „Gotenberg für Tests“). Tests werden nicht "
            "übersprungen (CLAUDE.md).",
            pytrace=False,
        )
    return Gotenberg(url)


def test_echte_umwandlung(gotenberg: Gotenberg, tmp_path: Path) -> None:
    dokument = Document()
    dokument.add_paragraph("Schreiben an {{ glaeubiger }}")
    dokument.add_paragraph("Vor Versand prüfen")
    datei = tmp_path / "vorlage.docx"
    dokument.save(str(datei))
    pdf = gotenberg.docx_zu_pdf(fuelle_vorlage(datei, {"glaeubiger": "Muster Inkasso GmbH"}))
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf[-1024:]
    assert len(pdf) > 1000
