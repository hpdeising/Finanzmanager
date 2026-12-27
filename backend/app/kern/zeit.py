# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zeitzone der Installation für fachliche Daten (CLAUDE.md, Datum und Fristen).

Zeitstempel speichert die Datenbank in UTC. Wird daraus ein fachlicher Tag, etwa „heute“ oder
der Tag, an dem eine Akte eröffnet wurde, gilt die Zeitzone der Installation.
"""

from calendar import monthrange
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

ZEITZONE: Final = ZoneInfo("Europe/Berlin")


def heute() -> date:
    """Heutiger Tag in der Zeitzone der Installation."""
    return datetime.now(ZEITZONE).date()


def monate_spaeter(tag: date, monate: int) -> date:
    """Derselbe Kalendertag ``monate`` später, sonst der letzte Tag des Monats (Kap. 5.6).

    Gerechnet wird immer vom ersten Tag einer Reihe aus, damit sie nicht wandert:
    31.01., 28.02., 31.03.
    """
    index = tag.year * 12 + tag.month - 1 + monate
    jahr, monat = divmod(index, 12)
    letzter = monthrange(jahr, monat + 1)[1]
    return date(jahr, monat + 1, min(tag.day, letzter))


def datum_text(tag: date) -> str:
    """Datum für Texte und Hinweise im deutschen Format TT.MM.JJJJ.

    Datumsfelder der API bleiben ISO 8601; dieses Format gilt nur für Fließtext.
    """
    return tag.strftime("%d.%m.%Y")


def zukunftsmeldung(was: str) -> str:
    """Meldung zu einem Tag nach heute; ``was`` nennt die Angabe, etwa „Der Buchungstag“."""
    return f"{was} darf nicht in der Zukunft liegen. Heute ist der {datum_text(heute())}."


def tag_von(zeitpunkt: datetime) -> date:
    """Kalendertag eines Zeitstempels in der Zeitzone der Installation.

    Raises:
        ValueError: bei einem Zeitstempel ohne Zeitzone.
    """
    if zeitpunkt.tzinfo is None:
        msg = "Zeitstempel ohne Zeitzone."
        raise ValueError(msg)
    return zeitpunkt.astimezone(ZEITZONE).date()
