# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bausteine der Modelle, die der Kern in jedem Abschnitt erkennt (Fachkonzept Kap. 8, E-63).

Ein Dokument im Paket verweist auf eine Datei im Archiv. Die Modelle der Module erben den
Verweis von ``Archivdatei``; so findet der Kern jeden Verweis in jedem Abschnitt, ohne den
Abschnitt zu kennen, und prüft vor dem ersten Schreiben: Verweis ohne Datei, Datei ohne
Verweis und SHA-256.

Die Formate gelten für jedes Modul gleich (Kap. 8): Beträge als Text mit Punkt und höchstens
zwei Nachkommastellen, Zinssätze und Quoten als Text in Prozent, Daten als ``JJJJ-MM-TT``. Für
das Datum sorgt ``PAKETKONFIG``: Im strengen Modus nimmt Pydantic aus JSON nur diese Form an,
keine Zahl und keinen Zeitstempel. Herkunftsschlüssel haben die Form aus Kap. 4.5.
"""

import re
from decimal import Decimal
from typing import Annotated, Any, Final

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

from app.kern.geld import betrag

_ZEICHEN: Final = r"[^/\\\x00-\x1f\x7f-\x9f]"
_SICHTBAR: Final = r"[^/\\\x00-\x1f\x7f-\x9f\s]"
_KEIN_PUNKT: Final = r"[^/\\\x00-\x1f\x7f-\x9f\s.]"
_RAND: Final = r"[^\S\x00-\x1f\x7f-\x9f]"
DATEI_MUSTER: Final = (
    rf"^dokumente/{_RAND}*(?:{_SICHTBAR}{_ZEICHEN}+{_SICHTBAR}|{_KEIN_PUNKT}{_SICHTBAR}"
    rf"|{_SICHTBAR}{_KEIN_PUNKT}|{_KEIN_PUNKT}){_RAND}*$"
)
"""Datei unter ``dokumente/`` nach den Regeln des Archivs (``archiv``) und der Ablage
(``normalisiere_dateiname``): ohne Schrägstrich, Backslash und Steuerzeichen; ohne Leerraum am
Rand nicht leer, nicht ``.`` und nicht ``..``. Die Länge begrenzt ``DATEI_LAENGE``. Ohne
Lookahead, weil Pydantic Muster mit der Regex-Bibliothek von Rust prüft."""
DATEI_LAENGE: Final = len("dokumente/") + 255
SHA256_MUSTER: Final = r"^[0-9a-f]{64}$"
BETRAG_MUSTER: Final = r"^[0-9]{1,15}(\.[0-9]{1,2})?$"
PROZENT_MUSTER: Final = r"^-?[0-9]{1,3}(\.[0-9]{1,4})?$"
HERKUNFT_MUSTER: Final = r"^[A-Za-z0-9_-]{1,64}$"

PAKETKONFIG: Final = ConfigDict(extra="forbid", strict=True)
"""Konfiguration der Modelle im Paket: unbekannte Felder brechen ab, Werte ohne Umdeutung."""


def _betrag(wert: Any) -> Decimal:
    if isinstance(wert, Decimal):  # aus der Anwendung selbst, nie aus JSON
        return wert
    if not isinstance(wert, str) or not re.fullmatch(BETRAG_MUSTER, wert):
        msg = (
            'Beträge stehen als Text mit Punkt und höchstens zwei Nachkommastellen, z. B. "125.30".'
        )
        raise ValueError(msg)
    return betrag(wert)


def _prozent(wert: Any) -> Decimal:
    if isinstance(wert, Decimal):
        return wert
    if not isinstance(wert, str) or not re.fullmatch(PROZENT_MUSTER, wert):
        msg = 'Prozentwerte stehen als Text mit Punkt, z. B. "5" oder "4.12".'
        raise ValueError(msg)
    return Decimal(wert)


Betrag = Annotated[
    Decimal,
    BeforeValidator(_betrag),
    PlainSerializer(lambda wert: format(wert, "f"), return_type=str),
    WithJsonSchema({"type": "string", "pattern": BETRAG_MUSTER, "examples": ["125.30"]}),
]
"""Betrag in Euro, nicht negativ, als Text mit höchstens zwei Nachkommastellen."""

Prozent = Annotated[
    Decimal,
    BeforeValidator(_prozent),
    PlainSerializer(lambda wert: format(wert, "f"), return_type=str),
    WithJsonSchema({"type": "string", "pattern": PROZENT_MUSTER, "examples": ["5", "4.12"]}),
]
"""Zinssatz, Aufschlag oder Quote in Prozent als Text, z. B. ``"5"`` für 5 %."""

Herkunftsschluessel = Annotated[str, StringConstraints(pattern=HERKUNFT_MUSTER)]
"""Schlüssel aus dem Programm, aus dem übernommen wird (Kap. 4.5); er bleibt im Haushalt."""


class Archivdatei(BaseModel):
    """Verweis auf eine Datei unter ``dokumente/`` im Archiv, mit SHA-256 ihres Inhalts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    datei: Annotated[str, StringConstraints(max_length=DATEI_LAENGE, pattern=DATEI_MUSTER)]
    sha256: Annotated[str, StringConstraints(pattern=SHA256_MUSTER)]
