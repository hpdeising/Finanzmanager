# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine gelesene Datei mit Umsätzen, gleich aus welchem Format (Fachkonzept Kap. 8; E-68, E-78).

Jede Zeile nennt ihr Konto, soweit die Datei es nennt. Alles Weitere, auch die Zuordnung zu Konten
und Töpfen, hängt nur von diesen Angaben ab.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Protocol

from app.kern.import_ import (
    CsvProfil,
    Dateiinhalt,
    Dateisalden,
    Fehlerzeile,
    Format,
    Kontokennung,
    Richtung,
    Umsatz,
    lies_datei,
    lies_inhaber,
    lies_salden,
    oeffne,
)
from app.module.konten.auszug.fondsereignis import Fondsauszug
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.umsaetze import Umsatzangaben

HOECHSTENS_ZEILEN: Final = 25_000


class Einordnung(StrEnum):
    """Was ein Umsatz ist, wenn es schon die Vorlage weiß; sonst ist er Einnahme oder Ausgabe."""

    UMSCHICHTUNG = "umschichtung"
    ZINS = "zins"


@dataclass(frozen=True, slots=True)
class Dateizeile:
    """Ein Umsatz der Datei. Ob sein Betrag zur Währung passt, steht erst mit dem Konto fest, wenn
    die Datei keine nennt."""

    nummer: int
    """Zeile der Datei; bei CAMT.053 und CSV mit Profil die Nummer des Umsatzes."""
    position: int
    """Reihenfolge am selben Tag in der Liste; der jüngste hat die kleinste."""
    konto: Kontokennung = field(repr=False)
    angaben: Umsatzangaben = field(repr=False)
    beginn: datetime | None = None
    abschluss: datetime | None = None
    topf_offen: bool = False
    """Gehört zu einem Topf, den die Datei nicht nennt."""
    stand_vorher: Decimal | None = field(default=None, repr=False)
    einordnung: Einordnung | None = None

    @property
    def tag(self) -> date:
        return self.angaben.buchungstag


class Auslassungsgrund(StrEnum):
    """Warum die Datei Zeilen enthält, aus denen kein Umsatz wird."""

    AUSSTEHEND = "ausstehend"
    STORNIERT = "storniert"
    OHNE_BETRAG = "ohne_betrag"
    UNBEKANNTES_PRODUKT = "unbekanntes_produkt"
    UNBEKANNTER_STATUS = "unbekannter_status"
    UNBEKANNTER_TEXT = "unbekannter_text"
    WIEDERANLAGE = "wiederanlage"
    """Kauf aus einem Ertrag, der schon im Stand steckt (E-84)."""


@dataclass(frozen=True, slots=True)
class Uebergangen:
    """Zahl der Zeilen je Grund, aus denen kein Umsatz wird."""

    grund: Auslassungsgrund
    name: str | None = field(repr=False)
    """Nur bei Unbekanntem, wie es in der Datei steht."""
    zeilen: int


@dataclass(frozen=True, slots=True)
class Auszugsdatei:
    """``zeilen`` stehen je Konto in der Reihenfolge der Datei, bei einer Vorlage in zeitlicher."""

    format: Auszugsformat
    zeilen: tuple[Dateizeile, ...] = field(repr=False)
    salden: Mapping[Kontokennung, Dateisalden] = field(repr=False)
    uebergangen: tuple[Uebergangen, ...] = ()
    fehler: tuple[Fehlerzeile, ...] = ()
    luecken: tuple[int, ...] = ()
    """Je Konto höchstens eine Zeile, vor der die Kette der Kontostände reißt."""
    inhaber: tuple[str, ...] = field(default=(), repr=False)
    """Kontoinhaber, wie die Datei sie nennt (E-80)."""
    fonds: Fondsauszug | None = field(default=None, repr=False)
    """Nur beim Auszug eines Geldmarktfonds (E-84)."""
    fonds_kennung: Kontokennung | None = field(default=None, repr=False)

    @property
    def konten(self) -> tuple[Kontokennung, ...]:
        """Die Konten der Datei, ohne Töpfe, nach ihrem ersten Auftreten. Ein Geldmarktfonds steht
        auch dabei, wenn aus keiner Zeile ein Umsatz wird."""
        fonds = () if self.fonds_kennung is None else (self.fonds_kennung,)
        return tuple(dict.fromkeys((*fonds, *(z.konto.ohne_topf for z in self.zeilen))))

    @property
    def mit_vorlage(self) -> bool:
        """Ob die Datei einer festen Vorlage folgt, ihre Zeilen also ein Merkmal haben."""
        return self.format not in (Auszugsformat.CSV, Auszugsformat.CAMT053)


