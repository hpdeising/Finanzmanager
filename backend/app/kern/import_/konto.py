# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zu welchem Konto ein Umsatz einer Datei gehört (Fachkonzept Kap. 8, E-78).

Jeder Leser nennt, was die Datei hergibt. Eine neue Bank liefert nur diese Angaben; zugeordnet
wird im Modul Konten.
"""

import json
from dataclasses import dataclass, field, replace


@dataclass(frozen=True, slots=True)
class Kontokennung:
    """Angaben einer Datei zu einem Konto. ``nummer`` ist eine Kontonummer, die keine IBAN ist.
    Einen Topf zählt die Bank im Stand des Kontos ohne ``topf`` mit."""

    waehrung: str | None = None
    iban: str | None = field(default=None, repr=False)
    nummer: str | None = field(default=None, repr=False)
    vorlage: str | None = None
    produkt: str | None = None
    topf: str | None = field(default=None, repr=False)
    bank: str | None = field(default=None, repr=False, compare=False)
    """Name der Bank laut Datei; er gehört nicht zu dem, woran ein Konto wiedererkannt wird."""

    @property
    def ohne_topf(self) -> "Kontokennung":
        return self if self.topf is None else replace(self, topf=None)

    @property
    def nennt_konto(self) -> bool:
        """Sonst ist nur die Währung bekannt, und das Konto wählt die Person."""
        return any((self.iban, self.nummer, self.produkt))

    @classmethod
    def aus_text(cls, text: str) -> "Kontokennung":
        """Umkehrung von ``als_text``."""
        vorlage, iban, nummer, produkt, waehrung, topf = json.loads(text)
        return cls(waehrung, iban, nummer, vorlage, produkt, topf)

    def als_text(self) -> str:
        """Woran das Programm das Konto beim nächsten Auszug wiedererkennt."""
        return json.dumps(
            [self.vorlage, self.iban, self.nummer, self.produkt, self.waehrung, self.topf],
            ensure_ascii=False,
            separators=(",", ":"),
        )
