# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsame Schnittstelle der Kursquellen (Fachkonzept Kap. 5.7, 11.1; E-73).

Eine weitere Quelle setzt ``Kursquelle`` um und steht danach in ``QUELLEN``. Sie liefert, was der
Anbieter nennt; welcher Kurs zählt, entscheidet ``lauf``. Zahlen entstehen aus dem Text der
Antwort, nie über ``float``.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final, NoReturn, Protocol, cast

from app.kern.sprachmodell import Leitung
from app.kern.zeit import tag_von
from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError, nur_kursabruffehler

UNIX_AB: Final = 10**8
UNIX_BIS: Final = 10**10
_ZAHL: Final = re.compile(r"-?[0-9]{1,20}(\.[0-9]{1,20})?")


@dataclass(frozen=True, slots=True)
class Fundstellen:
    """Wo Tag, Kurs und Währung in der Antwort einer eigenen Adresse stehen."""

    tag: str
    kurs: str
    waehrung: str


@dataclass(frozen=True, slots=True)
class Quellenzugang:
    """Zugang einer Person zu ihrer Quelle; nur im Speicher, für die Dauer eines Abrufs."""

    quelle: Quellenart
    adresse: str = field(repr=False)
    schluessel: str | None = field(repr=False)
    fundstellen: Fundstellen | None = None
    ezb: bool = field(default=False, compare=False)
    """Ob die Person dem Laden der Wechselkurse zugestimmt hat (E-75)."""


@dataclass(frozen=True, slots=True)
class Papier:
    """Womit eine Quelle ein Wertpapier findet."""

    isin: str = field(repr=False)
    kennung: str | None = field(repr=False)


@dataclass(frozen=True, slots=True)
class Treffer:
    """Ein Wertpapier, wie es die Quelle beschreibt."""

    kennung: str = field(repr=False)
    name: str | None = field(repr=False)
    boersenplatz: str | None
    waehrung: str | None
    isin: str | None = field(default=None, repr=False)
    art: str | None = None
    kuerzel: str | None = field(default=None, repr=False)
    """Börsenkürzel ohne Börsenplatz, wie es die Quelle nennt."""


@dataclass(frozen=True, slots=True)
class Tageskurs:
    """Nicht bereinigter Schlusskurs eines Tages, wie ihn die Quelle nennt."""

    tag: date
    kurs: Decimal
    waehrung: str | None = None
    """Fehlt, wenn die Antwort keine nennt; dann gilt die der Kennung (E-75)."""


@dataclass(frozen=True, slots=True)
class Kursantwort:
    """Kurse einer Abfrage und wie viele Einträge ohne lesbares Datum oder Kurs fehlen."""

    kurse: list[Tageskurs]
    unlesbar: int = 0


class Kursquelle(Protocol):
    """Was der Kursabruf von jeder Quelle braucht. Alle Methoden werfen ``KursabrufError``."""

    @property
    def kann_suchen(self) -> bool:
        """Ob die Quelle Wertpapiere zu ISIN, Börsenkürzel oder Namen findet."""
        ...

    def braucht_kennung(self, zugang: Quellenzugang) -> bool:
        """Ob ein Abruf ohne Kennung nicht geht."""
        ...

    async def suche(self, leitung: Leitung, zugang: Quellenzugang, begriff: str) -> list[Treffer]:
        """Treffer zu ISIN, Börsenkürzel oder Namen, in der Reihenfolge der Quelle."""
        ...

    async def beschreibe(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier
    ) -> Treffer | None:
        """Name, Börsenplatz und Währung zur Kennung; ``None``, wenn die Quelle das nicht kann."""
        ...

    async def kurse(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier, von: date, bis: date
    ) -> Kursantwort:
        """Kurse von ``von`` bis ``bis``. Die Quelle darf auch andere Tage liefern."""
        ...


def _keine_zahl(_text: str) -> NoReturn:
    raise ValueError


async def hole_json(
    leitung: Leitung,
    url: str,
    kopf: dict[str, str] | None = None,
    *,
    verboten: Abrufart = Abrufart.ABGELEHNT,
) -> Any:
    """Antwort als JSON, Zahlen mit Nachkommastellen als ``Decimal``. ``verboten``: was HTTP 403 bei
    dieser Quelle heißt.

    Raises:
        KursabrufError: siehe ``Abrufart``; ohne URL, Adresse und Text des Anbieters.
    """
    with nur_kursabruffehler():
        async with leitung.sende(
            "GET", url, kopf={"Accept": "application/json", **(kopf or {})}
        ) as (status, stuecke):
            _pruefe_status(status, verboten)
            roh = b"".join([stueck async for stueck in stuecke])
    try:
        return json.loads(roh, parse_float=Decimal, parse_constant=_keine_zahl)
    except (ValueError, RecursionError, InvalidOperation):
        raise KursabrufError(Abrufart.ANTWORT) from None


def _pruefe_status(status: int, verboten: Abrufart) -> None:
    """HTTP-Status deuten; die Codes von EODHD sind in ``eodhd`` belegt."""
    if status == 200:
        return
    arten = {
        401: Abrufart.SCHLUESSEL,
        402: Abrufart.GRENZE,
        403: verboten,
        404: Abrufart.KENNUNG,
        429: Abrufart.GRENZE,
    }
    raise KursabrufError(
        arten.get(status, Abrufart.GESTOERT if status >= 500 else Abrufart.ABGELEHNT)
    )


def als_liste(wert: object) -> list[Any]:
    if not isinstance(wert, list):
        raise KursabrufError(Abrufart.ANTWORT)
    return cast("list[Any]", wert)


def als_objekt(wert: object) -> dict[str, Any]:
    if not isinstance(wert, dict):
        raise KursabrufError(Abrufart.ANTWORT)
    return cast("dict[str, Any]", wert)


def als_tag(wert: object) -> date:
    """``JJJJ-MM-TT`` oder Unix-Zeit in Sekunden.

    Eine Uhrzeit hinter dem Datum, abgetrennt mit ``T`` oder Leerzeichen, zählt nicht. Bei
    Unix-Zeit gilt der Tag in der Zeitzone der Installation. Sie hat neun oder zehn Stellen;
    kürzere Zahlen wie ``20250610`` und Millisekunden sind damit nicht zu verwechseln.
    """
    if isinstance(wert, str) and (len(wert) == 10 or wert[10:11] in {"T", " "}):
        try:
            if wert[4] == wert[7] == "-":
                return date.fromisoformat(wert[:10])
        except ValueError:
            pass
    sekunden = als_dezimalzahl(wert)
    if not UNIX_AB <= sekunden < UNIX_BIS:
        raise KursabrufError(Abrufart.ANTWORT)
    return tag_von(datetime.fromtimestamp(int(sekunden), UTC))


def als_dezimalzahl(wert: object) -> Decimal:
    """Zahl oder Text mit Dezimalpunkt; ``true`` ist keine Zahl."""
    if isinstance(wert, Decimal):
        return wert
    if isinstance(wert, int) and not isinstance(wert, bool):
        return Decimal(wert)
    if isinstance(wert, str) and _ZAHL.fullmatch(wert) is not None:
        return Decimal(wert)
    raise KursabrufError(Abrufart.ANTWORT)


def als_kurztext(wert: object, hoechstens: int = 300) -> str | None:
    """Text des Anbieters für die Anzeige: eine Zeile, gekürzt; anderes fehlt."""
    if not isinstance(wert, str):
        return None
    text = " ".join("".join(z if z.isprintable() else " " for z in wert).split())
    return text[:hoechstens] or None
