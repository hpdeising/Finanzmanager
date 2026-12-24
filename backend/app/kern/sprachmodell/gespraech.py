# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsame Schnittstelle der drei Adapter (Fachkonzept 11.1, E-66).

Ein Adapter übersetzt zwischen diesen Typen und der Schnittstelle eines Anbieters. Er kennt
weder Akte noch Werkzeuge des Programms, speichert nichts und protokolliert nichts.

Innerhalb einer Antwort ruft das Modell Werkzeuge auf; der Aufrufer führt sie aus und fragt
weiter. Dafür liefert ``Schluss`` den ``Schritt`` des Modells mit allen Teilen, die der Anbieter
unverändert zurückbekommen muss (Denkblöcke, Signaturen, verschlüsselte Begründungen). Er gilt
nur für dieselbe Antwort und denselben Anbieter; gespeichert wird er nicht.
"""

import enum
from base64 import b64encode
from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Protocol

from app.kern.sprachmodell.netz import Leitung

Anbieter = Literal["anthropic", "google", "mistral", "openai", "anderer"]
ANBIETER: Final[tuple[Anbieter, ...]] = ("anthropic", "google", "mistral", "openai", "anderer")

# Feste Adressen der vier benannten Anbieter, aus ihrer Dokumentation (abgerufen am 24.12.2026).
ADRESSEN: Final[dict[Anbieter, str]] = {
    "anthropic": "https://api.anthropic.com/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai",
    "mistral": "https://api.mistral.ai/v1",
    "openai": "https://api.openai.com/v1",
}


@dataclass(frozen=True, slots=True)
class Ziel:
    """Wohin und womit: aus der Einrichtung der Person, nur für die Dauer einer Handlung."""

    anbieter: Anbieter
    adresse: str = field(repr=False)
    schluessel: str | None = field(default=None, repr=False)
    modell: str = ""
    denkaufwand: str | None = None
    antwort_hoechstens: int | None = None


@dataclass(frozen=True, slots=True)
class Modell:
    """Ein Modell aus der Liste des Anbieters. ``stufen`` ist ``None``, wenn die Schnittstelle
    den Denkaufwand nicht meldet; eine leere Folge heißt: Es gibt keinen."""

    kennung: str
    name: str
    stufen: tuple[str, ...] | None = None
    antwort_hoechstens: int | None = None


@dataclass(frozen=True, slots=True)
class Werkzeugangabe:
    """Ein Werkzeug, wie es das Modell sieht; ``schema`` ist JSON Schema."""

    name: str
    beschreibung: str
    schema: Mapping[str, Any]


# --- Was an das Modell geht ---------------------------------------------------------------------


Medientyp = Literal["application/pdf", "image/jpeg", "image/png"]
# Anbieter, deren Dokumentation ein PDF in einer Nachricht vorsieht (E-67).
PDF_ANBIETER: Final[frozenset[Anbieter]] = frozenset({"anthropic", "mistral", "openai"})


@dataclass(frozen=True, slots=True)
class Anlage:
    """Ein Scan oder Foto, das die Person freigegeben hat (E-67). Der Dateiname geht nicht mit."""

    medientyp: Medientyp
    daten: bytes = field(repr=False)

    @property
    def base64(self) -> str:
        return b64encode(self.daten).decode("ascii")

    @property
    def data_url(self) -> str:
        return f"data:{self.medientyp};base64,{self.base64}"


@dataclass(frozen=True, slots=True)
class PersonText:
    text: str = field(repr=False)
    anlage: Anlage | None = None


@dataclass(frozen=True, slots=True)
class ModellText:
    """Text einer früheren, abgeschlossenen Antwort."""

    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Schritt:
    """Ein Schritt des Modells in der laufenden Antwort, im Format seines Anbieters."""

    teile: tuple[dict[str, Any], ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Werkzeugergebnis:
    kennung: str
    name: str
    text: str = field(repr=False)
    fehler: bool = False


@dataclass(frozen=True, slots=True)
class Ergebnisse:
    """Ergebnisse aller Werkzeugaufrufe des vorigen Schritts, in dessen Reihenfolge."""

    ergebnisse: tuple[Werkzeugergebnis, ...]


Beitrag = PersonText | ModellText | Schritt | Ergebnisse


# --- Was vom Modell kommt -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TextStueck:
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Werkzeugaufruf:
    """``argumente`` ist ``None``, wenn das Modell kein JSON-Objekt geliefert hat."""

    kennung: str
    name: str
    argumente: dict[str, Any] | None = field(repr=False)


class Grund(enum.Enum):
    FERTIG = "fertig"
    WERKZEUGE = "werkzeuge"
    LAENGE = "laenge"
    VERWEIGERT = "verweigert"


@dataclass(frozen=True, slots=True)
class Schluss:
    """Ende eines Schritts. Token zählt der Anbieter; ``None``, wenn er nichts meldet."""

    grund: Grund
    schritt: Schritt
    aufrufe: tuple[Werkzeugaufruf, ...] = ()
    eingabe_token: int | None = None
    ausgabe_token: int | None = None


Ereignis = TextStueck | Schluss


class Adapter(Protocol):
    """Schnittstelle eines Anbieters."""

    async def modelle(self, leitung: Leitung, ziel: Ziel) -> list[Modell]:
        """Liste der Modelle.

        Raises:
            AnbieterError: bei jedem Fehlschlag, mit fester Meldung.
        """
        ...

    def antworte(
        self,
        leitung: Leitung,
        ziel: Ziel,
        *,
        anweisung: str,
        beitraege: Sequence[Beitrag],
        werkzeuge: Sequence[Werkzeugangabe] = (),
    ) -> AsyncGenerator[Ereignis]:
        """Ein Schritt des Modells: Text in Stücken, zuletzt genau ein ``Schluss``.

        Raises:
            AnbieterError: bei jedem Fehlschlag, mit fester Meldung.
        """
        ...
