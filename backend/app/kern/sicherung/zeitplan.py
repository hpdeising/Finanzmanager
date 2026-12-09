# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zeitplan der täglichen Sicherung (Fachkonzept 11.1, E-44).

Die tägliche Sicherung hat einen Termin, eine Uhrzeit in der Zeitzone der Installation
(``FINANZMANAGER_SICHERUNG_UHRZEIT``, Vorgabe 3:30 Uhr). Fällig ist sie, solange das Ziel seit
dem letzten Termin keine Sicherung enthält, gleich aus welchem Anlass sie entstand. War der
Rechner zum Termin aus, holt der Dienst sie also beim nächsten Start nach; gibt es noch gar
keine Sicherung, sofort.

Fällt der Termin in die Stunde, die bei der Umstellung auf Sommerzeit ausfällt, gilt er eine
Stunde später; fällt er in die doppelte Stunde im Herbst, gilt er beim ersten Mal.
"""

import re
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Final

from app.kern.sicherung.format import zeitpunkt_aus_name
from app.kern.zeit import ZEITZONE

UHRZEIT_VARIABLE: Final = "FINANZMANAGER_SICHERUNG_UHRZEIT"
STANDARD_UHRZEIT: Final = time(3, 30)
"""Die Uhren springen zwischen 2 und 3 Uhr; 3:30 Uhr gibt es an jedem Tag genau einmal."""

_UHRZEIT: Final = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def lies_uhrzeit(wert: str) -> time:
    """Uhrzeit im Format ``HH:MM``, etwa ``03:30``.

    Raises:
        ValueError: bei jedem anderen Wert.
    """
    treffer = _UHRZEIT.fullmatch(wert)
    if treffer is None:
        msg = f"Uhrzeit im Format HH:MM erwartet, etwa {STANDARD_UHRZEIT:%H:%M}."
        raise ValueError(msg)
    return time(int(treffer.group(1)), int(treffer.group(2)))


def letzter_termin(jetzt: datetime, uhrzeit: time) -> datetime:
    """Der jüngste Termin der täglichen Sicherung, der nicht nach ``jetzt`` liegt, in UTC.

    Raises:
        ValueError: bei einem Zeitpunkt ohne Zeitzone.
    """
    if jetzt.tzinfo is None:
        msg = "Zeitpunkt ohne Zeitzone."
        raise ValueError(msg)
    tag = jetzt.astimezone(ZEITZONE).date()
    termin = datetime.combine(tag, uhrzeit, tzinfo=ZEITZONE).astimezone(UTC)
    if termin > jetzt:
        termin = datetime.combine(tag - timedelta(days=1), uhrzeit, tzinfo=ZEITZONE).astimezone(UTC)
    return termin


def ist_faellig(*, juengste: datetime | None, jetzt: datetime, uhrzeit: time) -> bool:
    """Fehlt seit dem letzten Termin eine Sicherung?"""
    return juengste is None or juengste < letzter_termin(jetzt, uhrzeit)


def juengste_sicherung(ziel: Path) -> datetime | None:
    """Zeitpunkt der jüngsten Sicherung im Ziel, nach ihrem Namen; ``None`` ohne Sicherung."""
    zeitpunkte = [
        zeitpunkt
        for pfad in ziel.iterdir()
        if pfad.is_file() and (zeitpunkt := zeitpunkt_aus_name(pfad.name)) is not None
    ]
    return max(zeitpunkte, default=None)
