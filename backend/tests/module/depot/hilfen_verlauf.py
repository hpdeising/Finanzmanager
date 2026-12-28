# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse für die Tests des Wertverlaufs, ohne Datenbank. Alles ist erfunden."""

import uuid
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal

from app.module.depot.inhalt import Kursstand, Wertpapier
from app.module.depot.verlauf import HOECHSTENS_ALT, Kurse
from tests.module.depot.hilfen_auswertung import STICHTAG

HEUTE = STICHTAG


def kurse(
    gespeichert: Mapping[Wertpapier, Mapping[date, str]], bis: date = HEUTE, tage: int = 1_200
) -> Kurse:
    """Der letzte Kurs je Tag, höchstens 31 Tage alt, so wie ihn die Datenbank liefert."""
    ergebnis: dict[tuple[uuid.UUID, date], Kursstand] = {}
    for papier, je_tag in gespeichert.items():
        for tag in (bis - timedelta(days=t) for t in range(tage)):
            letzter = max((k for k in je_tag if tag - HOECHSTENS_ALT <= k <= tag), default=None)
            if letzter is not None:
                ergebnis[papier.id, tag] = Kursstand(
                    uuid.uuid4(), letzter, Decimal(je_tag[letzter])
                )
    return ergebnis


__all__ = ["HEUTE", "Kurse", "kurse"]
