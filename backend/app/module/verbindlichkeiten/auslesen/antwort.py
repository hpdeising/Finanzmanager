# SPDX-License-Identifier: AGPL-3.0-or-later
"""Antwort des Modells auf ein Schreiben: Schema und Prüfung (Fachkonzept 11.1, E-67).

Angenommen wird nur JSON nach genau diesem Schema. Unbekannte Felder, falsche Typen, Beträge ohne
genau lesbare Schreibweise und Seiten außerhalb des Dokuments führen zur Ablehnung der ganzen
Antwort. Ein Codeblock um das ganze Objekt ist erlaubt, weil viele Modelle ihn setzen.

Bei einem Dokument mit Textebene prüft das Programm jede Fundstelle: ob sie auf der genannten
Seite steht und ob der Wert darin vorkommt. Texte sind Daten; angezeigt werden sie nur als Text.
"""

import json
import re
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

HOECHSTENS_WERTE: Final = 100
_BETRAG: Final = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
_SATZ: Final = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,4})?")
_TAG: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CODEBLOCK: Final = re.compile(r"```(?:json)?[ \t]*\n(.*)\n[ \t]*```", re.DOTALL)
_ZAHL: Final = re.compile(r"[0-9]{1,3}(?:[.’' ][0-9]{3})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?")
_TAUSENDER: Final = re.compile(r"[0-9]{1,3}(?:[.’' ][0-9]{3})+(?:,[0-9]+)?")
_MONATE: Final = (
    "januar",
    "februar",
    "märz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
)


class AntwortUngueltigError(ValueError):
    """Die Antwort passt nicht zum Schema; ihr Inhalt steht weder in der Meldung noch im Log."""


class Beleg(StrEnum):
    """Ergebnis der Prüfung einer Fundstelle."""

    GEFUNDEN = "gefunden"
    NICHT_GEFUNDEN = "nicht_gefunden"
    WERT_FEHLT = "wert_fehlt"
    """Die Fundstelle steht auf der Seite, der Wert aber nicht darin."""
    UNGEPRUEFT = "ungeprueft"
    """Scan oder Foto: Es gibt keinen Text zum Vergleichen."""


def _text(wert: object) -> object:
    """Leerraum zusammenfassen; nicht druckbare Zeichen werden Leerzeichen."""
    if not isinstance(wert, str):
        return wert
    return " ".join("".join(z if z.isprintable() else " " for z in wert).split())


def _nach(muster: re.Pattern[str], bau: Any) -> BeforeValidator:
    def lies(wert: object) -> object:
        if isinstance(wert, str) and muster.fullmatch(wert):
            return bau(wert)
        msg = "Schreibweise nicht erlaubt"
        raise ValueError(msg)

    return BeforeValidator(lies)


Zeile = Annotated[str, BeforeValidator(_text), Field(min_length=1, max_length=300)]
Betrag = Annotated[Decimal, _nach(_BETRAG, Decimal), Field(gt=0)]
Satz = Annotated[Decimal, _nach(_SATZ, Decimal)]
Tag = Annotated[date, _nach(_TAG, date.fromisoformat)]
Stellenart = Literal[
    "glaeubiger", "vertreter", "gericht", "gerichtsvollzieher", "behoerde", "sonstige"
]


