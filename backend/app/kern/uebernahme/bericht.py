# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bericht und Protokoll einer Übernahme (Fachkonzept Kap. 8, E-63).

Der Bericht nennt Einheiten über ihre Stelle im Paket als JSON-Pointer und, wo es einen gibt,
über ihren Herkunftsschlüssel; nie Namen, Aktenzeichen oder Beträge mit Personenbezug. Stellen
im Archiv nennt er über die Nummer des Eintrags, nicht über den Dateinamen, weil ein
Dateiname einen Namen tragen kann. Das Protokoll enthält nur Zahlen: gelesen, übernommen,
davon mit Hinweis, übersprungen, gescheitert. Den Hinweis einer übernommenen Einheit, etwa eine
bestätigte Abweichung der Gegenprobe, nennt nur die Ausgabe des Skripts.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum


class Ausgang(StrEnum):
    """Was eine Einheit im Lauf ergeben hat."""

    UEBERNOMMEN = "uebernommen"
    UEBERSPRUNGEN = "uebersprungen"
    GESCHEITERT = "gescheitert"


@dataclass(frozen=True, slots=True)
class Befund:
    """Ein Grund, aus dem das Paket abgelehnt wird; ``stelle`` ohne personenbezogene Daten."""

    stelle: str
    grund: str

    def __str__(self) -> str:
        return f"{self.stelle}: {self.grund}"


class PaketAbgelehntError(ValueError):
    """Archiv oder ``paket.json`` verletzen den Rahmen; übernommen wird dann nichts."""

    def __init__(self, befunde: Iterable[Befund]) -> None:
        self.befunde = tuple(befunde)
        super().__init__("; ".join(str(befund) for befund in self.befunde))


@dataclass(slots=True)
class Zaehler:
    """Zahlen eines Abschnitts; nur sie stehen im Protokoll."""

    gelesen: int = 0
    uebernommen: int = 0
    uebersprungen: int = 0
    gescheitert: int = 0
    mit_hinweis: int = 0
    """Übernommene Einheiten mit Hinweis; zählen auch unter ``uebernommen``."""

    def zaehle(self, ausgang: Ausgang, *, hinweis: bool = False) -> None:
        self.gelesen += 1
        match ausgang:
            case Ausgang.UEBERNOMMEN:
                self.uebernommen += 1
                self.mit_hinweis += hinweis
            case Ausgang.UEBERSPRUNGEN:
                self.uebersprungen += 1
            case Ausgang.GESCHEITERT:
                self.gescheitert += 1

    def __str__(self) -> str:
        davon = f", davon {self.mit_hinweis} mit Hinweis" if self.mit_hinweis else ""
        return (
            f"{self.gelesen} gelesen, {self.uebernommen} übernommen{davon},"
            f" {self.uebersprungen} übersprungen, {self.gescheitert} gescheitert"
        )


@dataclass(frozen=True, slots=True)
class Meldung:
    """Eine Einheit mit Stelle, Herkunftsschlüssel und Grund.

    Gemeldet werden Einheiten, die nicht übernommen wurden, und übernommene mit Hinweis.
    """

    zeiger: str
    schluessel: str | None
    ausgang: Ausgang
    grund: str | None = None

    def __str__(self) -> str:
        einheit = self.zeiger if self.schluessel is None else f"{self.zeiger} ({self.schluessel})"
        text = {
            Ausgang.UEBERNOMMEN: "übernommen",
            Ausgang.UEBERSPRUNGEN: "übersprungen",
            Ausgang.GESCHEITERT: "gescheitert",
        }[self.ausgang]
        return f"{text}: {einheit}" + ("" if self.grund is None else f": {self.grund}")


@dataclass(slots=True)
class Bericht:
    """Ergebnis eines Laufs: abgelehnt (mit Befunden) oder Zahlen und Meldungen je Abschnitt."""

    echt: bool
    abgelehnt: tuple[Befund, ...] = ()
    abschnitte: dict[str, Zaehler] = field(default_factory=dict[str, Zaehler])
    meldungen: list[Meldung] = field(default_factory=list[Meldung])

    @property
    def gescheitert(self) -> bool:
        """Ist etwas gescheitert? Dann endet das Skript mit einem Fehlercode."""
        return bool(self.abgelehnt) or any(z.gescheitert for z in self.abschnitte.values())

    def zeilen(self) -> Sequence[str]:
        """Ausgabe für das Terminal."""
        art = "Übernahme" if self.echt else "Probelauf"
        if self.abgelehnt:
            return [
                f"{art}: Das Paket wurde abgelehnt; es wurde nichts übernommen.",
                *(f"  {befund}" for befund in self.abgelehnt),
            ]
        zeilen = [f"{art}:"]
        zeilen.extend(f"  {feld}: {zaehler}" for feld, zaehler in self.abschnitte.items())
        zeilen.extend(f"  {meldung}" for meldung in self.meldungen)
        if not self.echt:
            zeilen.append(
                "Probelauf: Es wurde nichts geschrieben. "
                "Übernehmen mit --echt (unter Windows -Echt)."
            )
        return zeilen

    def protokoll(self) -> str:
        """Eine Zeile für das Protokoll; nur Zahlen und Namen der Abschnitte."""
        art = "echt" if self.echt else "probelauf"
        if self.abgelehnt:
            return f"Übernahme ({art}) abgelehnt: {len(self.abgelehnt)} Befunde"
        teile = "; ".join(f"{feld}: {zaehler}" for feld, zaehler in self.abschnitte.items())
        return f"Übernahme ({art}): {teile or 'keine Abschnitte'}"
