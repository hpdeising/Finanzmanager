# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnungsvorschlag für eine importierte Zahlung (Fachkonzept Kap. 8, Schritt 4; Kap. 5.3).

Zuordnungsregeln nach Kap. 8: Gegen-IBAN des Gläubigers, Aktenzeichen im Verwendungszweck und
Betrag der vereinbarten Rate. Die Rate steht als optionaler Betrag im Ereignis
``ratenplan_vereinbart`` (Entscheidung vom 29.11.2026). Ebenso zählt die Rate eines am
Buchungstag vereinbarten Vergleichs aus ``vergleich_vereinbart`` (Entscheidung vom 17.12.2026).

Ein Vorschlag bucht nichts; erst die Bestätigung des Nutzers (Schritt 5) führt zur Buchung.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.kern.import_ import iban_normiert
from app.module.verbindlichkeiten.domain import Ereignis, Ereignistyp
from app.module.verbindlichkeiten.status import vereinbarung_am


class Grund(StrEnum):
    """Warum eine Akte zur Zeile passt (Kap. 8, Zuordnungsregeln)."""

    GEGEN_IBAN = "gegen_iban"
    AKTENZEICHEN = "aktenzeichen"
    RATE = "rate"


@dataclass(frozen=True, slots=True)
class AktenMerkmal:
    """Was von einer Akte für die Zuordnung zählt.

    ``aktenzeichen`` sind alle Aktenzeichen der Akte, gleich welcher Stelle (E-59).
    ``ratenplan`` sind die Ereignisse ``ratenplan_vereinbart`` und ``ratenplan_beendet`` der Akte
    in der Reihenfolge, in der die Akte sie führt. ``vergleich`` sind ebenso die Ereignisse
    ``vergleich_vereinbart``, ``vergleich_gescheitert`` und ``erlass``; ``tilgende_erlasse`` die
    Tage der Erlasse, mit denen die Restschuld 0,00 € erreicht (Kap. 6, E-58).
    """

    akte_id: uuid.UUID
    glaeubiger_iban: str | None
    aktenzeichen: tuple[str, ...]
    ratenplan: tuple[Ereignis, ...] = ()
    vergleich: tuple[Ereignis, ...] = ()
    tilgende_erlasse: frozenset[date] = frozenset()


@dataclass(frozen=True, slots=True)
class Treffer:
    akte_id: uuid.UUID
    gruende: tuple[Grund, ...]


@dataclass(frozen=True, slots=True)
class Vorschlag:
    """Vorgeschlagene Akte oder ``None`` (manuelle Zuordnung) und alle passenden Akten."""

    akte_id: uuid.UUID | None
    treffer: tuple[Treffer, ...]


def kompakt(text: str) -> str:
    """Text ohne Leerraum und ohne Unterschied von Groß- und Kleinschreibung.

    Banken teilen den Verwendungszweck auf mehrere Felder auf; beim Zusammensetzen entstehen
    Leerzeichen mitten im Aktenzeichen (Hinweis vom 26.11.2026).
    """
    return "".join(text.split()).casefold()


def laufende_rate(ratenplan: Sequence[Ereignis], tag: date) -> Decimal | None:
    """Rate des Ratenplans, der am ``tag`` läuft (Entscheidung vom 29.11.2026).

    Ist das maßgebliche Ereignis eine Vereinbarung, gilt ihre Rate; sonst läuft kein Plan.
    """
    vereinbart = laufender_ratenplan(ratenplan, tag)
    return None if vereinbart is None else vereinbart.rate


def laufender_ratenplan(ereignisse: Sequence[Ereignis], tag: date) -> Ereignis | None:
    """Das ``ratenplan_vereinbart``, das am ``tag`` gilt; sonst ``None``.

    Maßgeblich ist das letzte Ereignis ``ratenplan_vereinbart`` oder ``ratenplan_beendet`` bis
    einschließlich ``tag``. Ereignisse anderer Typen und ohne Datum zählen nicht.
    """
    letztes = None
    for ereignis in ereignisse:
        if (
            ereignis.typ in (Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.RATENPLAN_BEENDET)
            and ereignis.datum is not None
            and ereignis.datum <= tag
        ):
            letztes = ereignis
    if letztes is None or letztes.typ is not Ereignistyp.RATENPLAN_VEREINBART:
        return None
    return letztes