@dataclass(frozen=True, slots=True)
class Gegenkonto:
    """Ein eigenes Konto, das ein fester Text der Bank als andere Seite nennt (Kap. 8, E-80)."""

    schluessel: str
    """Welcher der Texte es war, ohne Vorsilbe und Währung."""
    waehrung: str | None
    """``None``, wenn die andere Seite unbekannt ist: Der Text nennt nur das Konto des Umsatzes."""
    art: Kontotyp
    name: str
    """Vorschlag für ein neues Konto."""
    kennung: Kontokennung | None = None
    """Wie die Vorlage dieses Konto in seiner eigenen Datei nennt."""
    waehrung_vermutet: bool = False
    """Die Währung steht nicht im Text; es ist die des Kontos, auf dem der Umsatz steht."""
    frueher: tuple[str, str] | None = None
    """Schlüssel und Währung, unter denen ältere Antworten zu diesem Text stehen."""


class Kontovorlage(Protocol):
    """Beschreibt, wie der Auszug einer bestimmten Bank zu lesen ist."""

    @property
    def bank(self) -> str:
        """Name der Bank, wie er an neuen Konten steht."""
        ...

    def passt(self, daten: Dateiinhalt) -> bool:
        """Ob die Kopfzeile die dieser Vorlage ist."""
        ...

    def lies(self, daten: Dateiinhalt) -> Auszugsdatei:
        """Raises:
        ImportUngueltigError: wenn die Datei kein solcher Auszug ist.
        """
        ...

    def kontoart(self, konto: Kontokennung) -> Kontotyp:
        """Art eines neuen Kontos."""
        ...

    def topfname(self, text: str) -> str | None:
        """Name eines Topfs in Gegenüber oder Verwendungszweck eines Umsatzes."""
        ...

    def gegenkonto(self, text: str, waehrung: str, art: Kontotyp) -> Gegenkonto | None:
        """Eigenes Konto, das der ganze Text als andere Seite nennt; ``waehrung`` und ``art`` sind
        die des Kontos, auf dem der Umsatz steht."""
        ...

    @property
    def namensvorsilben(self) -> tuple[str, ...]:
        """Was die Bank vor den Namen des Gegenübers setzt (E-80)."""
        ...

    def beginn(self, merkmal: str) -> datetime | None:
        """Zeitpunkt des Beginns aus dem Merkmal einer Zeile dieser Vorlage."""
        ...


def lies_ohne_vorlage(
    daten: Dateiinhalt, dateiformat: Format, profil: CsvProfil | None
) -> Auszugsdatei:
    """CAMT.053, CSV oder Excel mit Profil lesen, nur im Speicher.

    Raises:
        ImportUngueltigError: wenn sich die Datei nicht lesen lässt.
        EingabeUngueltigError: wenn ein Text zu lang ist.
    """
    umsaetze = lies_datei(daten, dateiformat, profil)
    return Auszugsdatei(
        format=Auszugsformat(dateiformat.value),
        zeilen=tuple(
            Dateizeile(nummer=nummer, position=nummer, konto=u.konto, angaben=_angaben(u, nummer))
            for nummer, u in enumerate(umsaetze, start=1)
        ),
        salden=lies_salden(daten, dateiformat, umsaetze),
        inhaber=lies_inhaber(oeffne(daten).daten) if dateiformat is Format.CAMT053 else (),
    )


def _angaben(umsatz: Umsatz, nummer: int) -> Umsatzangaben:
    try:
        return Umsatzangaben(
            buchungstag=umsatz.buchungstag,
            valuta=umsatz.valuta,
            betrag=-umsatz.betrag if umsatz.richtung is Richtung.BELASTUNG else umsatz.betrag,
            gegenueber=umsatz.gegen_name,
            gegen_iban=umsatz.gegen_iban,
            verwendungszweck=umsatz.verwendungszweck,
        )
    except EingabeUngueltigError as fehler:
        msg = f"Umsatz Nr. {nummer}: {fehler}"
        raise EingabeUngueltigError(msg) from fehler


@dataclass(frozen=True, slots=True)
class Neu:
    """Ein Konto, das erst mit dem Einlesen entsteht; ``nummer`` siehe ``erkennung``."""

    nummer: int


type Ort = uuid.UUID | Neu
"""Konto oder Topf, in dem ein Umsatz steht oder stehen wird."""
