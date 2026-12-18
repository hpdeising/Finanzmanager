# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme aus anderen Programmen: Rahmen im Kern (Fachkonzept Kap. 8, 11.2; E-63).

Der Kern liest Archiv und ``paket.json``, prüft den Rahmen, führt Transaktionen und Bericht und
reicht jeden Abschnitt an das Modul, das ihn angemeldet hat (``register.py``). Aufgerufen wird
die Übernahme mit ``uebernehmen.sh`` oder ``uebernehmen.ps1`` im Dienst ``werkzeug``
(``__main__.py``).
"""

from app.kern.uebernahme.archiv import GRENZEN, Archiv, Grenzen
from app.kern.uebernahme.bericht import (
    Ausgang,
    Befund,
    Bericht,
    Meldung,
    PaketAbgelehntError,
    Zaehler,
)
from app.kern.uebernahme.kontext import EinheitGescheitertError, Kontext
from app.kern.uebernahme.lauf import uebernimm
from app.kern.uebernahme.modelle import (
    PAKETKONFIG,
    Archivdatei,
    Betrag,
    Herkunftsschluessel,
    Prozent,
)
from app.kern.uebernahme.paket import FASSUNG, FORMAT, paketmodell, pruefe_paket, schema
from app.kern.uebernahme.register import (
    REGISTER,
    Abschnitt,
    Abschnittsregister,
    Einheit,
    zeiger,
)

__all__ = [
    "FASSUNG",
    "FORMAT",
    "GRENZEN",
    "PAKETKONFIG",
    "REGISTER",
    "Abschnitt",
    "Abschnittsregister",
    "Archiv",
    "Archivdatei",
    "Ausgang",
    "Befund",
    "Bericht",
    "Betrag",
    "Einheit",
    "EinheitGescheitertError",
    "Grenzen",
    "Herkunftsschluessel",
    "Kontext",
    "Meldung",
    "PaketAbgelehntError",
    "Prozent",
    "Zaehler",
    "paketmodell",
    "pruefe_paket",
    "schema",
    "uebernimm",
    "zeiger",
]
