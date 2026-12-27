# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehler beim Laden der Wechselkurse, mit fester Meldung (Fachkonzept Kap. 11.1; E-75)."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Final

from app.kern.sprachmodell import AnbieterError

NICHT_ABRUFBAR: Final = (
    "Die Wechselkurse der Europäischen Zentralbank (EZB) sind gerade nicht abrufbar. Versuche es"
    " später noch einmal."
)
ZUSTIMMUNG_FEHLT: Final = (
    "Bestätige zuerst, dass das Programm Wechselkurse bei der Europäischen Zentralbank laden darf."
)


class WechselkursError(Exception):
    """Die EZB ist nicht erreichbar oder ihre Antwort nicht lesbar. ``art`` steht im Protokoll."""

    def __init__(self, art: str = "wechselkurs") -> None:
        super().__init__(NICHT_ABRUFBAR)
        self.art = art


class EigenerKursError(Exception):
    """Ein eigener Kurs ist ungültig oder nicht nötig; ``str()`` ist die Meldung."""


@contextmanager
def nur_wechselkursfehler() -> Generator[None]:
    """Fehler des Netzes übersetzen, ohne Ursache und damit ohne Adresse."""
    try:
        yield
    except AnbieterError as fehler:
        art = fehler.art.value
    else:
        return
    raise WechselkursError(art) from None
