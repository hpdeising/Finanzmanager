# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dateiname beim Hochladen im Header ``X-Dateiname``, kodiert nach RFC 8187.

Die URL steht in den Zugriffsprotokollen von nginx und uvicorn und im Fehlerprotokoll von
Caddy; ein Dateiname wie „Mahnung_Mustermann_Az_123.pdf“ nennt Namen und Aktenzeichen.
Protokolle enthalten keine personenbezogenen Daten (CLAUDE.md), und Header protokolliert kein
Dienst. Ein Formular (multipart) bräuchte eine weitere Abhängigkeit und änderte den Körper,
der heute die Datei selbst ist.

Kodierung wie der Parameter ``filename*`` in Content-Disposition (RFC 8187, ``ext-value``):
``UTF-8''`` und der Name in Prozentkodierung, etwa ``UTF-8''%C3%9Cberweisung.pdf``. Nur UTF-8;
andere Zeichensätze lehnt die Schnittstelle ab.
"""

import re
from typing import Annotated, Final
from urllib.parse import unquote_to_bytes

from fastapi import Depends, Header, HTTPException, status

KOPF: Final = "X-Dateiname"
HOECHSTLAENGE: Final = 1024
"""Zeichen des entschlüsselten Namens; die Ablage kürzt nicht, sie lehnt über 255 ab."""

# ext-value = charset "'" [ language ] "'" value-chars (RFC 8187, Abschnitt 3.2.1)
_EXT_VALUE: Final = re.compile(
    r"(?i:utf-8)'[A-Za-z0-9-]*'((?:%[0-9A-Fa-f]{2}|[A-Za-z0-9!#$&+\-.^_`|~])+)"
)
_MELDUNG: Final = "Der Dateiname ist nicht nach RFC 8187 kodiert."


class DateinameKopfError(ValueError):
    """Der Header ist nicht nach RFC 8187 in UTF-8 kodiert oder zu lang."""


def lies_dateiname(wert: str) -> str:
    """Dateiname aus dem Wert des Headers ``X-Dateiname``.

    Raises:
        DateinameKopfError: wenn der Wert kein ``ext-value`` in UTF-8 ist oder der Name länger
            als ``HOECHSTLAENGE`` Zeichen.
    """
    treffer = _EXT_VALUE.fullmatch(wert)
    if treffer is None:
        raise DateinameKopfError(_MELDUNG)
    try:
        name = unquote_to_bytes(treffer.group(1)).decode("utf-8")
    except UnicodeDecodeError as fehler:
        raise DateinameKopfError(_MELDUNG) from fehler
    if len(name) > HOECHSTLAENGE:
        raise DateinameKopfError(_MELDUNG)
    return name


def _dateiname(
    wert: Annotated[
        str,
        Header(
            alias=KOPF,
            description="Dateiname nach RFC 8187, etwa UTF-8''%C3%9Cberweisung.pdf",
        ),
    ],
) -> str:
    try:
        return lies_dateiname(wert)
    except DateinameKopfError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler


DateinameAbh = Annotated[str, Depends(_dateiname)]
"""Der Dateiname aus ``X-Dateiname``; fehlt der Header oder ist er falsch kodiert: 422."""
