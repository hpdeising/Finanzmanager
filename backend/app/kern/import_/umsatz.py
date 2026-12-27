# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsatz aus einem Kontoauszug, Wertstellung (E-39) und Erkennung von Duplikaten (Kap. 8).

Ein Umsatz ist eine Zeile des Auszugs, noch keine Buchung. Erst wenn der Nutzer eine
Zuordnung bestätigt, entsteht im Modul je Akte eine Buchung (Kap. 8, Schritt 6). Der Kern
kennt keine Akten; die Zuordnung macht das Modul.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.geld import als_text, ohne_nullen
from app.kern.import_.konto import Kontokennung


class ImportUngueltigError(ValueError):
    """Die Datei lässt sich nicht lesen. Die Meldung nennt Zeile oder Feld, nie einen Wert."""


class Richtung(StrEnum):
    BELASTUNG = "belastung"
    GUTSCHRIFT = "gutschrift"


class WertstellungAus(StrEnum):
    """Welches Datum des Auszugs die Wertstellung wird (E-39, schließt P-16).

    Voreinstellung ist der Buchungstag (``WERTSTELLUNG_VORGABE``), umstellbar auf die Valuta.
    """

    BUCHUNGSTAG = "buchungstag"
    VALUTA = "valuta"


# E-39: Der Buchungstag ist immer vorhanden und der früheste belastbare Tag (E-36).
WERTSTELLUNG_VORGABE: Final = WertstellungAus.BUCHUNGSTAG


@dataclass(frozen=True, slots=True)
class Umsatz:
    """Eine Zeile des Auszugs. ``betrag`` ist positiv, die Richtung steht in ``richtung``.

    ``rueckbuchung`` markiert eine Rückbuchung der Bank (CAMT: ``RvslInd``); wie sie fachlich
    wirkt, klärt P-17.
    """

    buchungstag: date
    valuta: date | None
    betrag: Decimal
    richtung: Richtung
    gegen_name: str | None
    gegen_iban: str | None
    verwendungszweck: str
    rueckbuchung: bool = False
    saldo: Decimal | None = None
    """Stand des Kontos nach diesem Umsatz laut Datei; ein Soll ist negativ (E-76)."""
    waehrung: str | None = None
    """Kürzel nach ISO 4217; ``None``, wenn die Datei keine Währung nennt (E-77)."""
    konto: Kontokennung = field(default_factory=Kontokennung)
    """Konto, zu dem der Umsatz laut Datei gehört (E-78)."""

    def __post_init__(self) -> None:
        if self.betrag <= 0:
            msg = "Der Betrag eines Umsatzes ist positiv; die Richtung steht in richtung."
            raise ValueError(msg)

    @property
    def ist_kandidat(self) -> bool:
        """Zahlungskandidat: eine Belastung, die keine Rückbuchung ist (Kap. 8, Schritt 2)."""
        return self.richtung is Richtung.BELASTUNG and not self.rueckbuchung


def wertstellung(umsatz: Umsatz, aus: WertstellungAus = WERTSTELLUNG_VORGABE) -> date:
    """Wertstellung nach der Einstellung (E-39).

    Raises:
        ImportUngueltigError: wenn die Valuta gewählt ist, der Auszug aber keine nennt; es wird
            nicht geschätzt, auch nicht mit dem Buchungstag.
    """
    if aus is WertstellungAus.BUCHUNGSTAG:
        return umsatz.buchungstag
    if umsatz.valuta is None:
        msg = "Valuta fehlt, ist aber als Wertstellung eingestellt."
        raise ImportUngueltigError(msg)
    return umsatz.valuta


def iban_normiert(iban: str | None) -> str | None:
    """IBAN ohne Leerzeichen, in Großbuchstaben; leer wird ``None``."""
    if iban is None:
        return None
    ergebnis = "".join(iban.split()).upper()
    return ergebnis or None


def duplikat_schluessel(umsatz: Umsatz, datum: date) -> str:
    """SHA-256 aus Datum, Betrag, Gegen-IBAN und Verwendungszweck (Kap. 8, Schritt 3).

    ``datum`` ist die Wertstellung nach E-39. Der Betrag zählt mit Richtung und ohne
    überzählige Nullen, der Verwendungszweck mit zusammengefassten Leerzeichen; der Name des
    Gegenübers zählt nicht.
    """
    vorzeichen = "-" if umsatz.richtung is Richtung.BELASTUNG else "+"
    teile = (
        datum.isoformat(),
        vorzeichen + als_text(ohne_nullen(umsatz.betrag)),
        iban_normiert(umsatz.gegen_iban) or "",
        " ".join(umsatz.verwendungszweck.split()),
    )
    return hashlib.sha256("\x1f".join(teile).encode()).hexdigest()