class _Fund(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    seite: int = Field(ge=1)
    fundstelle: Zeile


class Absenderfund(_Fund):
    name: Zeile


class Zeichenfund(_Fund):
    zeichen: Annotated[str, BeforeValidator(_text), Field(min_length=1, max_length=100)]
    stelle: Stellenart


class Tagesfund(_Fund):
    tag: Tag


class Betragsfund(_Fund):
    betrag: Betrag


class Postenfund(Betragsfund):
    bezeichnung: Zeile


class Satzfund(_Fund):
    satz: Satz
    ueber_basiszins: bool
    ab: Tag | None
    bis: Tag | None


class Zahlungsfund(Betragsfund):
    tag: Tag | None


class Fristfund(Tagesfund):
    bezeichnung: Zeile


def _liste() -> Any:
    return Field(max_length=HOECHSTENS_WERTE)


class Auslesung(BaseModel):
    """Alle Werte eines Schreibens; jedes Feld muss in der Antwort stehen."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    absender: Absenderfund | None
    aktenzeichen: list[Zeichenfund] = _liste()
    datum: Tagesfund | None
    hauptforderungen: list[Postenfund] = _liste()
    kosten: list[Postenfund] = _liste()
    zinsbetraege: list[Postenfund] = _liste()
    zinssaetze: list[Satzfund] = _liste()
    zahlungen: list[Zahlungsfund] = _liste()
    fristen: list[Fristfund] = _liste()
    gesamtsumme: Betragsfund | None

    def funde(self) -> Iterator[_Fund]:
        """Alle Werte in fester Reihenfolge; darauf beziehen sich die Belege."""
        if self.absender is not None:
            yield self.absender
        yield from self.aktenzeichen
        if self.datum is not None:
            yield self.datum
        yield from self.hauptforderungen
        yield from self.kosten
        yield from self.zinsbetraege
        yield from self.zinssaetze
        yield from self.zahlungen
        yield from self.fristen
        if self.gesamtsumme is not None:
            yield self.gesamtsumme


def _eindeutig(paare: list[tuple[str, Any]]) -> dict[str, Any]:
    objekt = dict(paare)
    if len(objekt) != len(paare):
        msg = "Feld doppelt"
        raise ValueError(msg)
    return objekt


def _keine_kommazahl(_wert: str) -> Any:
    msg = "Zahl mit Komma statt Text"
    raise ValueError(msg)


def lies_antwort(text: str, seiten: int) -> Auslesung:
    """Antwort des Modells streng prüfen.

    Raises:
        AntwortUngueltigError: wenn sie nicht genau dem Schema entspricht.
    """
    roh = text.strip()
    block = _CODEBLOCK.fullmatch(roh)
    if block is not None:
        roh = block[1]
    try:
        json.loads(
            roh,
            object_pairs_hook=_eindeutig,
            parse_float=_keine_kommazahl,
            parse_constant=_keine_kommazahl,
        )
        auslesung = Auslesung.model_validate_json(roh)
    except (ValidationError, ValueError, RecursionError):
        raise AntwortUngueltigError from None
    if any(fund.seite > seiten for fund in auslesung.funde()):
        raise AntwortUngueltigError
    return auslesung


# --- Fundstellen --------------------------------------------------------------------------------


def _kompakt(text: str) -> str:
    """Ohne Leerraum, weiche Trennzeichen und Unterschied von Groß- und Kleinschreibung."""
    return "".join(text.replace("\u00ad", "").split()).casefold()


def _zahlen(text: str) -> set[Decimal]:
    """Zahlen in deutscher Schreibweise; ``1.234`` ist eine Tausendertrennung."""
    ergebnis: set[Decimal] = set()
    for treffer in _ZAHL.findall(text.replace("\u00a0", " ").replace("\u202f", " ")):
        if _TAUSENDER.fullmatch(treffer):
            treffer = re.sub(r"[.’' ]", "", treffer)
        ergebnis.add(Decimal(treffer.replace(",", ".")))
    return ergebnis


def _tag_steht_da(tag: date, text: str) -> bool:
    kompakt = _kompakt(text)
    monat = _MONATE[tag.month - 1]
    formen = {tag.isoformat(), f"{tag.day}.{monat}{tag.year}", f"{tag.day:02d}.{monat}{tag.year}"}
    for jahr in (f"{tag.year}", f"{tag.year % 100:02d}"):
        for t in (f"{tag.day}", f"{tag.day:02d}"):
            formen |= {f"{t}.{m}.{jahr}" for m in (f"{tag.month}", f"{tag.month:02d}")}
    return any(
        re.search(rf"(?<![0-9]){re.escape(form)}(?![0-9])", kompakt) is not None for form in formen
    )


def _wert_steht_da(fund: _Fund) -> bool:
    text = fund.fundstelle
    match fund:
        case Absenderfund(name=name):
            return _kompakt(name) in _kompakt(text)
        case Zeichenfund(zeichen=zeichen):
            return _kompakt(zeichen) in _kompakt(text)
        case Zahlungsfund(betrag=betrag, tag=tag):
            return betrag in _zahlen(text) and (tag is None or _tag_steht_da(tag, text))
        case Betragsfund(betrag=betrag):
            return betrag in _zahlen(text)
        case Satzfund(satz=satz, ab=ab, bis=bis):
            tage = (tag for tag in (ab, bis) if tag is not None)
            return satz in _zahlen(text) and all(_tag_steht_da(tag, text) for tag in tage)
        case Tagesfund(tag=tag):
            return _tag_steht_da(tag, text)
        case _:
            return False


def belege(auslesung: Auslesung, texte: Sequence[str]) -> list[Beleg]:
    """Prüfung je Wert, in der Reihenfolge von ``funde``. ``texte`` ist je Seite; ohne Textebene
    leer."""
    if not texte:
        return [Beleg.UNGEPRUEFT for _ in auslesung.funde()]
    seiten = [_kompakt(text) for text in texte]
    ergebnis: list[Beleg] = []
    for fund in auslesung.funde():
        if _kompakt(fund.fundstelle) not in seiten[fund.seite - 1]:
            ergebnis.append(Beleg.NICHT_GEFUNDEN)
        elif not _wert_steht_da(fund):
            ergebnis.append(Beleg.WERT_FEHLT)
        else:
            ergebnis.append(Beleg.GEFUNDEN)
    return ergebnis
