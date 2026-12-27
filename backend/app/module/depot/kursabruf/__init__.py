# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abruf von Tagesschlusskursen bei einer selbst gewählten Quelle (Fachkonzept Kap. 5.7, 11.1;
E-73).

``quelle`` beschreibt die gemeinsame Schnittstelle, ``eodhd`` und ``eigene`` setzen sie um;
``QUELLEN`` nennt alle. ``einrichtung`` speichert Zugang und Kennungen einer Person, ``lauf``
holt die Kurse, ``gemerkt`` hält die letzten Treffer kurz im Speicher. Verbindungen nach außen
gehen über den Ausgang des Kerns (E-66).
"""

from typing import Final

from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.eigene import EigeneAdresse
from app.module.depot.kursabruf.eodhd import Eodhd
from app.module.depot.kursabruf.quelle import Kursquelle

QUELLEN: Final[dict[Quellenart, Kursquelle]] = {
    Quellenart.EODHD: Eodhd(),
    Quellenart.EIGENE: EigeneAdresse(),
}

__all__ = ["QUELLEN"]
