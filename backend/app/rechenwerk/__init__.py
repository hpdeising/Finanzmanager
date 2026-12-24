# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rechenwerk: Zinsen, Anrechnung und Verjährung (Fachkonzept Kap. 5, E-70).

Reine Rechnung zwischen Kern und Modulen: ohne Datenbank, ohne API und ohne Oberfläche. Module
geben ihre Eingaben hinein und bekommen das Ergebnis zurück; das Rechenwerk kennt kein Modul.
Hier stehen die Begriffe und Eingaben, die Berechnung selbst in den Untermodulen.
"""

from app.rechenwerk.begriffe import (
    Anrechnungsregel,
    Bestandteilart,
    Bestreitensumfang,
    Ereignistyp,
    Erlassumfang,
    Grund,
    Gruppe,
    Schriftrichtung,
    Tageszaehlung,
    Teilerlass,
    Teilung,
    Vergleichspartei,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)
from app.rechenwerk.eingaben import (
    GRUPPEN_PFLICHT,
    P27,
    TEXT_LAENGE,
    TITEL_EREIGNISSE,
    UEBERNAHME_EREIGNISSE,
    VERGLEICHSEREIGNISSE,
    Aktenparameter,
    Bestandteil,
    Ereignis,
    Erlass,
    Zahlung,
    Zinsregel,
    erlasse_aus,
    pruefe_regel,
)
from app.rechenwerk.fehler import EingabeUngueltigError

__all__ = [
    "GRUPPEN_PFLICHT",
    "P27",
    "TEXT_LAENGE",
    "TITEL_EREIGNISSE",
    "UEBERNAHME_EREIGNISSE",
    "VERGLEICHSEREIGNISSE",
    "Aktenparameter",
    "Anrechnungsregel",
    "Bestandteil",
    "Bestandteilart",
    "Bestreitensumfang",
    "EingabeUngueltigError",
    "Ereignis",
    "Ereignistyp",
    "Erlass",
    "Erlassumfang",
    "Grund",
    "Gruppe",
    "Schriftrichtung",
    "Tageszaehlung",
    "Teilerlass",
    "Teilung",
    "Vergleichspartei",
    "Zahltag",
    "Zahlung",
    "Zinsbeginn",
    "Zinsregel",
    "Zinsregeltyp",
    "erlasse_aus",
    "pruefe_regel",
]
