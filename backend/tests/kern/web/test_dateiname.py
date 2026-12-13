# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dateiname im Header ``X-Dateiname`` nach RFC 8187, nie in der URL (CLAUDE.md, Protokolle).

Die URL steht in den Zugriffsprotokollen von nginx, uvicorn und Caddy; ein Dateiname kann einen
Namen oder ein Aktenzeichen enthalten. Header protokolliert kein Dienst.
"""

import pytest

from app.kern.web.dateiname import DateinameKopfError, lies_dateiname


@pytest.mark.parametrize(
    ("wert", "erwartet"),
    [
        ("UTF-8''Titel.pdf", "Titel.pdf"),
        ("utf-8''Titel.pdf", "Titel.pdf"),
        ("UTF-8'de'Titel.pdf", "Titel.pdf"),
        ("UTF-8''%C3%9Cberweisung%20M%C3%A4rz.png", "Überweisung März.png"),
        ("UTF-8''C%3A%5CScans%5Ca.png", "C:\\Scans\\a.png"),
        ("UTF-8''a%27b%28c%29%2A.pdf", "a'b(c)*.pdf"),
        ("UTF-8''!#$&+-.^_`|~.pdf", "!#$&+-.^_`|~.pdf"),
        ("UTF-8''%F0%9F%93%84.pdf", "\U0001f4c4.pdf"),
    ],
)
def test_lies_dateiname(wert: str, erwartet: str) -> None:
    assert lies_dateiname(wert) == erwartet


@pytest.mark.parametrize(
    "wert",
    [
        "Titel.pdf",  # ohne Zeichensatz
        "''Titel.pdf",
        "ISO-8859-1''%DCberweisung.pdf",  # nur UTF-8
        "UTF-8''",  # leer
        "UTF-8''Über.pdf",  # nicht kodiert
        "UTF-8''Titel mit Leerzeichen.pdf",
        "UTF-8''a'b.pdf",
        "UTF-8''%C3",  # unvollständig
        "UTF-8''%G1.pdf",
        "UTF-8''%FF.pdf",  # kein UTF-8
        "UTF-8''%C3%28.pdf",
        "UTF-8'de-'x'Titel.pdf",
        "UTF-8''" + "a" * 1025,
    ],
)
def test_ungueltiger_dateiname(wert: str) -> None:
    with pytest.raises(DateinameKopfError, match="RFC 8187"):
        lies_dateiname(wert)


def test_hoechstlaenge() -> None:
    assert lies_dateiname("UTF-8''" + "%C3%A4" * 1024) == "ä" * 1024
