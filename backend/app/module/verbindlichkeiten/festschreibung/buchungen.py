# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen einer Festschreibung aus der Berechnung (Fachkonzept Kap. 4.3, 5.2 Schritt 7).

Hier wird nur gerechnet, nicht gebucht: Welche Beträge eine Festschreibung zu ihrem Stichtag auf
welche Konten bucht, folgt allein aus der Berechnung zu den Stichtagen und aus dem, was frühere
Festschreibungen schon gebucht haben. Das Speichern der Festschreibung, die Buchungen im Ledger
und die Sperre der Konten kommen mit einem eigenen Schritt (M9b).

Der Grundsatz ist selbst gesetzt, in Anlehnung an die Grundsätze ordnungsmäßiger Buchführung:
Was festgeschrieben ist, bleibt stehen, Fehler werden im offenen Zeitraum berichtigt. Er ist keine
Rechtsregel (Kap. 5.2 Schritt 7, Begründung).
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.module.verbindlichkeiten.berechnung import Ergebnis, Kontoschluessel


class Buchungsart(StrEnum):
    """Buchungsarten einer Festschreibung (Kap. 4.3), in der Reihenfolge aus Kap. 12."""

    ZINSLAUF = "zinslauf"
    ANRECHNUNG = "anrechnung"
    ERLASS = "erlass"


class Gegenkonto(StrEnum):
    """Konten außerhalb der Bestandteile (Kap. 4.2), in der Reihenfolge aus Kap. 12."""

    ZAHLUNGEN = "zahlungen"
    ZINSAUFWAND = "zinsaufwand"
    ERLASS = "erlass"


@dataclass(frozen=True, slots=True)
class Bestandteilkonto:
    """Konto eines Bestandteils (``zinsregel`` ist ``None``) oder das Zinskonto seiner Zinsregel
    mit diesem Index (Kap. 4.2)."""

    kennung: str
    zinsregel: int | None


Konto = Bestandteilkonto | Gegenkonto


@dataclass(frozen=True, slots=True)
class Festschreibungsposten:
    """Betrag einer Buchung der Festschreibung auf einem Konto.

    Soll positiv, Haben negativ (Kap. 4.1); je Stichtag, Art und ``korrigiert`` ist die Summe
    null. ``korrigiert`` ist bei einer Korrekturbuchung der Stichtag des korrigierten Zeitraums,
    sonst ``None``.
    """

    stichtag: date
    art: Buchungsart
    korrigiert: date | None
    konto: Konto
    betrag: Decimal


Stand = dict[tuple[Buchungsart, Konto], Decimal]


def festschreiben(
    stichtag: date,
    vorige_stichtage: Sequence[date],
    berechne_zum: Callable[[date], Ergebnis],
    gebucht: Iterable[Festschreibungsposten],
    kennungen: Sequence[str],
) -> tuple[Festschreibungsposten, ...]:
    """Buchungen der Festschreibung zum ``stichtag`` (Kap. 5.2 Schritt 7, Kap. 4.3).

    - Zinsen, Anrechnung und Erlass eines Zeitraums sind die Berechnung zu seinem Stichtag
      abzüglich der Berechnung zum vorigen Stichtag. Für einen angebrochenen Abschnitt zählt der
      bis zum Stichtag gerundete Betrag; die Differenz zum ganzen Abschnitt fällt in den nächsten
      Zeitraum und ist keine Korrektur.
    - ``zinslauf``: Soll Zinsaufwand, Haben Zinskonto. ``anrechnung``: Soll Bestandteile laut
      Anrechnung, bei Zinsen das Zinskonto, Haben Zahlungen. ``erlass``: Soll Bestandteile laut
      Erlass, Haben Erlass (Kap. 4.3, E-58).
    - Korrekturbuchung: Für jeden früheren Zeitraum gilt die Berechnung mit den heutigen Angaben;
      gebuchte Beträge der Festschreibungen für diesen Zeitraum (Korrekturen eingeschlossen)
      werden abgezogen. Eine Differenz ergibt eine Korrekturbuchung je Zeitraum und Art.

    ``vorige_stichtage`` sind die Stichtage der früheren Festschreibungen der Akte, aufsteigend;
    ``berechne_zum`` rechnet die Akte zu einem Stichtag mit den heutigen Angaben. ``gebucht``
    sind die Posten der früheren Festschreibungen. ``kennungen`` ordnet die Konten der
    Bestandteile. Konten mit 0,00 € entfallen.

    Raises:
        ValueError: wenn der Stichtag nicht nach dem der vorigen Festschreibung liegt.
    """
    stichtage = list(vorige_stichtage)
    if stichtage and stichtag <= stichtage[-1]:
        msg = "Der Stichtag liegt nicht nach dem der vorigen Festschreibung."
        raise ValueError(msg)
    stichtage.append(stichtag)
    staende = [_stand(berechne_zum(tag)) for tag in stichtage]

    gebucht_je_zeitraum: dict[date, Stand] = {}
    for posten in gebucht:
        zeitraum = posten.korrigiert or posten.stichtag
        stand = gebucht_je_zeitraum.setdefault(zeitraum, {})
        schluessel = (posten.art, posten.konto)
        stand[schluessel] = stand.get(schluessel, Decimal(0)) + posten.betrag

    ergebnis: list[Festschreibungsposten] = []
    vorher: Stand = {}
    for zeitraum, stand in zip(stichtage, staende, strict=True):
        berechnet = _differenz(stand, vorher)
        vorher = stand
        bereits = gebucht_je_zeitraum.get(zeitraum, {})
        korrigiert = None if zeitraum == stichtag else zeitraum
        for (art, konto), betrag in _differenz(berechnet, bereits).items():
            if betrag != 0:
                ergebnis.append(Festschreibungsposten(stichtag, art, korrigiert, konto, betrag))
    return sortiere(ergebnis, kennungen)