def vergleichsrate(
    vergleich: Sequence[Ereignis], tilgende_erlasse: frozenset[date], tag: date
) -> Decimal | None:
    """Rate des Vergleichs, der am ``tag`` vereinbart ist (Entscheidung vom 17.12.2026).

    Maßgeblich ist das Merkmal ``vergleich_vereinbart`` nach Kap. 6 (E-58): Die Vereinbarung
    endet mit ``vergleich_gescheitert`` oder einem Erlass, mit dem die Restschuld 0,00 €
    erreicht. Ohne Rate in der Vereinbarung gibt es keine.
    """
    vereinbart = vereinbarung_am(vergleich, tag, tilgende_erlasse)
    return None if vereinbart is None else vereinbart.rate


def _rate_passt(akte: AktenMerkmal, betrag: Decimal, tag: date) -> bool:
    if laufende_rate(akte.ratenplan, tag) == betrag:
        return True
    return vergleichsrate(akte.vergleich, akte.tilgende_erlasse, tag) == betrag


def schlage_vor(
    gegen_iban: str | None,
    verwendungszweck: str,
    akten: Sequence[AktenMerkmal],
    *,
    betrag: Decimal,
    datum: date,
) -> Vorschlag:
    """Akte für eine Zahlung vorschlagen (Kap. 8, Schritt 4; Entscheidungen vom 29.11.2026 und
    17.12.2026).

    1. § 366 Abs. 1 BGB (Kap. 5.3): Bestimmt der Schuldner die Akte, etwa mit dem Aktenzeichen
       im Verwendungszweck, gilt sie, auch wenn die Gegen-IBAN zu einer anderen Akte passt.
       Gesucht wird in allen Aktenzeichen jeder Akte (E-59). Enthält ein gefundenes
       Aktenzeichen ein anderes gefundenes („AZ-12“ enthält „AZ-1“), zählt nur das längere.
    2. Sonst die Akte, deren Gläubiger als einziger die Gegen-IBAN hat.
    3. Sonst unter mehreren Akten mit der Gegen-IBAN die einzige, deren laufende Rate dem
       Betrag der Zeile entspricht. Rate ist die des laufenden Ratenplans oder die des am
       Buchungstag vereinbarten Vergleichs. Die Rate zählt nur zusammen mit der IBAN, nie
       allein.
    4. Sonst legt Release 1 die Zahlung zur manuellen Zuordnung vor (Kap. 5.3); dann ist
       ``akte_id`` ``None``.

    Passen mehrere Aktenzeichen, wird ebenfalls manuell zugeordnet. Ein Vorschlag ist keine
    Tilgungsbestimmung; der Nutzer bestätigt ihn.
    """
    zweck = kompakt(verwendungszweck)
    iban = iban_normiert(gegen_iban)
    gefunden: dict[uuid.UUID, set[str]] = {}
    for a in akten:
        for roh in a.aktenzeichen:
            z = kompakt(roh)
            if z and z in zweck:
                gefunden.setdefault(a.akte_id, set()).add(z)
    alle = {z for zeichen in gefunden.values() for z in zeichen}
    bestimmt = {
        akte_id
        for akte_id, zeichen in gefunden.items()
        if any(not any(z != anderes and z in anderes for anderes in alle) for z in zeichen)
    }
    treffer: list[Treffer] = []
    per_iban: list[uuid.UUID] = []
    per_rate: list[uuid.UUID] = []
    for akte in akten:
        gruende: list[Grund] = []
        if iban is not None and iban_normiert(akte.glaeubiger_iban) == iban:
            gruende.append(Grund.GEGEN_IBAN)
            per_iban.append(akte.akte_id)
        if akte.akte_id in bestimmt:
            gruende.append(Grund.AKTENZEICHEN)
        if Grund.GEGEN_IBAN in gruende and _rate_passt(akte, betrag, datum):
            gruende.append(Grund.RATE)
            per_rate.append(akte.akte_id)
        if gruende:
            treffer.append(Treffer(akte.akte_id, tuple(gruende)))
    if len(bestimmt) == 1:
        vorgeschlagen = next(iter(bestimmt))
    elif not bestimmt and len(per_iban) == 1:
        vorgeschlagen = per_iban[0]
    elif not bestimmt and len(per_rate) == 1:
        vorgeschlagen = per_rate[0]
    else:
        vorgeschlagen = None
    return Vorschlag(vorgeschlagen, tuple(treffer))
