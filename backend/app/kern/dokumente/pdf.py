# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF aus Word-Dokumenten über Gotenberg (Fachkonzept Kap. 9).

Gotenberg läuft als eigener Dienst im internen Netz (``docker-compose.yml``); seine Adresse
steht in ``FINANZMANAGER_GOTENBERG_URL``. Genutzt wird nur die Umwandlung mit LibreOffice.
Die Anfrage geht direkt an den Dienst, nie über einen Proxy aus der Umgebung: Das Dokument
enthält personenbezogene Daten und verlässt den Rechner nicht.

Meldungen nennen nie den Inhalt eines Dokuments oder einer Antwort (CLAUDE.md, Sicherheit).
"""

import os
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

GOTENBERG_URL_VARIABLE: Final = "FINANZMANAGER_GOTENBERG_URL"
_PFAD: Final = "/forms/libreoffice/convert"
_DOCX_TYP: Final = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_HOECHSTGROESSE: Final = 50 * 1024 * 1024


class PdfError(Exception):
    """Gotenberg ist nicht eingerichtet, nicht erreichbar oder liefert kein PDF."""


def _multipart(docx: bytes) -> tuple[bytes, str]:
    grenze = "finanzmanager-" + secrets.token_hex(16)
    kopf = (
        f"--{grenze}\r\n"
        'Content-Disposition: form-data; name="files"; filename="schreiben.docx"\r\n'
        f"Content-Type: {_DOCX_TYP}\r\n\r\n"
    ).encode("ascii")
    ende = f"\r\n--{grenze}--\r\n".encode("ascii")
    return kopf + docx + ende, f"multipart/form-data; boundary={grenze}"


@dataclass(frozen=True)
class Gotenberg:
    """Zugang zu einem Gotenberg-Dienst unter ``basis_url`` (``http`` oder ``https``).

    ``zeitlimit`` in ganzen Sekunden (``float`` ist in ``app/`` verboten, CLAUDE.md).
    """

    basis_url: str
    zeitlimit: int = 60

    def __post_init__(self) -> None:
        teile = urlsplit(self.basis_url)
        if teile.scheme not in {"http", "https"} or not teile.netloc:
            msg = "Adresse von Gotenberg muss mit http:// oder https:// beginnen."
            raise ValueError(msg)

    def docx_zu_pdf(self, docx: bytes) -> bytes:
        """Wandelt ein Word-Dokument in ein PDF um."""
        rumpf, typ = _multipart(docx)
        anfrage = urllib.request.Request(  # noqa: S310 – Schema in __post_init__ geprüft
            self.basis_url.rstrip("/") + _PFAD,
            data=rumpf,
            headers={"Content-Type": typ},
            method="POST",
        )
        oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with oeffner.open(anfrage, timeout=self.zeitlimit) as antwort:
                pdf: bytes = antwort.read(_HOECHSTGROESSE + 1)
        except urllib.error.HTTPError as fehler:
            msg = f"Gotenberg hat die Umwandlung abgelehnt (HTTP {fehler.code})."
            raise PdfError(msg) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            msg = "Gotenberg ist nicht erreichbar."
            raise PdfError(msg) from None
        if len(pdf) > _HOECHSTGROESSE:
            msg = "Antwort von Gotenberg ist zu groß."
            raise PdfError(msg)
        if not pdf.startswith(b"%PDF-"):
            msg = "Antwort von Gotenberg ist kein PDF."
            raise PdfError(msg)
        return pdf


def gotenberg_aus_umgebung() -> Gotenberg:
    """Gotenberg unter der Adresse aus ``FINANZMANAGER_GOTENBERG_URL``."""
    url = os.environ.get(GOTENBERG_URL_VARIABLE)
    if not url:
        msg = f"Umgebungsvariable {GOTENBERG_URL_VARIABLE} ist nicht gesetzt."
        raise PdfError(msg)
    return Gotenberg(url)
