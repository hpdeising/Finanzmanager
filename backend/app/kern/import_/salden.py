# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stände des Kontos laut Auszug (Fachkonzept Kap. 8, E-76).

CAMT.053 nennt einen Schlusssaldo mit Tag. Eine CSV-Datei kann den Saldo nach jedem Umsatz nennen;
daraus ergibt sich der Stand am Ende jedes Tages. Meldungen nennen die Nummer des Umsatzes, nie
einen Wert.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from app.kern.import_.camt053 import Schlusssaldo, lies_schlusssalden
from app.kern.import_.konto import Kontokennung
from app.kern.import_.modelle import Format
from app.kern.import_.tabelle import Dateiinhalt, oeffne
from app.kern.import_.umsatz import Richtung, Umsatz


@dataclass(frozen=True, slots=True)
class Dateisalden:
    """``staende`` ist nach Tagen geordnet, je Tag höchstens einer."""

    staende: tuple[Schlusssaldo, ...] = ()
    neueste_zuerst: bool | None = None
    """Reihenfolge der Umsätze in der Datei; ``None``, wenn die Salden sie nicht zeigen."""
    hinweis: str | None = None
    """Warum Salden der Datei nicht zu gebrauchen sind."""

    @property
    def schlusssaldo(self) -> Schlusssaldo | None:
        return self.staende[-1] if self.staende else None


def lies_salden(
    daten: Dateiinhalt, dateiformat: Format, umsaetze: Sequence[Umsatz]
) -> Mapping[Kontokennung, Dateisalden]:
    """Salden einer Datei, deren Umsätze schon gelesen sind, je Konto der Datei (E-78).

    Raises:
        ImportUngueltigError: bei einem Schlusssaldo ohne Tag oder Richtung.
    """
    if dateiformat is Format.CSV:
        je_konto: dict[Kontokennung, list[Umsatz]] = {}
        for umsatz in umsaetze:
            je_konto.setdefault(umsatz.konto, []).append(umsatz)
        return {konto: salden_aus_umsaetzen(liste) for konto, liste in je_konto.items()}
    return {s.konto: Dateisalden((s,)) for s in lies_schlusssalden(oeffne(daten).daten)}


def salden_aus_umsaetzen(umsaetze: Sequence[Umsatz]) -> Dateisalden:
    """Tagesstände aus dem Saldo nach jedem Umsatz.

    Jeder Saldo ist der vorige plus Betrag. Daran zeigt sich auch, ob die Datei mit dem ältesten
    oder dem neuesten Umsatz beginnt. Geht das in keiner Richtung auf, zählt keiner der Salden.
    """
    if all(u.saldo is None for u in umsaetze):
        return Dateisalden()
    fehlt = next((i for i, u in enumerate(umsaetze, start=1) if u.saldo is None), None)
    if fehlt is not None:
        return Dateisalden(hinweis=_ungenutzt(f"Umsatz Nr. {fehlt} hat keinen Saldo."))
    vorwaerts = _erster_bruch(umsaetze)
    rueckwaerts = _erster_bruch(umsaetze[::-1])
    if vorwaerts is not None and rueckwaerts is not None:
        # In der richtigen Richtung bricht die Reihe später ab als in der falschen.
        nummer = vorwaerts if vorwaerts >= rueckwaerts else len(umsaetze) + 1 - rueckwaerts
        return Dateisalden(
            hinweis=_ungenutzt(f"Der Saldo an Umsatz Nr. {nummer} passt nicht zu den anderen.")
        )
    if vorwaerts is None and rueckwaerts is None and len(umsaetze) > 1:
        return Dateisalden(hinweis=_ungenutzt("Die Reihenfolge der Umsätze ist nicht zu erkennen."))
    geordnet = umsaetze if vorwaerts is None else umsaetze[::-1]
    je_tag = {u.buchungstag: u.saldo for u in geordnet}
    return Dateisalden(
        staende=tuple(Schlusssaldo(tag, s) for tag, s in je_tag.items() if s is not None),
        neueste_zuerst=vorwaerts is not None,
    )


def _erster_bruch(umsaetze: Sequence[Umsatz]) -> int | None:
    """Nummer des ersten Umsatzes, dessen Saldo oder Tag nicht auf den vorigen folgt."""
    for nummer, (vorher, umsatz) in enumerate(pairwise(umsaetze), start=2):
        betrag = -umsatz.betrag if umsatz.richtung is Richtung.BELASTUNG else umsatz.betrag
        if (
            vorher.saldo is None
            or umsatz.saldo != vorher.saldo + betrag
            or umsatz.buchungstag < vorher.buchungstag
        ):
            return nummer
    return None


def _ungenutzt(grund: str) -> str:
    return f"Die Salden der Datei wurden nicht verglichen: {grund}"