def sortiere(
    posten: Iterable[Festschreibungsposten], kennungen: Sequence[str]
) -> tuple[Festschreibungsposten, ...]:
    """Posten einer Festschreibung in der Reihenfolge aus Kap. 12: nach Art, darin die Buchungen
    des eigenen Zeitraums vor den Korrekturen, darin die Konten der Bestandteile in der Reihenfolge
    von ``kennungen`` mit ihren Zinskonten, dann Zahlungen, Zinsaufwand, Erlass."""
    rang = {kennung: nummer for nummer, kennung in enumerate(kennungen)}
    return tuple(sorted(posten, key=lambda p: _reihenfolge(p, rang)))


def _stand(ergebnis: Ergebnis) -> Stand:
    """Zinsen, Anrechnung und Erlass bis zum Stichtag des Ergebnisses je Art und Konto."""
    stand: Stand = {}

    def buche(art: Buchungsart, konto: Konto, betrag: Decimal) -> None:
        stand[(art, konto)] = stand.get((art, konto), Decimal(0)) + betrag

    for abschnitt in ergebnis.abschnitte:
        zinskonto = Bestandteilkonto(abschnitt.bestandteil, abschnitt.zinsregel)
        buche(Buchungsart.ZINSLAUF, zinskonto, -abschnitt.zins)
        buche(Buchungsart.ZINSLAUF, Gegenkonto.ZINSAUFWAND, abschnitt.zins)
    for art, summen, gegenkonto in (
        (Buchungsart.ANRECHNUNG, ergebnis.angerechnet_je_konto, Gegenkonto.ZAHLUNGEN),
        (Buchungsart.ERLASS, ergebnis.erlassen_je_konto, Gegenkonto.ERLASS),
    ):
        for schluessel, betrag in summen.items():
            buche(art, _konto(schluessel), betrag)
            buche(art, gegenkonto, -betrag)
    return stand


def _konto(schluessel: Kontoschluessel) -> Bestandteilkonto:
    kennung, zinsregel = schluessel
    return Bestandteilkonto(kennung, zinsregel)


def _differenz(minuend: Stand, subtrahend: Stand) -> Stand:
    return {
        schluessel: minuend.get(schluessel, Decimal(0)) - subtrahend.get(schluessel, Decimal(0))
        for schluessel in minuend.keys() | subtrahend.keys()
    }


def _reihenfolge(posten: Festschreibungsposten, rang: dict[str, int]) -> tuple[object, ...]:
    """Nach Art, darin ``korrigiert`` (leer zuerst), darin Konten der Bestandteile in ihrer
    Reihenfolge mit den Zinskonten direkt danach, dann Zahlungen, Zinsaufwand, Erlass (Kap. 12)."""
    arten = list(Buchungsart)
    gegen = list(Gegenkonto)
    if isinstance(posten.konto, Bestandteilkonto):
        regel = -1 if posten.konto.zinsregel is None else posten.konto.zinsregel
        konto = (0, rang.get(posten.konto.kennung, len(rang)), posten.konto.kennung, regel)
    else:
        konto = (1, gegen.index(posten.konto), "", 0)
    korrigiert = posten.korrigiert or date.min
    return (arten.index(posten.art), posten.korrigiert is not None, korrigiert, konto)
