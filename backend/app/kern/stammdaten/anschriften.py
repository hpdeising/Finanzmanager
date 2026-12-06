# SPDX-License-Identifier: AGPL-3.0-or-later
"""Empfänger aus den Stammdaten (Fachkonzept Kap. 7, 9).

- ``vollstreckungsgerichte.yaml``: das zentrale Vollstreckungsgericht jedes der 16 Länder mit
  Anschrift und Quelle; Empfänger des Antrags auf vorzeitige Löschung aus dem
  Schuldnerverzeichnis (V-04). Jedes Land genau einmal.
- ``auskunfteien.yaml``: Auskunfteien mit Anschrift für die Datenkopie (V-05) und Quelle. Die
  Löschfristen der Auskunfteien bleiben zurückgestellt (Kap. 5.4); die Datei nennt nur
  Empfänger.

Jede Datei nennt Quelle, Prüfer und Stand. Fehlt ein Eintrag, wird ein Fehler geworfen, nicht
geschätzt (CLAUDE.md, Stammdaten).
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

from app.kern.stammdaten.fehler import StammdatenFehlenError, StammdatenUngueltigError
from app.kern.stammdaten.feiertage import LAENDER
from app.kern.stammdaten.yaml_datei import (
    STAMMDATEN_VERZEICHNIS,
    datum,
    lies_yaml,
    liste,
    text,
    zuordnung,
)

GERICHTE_DATEI: Final = "vollstreckungsgerichte.yaml"
AUSKUNFTEIEN_DATEI: Final = "auskunfteien.yaml"
_PLZ: Final = re.compile(r"\d{5}")
_KENNUNG: Final = re.compile(r"[a-z][a-z0-9_]*")
_KOPF: Final = {"quelle", "geprueft_von", "stand"}
_EMPFAENGER: Final = {"name", "anschrift", "plz", "ort", "quelle"}


@dataclass(frozen=True, slots=True)
class Anschrift:
    """Postanschrift: Name, Zeilen (Straße oder Postfach, ggf. Abteilung), Postleitzahl, Ort."""

    name: str
    zeilen: tuple[str, ...]
    plz: str
    ort: str


@dataclass(frozen=True, slots=True)
class Vollstreckungsgericht:
    land: str
    anschrift: Anschrift
    quelle: str


@dataclass(frozen=True, slots=True)
class Auskunftei:
    kennung: str
    anschrift: Anschrift
    quelle: str


def _anschrift(f: dict[str, object], ort: str) -> Anschrift:
    zeilen = tuple(text(z, f"{ort}, anschrift") for z in liste(f["anschrift"], f"{ort}, anschrift"))
    plz = text(f["plz"], f"{ort}, plz")
    if not _PLZ.fullmatch(plz):
        msg = f"{ort}, plz: fünfstellige Postleitzahl erwartet."
        raise StammdatenUngueltigError(msg)
    return Anschrift(text(f["name"], f"{ort}, name"), zeilen, plz, text(f["ort"], f"{ort}, ort"))


@dataclass(frozen=True, slots=True)
class Vollstreckungsgerichte:
    quelle: str
    geprueft_von: str
    stand: date
    gerichte: tuple[Vollstreckungsgericht, ...]

    @classmethod
    def aus_daten(cls, daten: object) -> "Vollstreckungsgerichte":
        """Liste aus dem Inhalt von ``vollstreckungsgerichte.yaml``.

        Raises:
            StammdatenUngueltigError: bei fehlenden oder unbekannten Feldern, einem unbekannten,
                fehlenden oder doppelten Land, ungültiger Postleitzahl oder leerer Quelle.
        """
        kopf = zuordnung(daten, GERICHTE_DATEI, pflicht={*_KOPF, "gerichte"}, erlaubt={"hinweis"})
        gefunden: dict[str, Vollstreckungsgericht] = {}
        for nummer, roh in enumerate(liste(kopf["gerichte"], f"{GERICHTE_DATEI}, gerichte"), 1):
            ort = f"{GERICHTE_DATEI}, gerichte {nummer}"
            f = zuordnung(roh, ort, pflicht={"land", *_EMPFAENGER}, erlaubt=set())
            land = f["land"]
            if not isinstance(land, str) or land not in LAENDER:
                msg = f"{ort}: Land als Kürzel nach ISO 3166-2:DE erwartet."
                raise StammdatenUngueltigError(msg)
            if land in gefunden:
                msg = f"{ort}: Land {land} doppelt."
                raise StammdatenUngueltigError(msg)
            gefunden[land] = Vollstreckungsgericht(
                land, _anschrift(f, ort), text(f["quelle"], f"{ort}, quelle")
            )
        fehlend = LAENDER - gefunden.keys()
        if fehlend:
            msg = f"{GERICHTE_DATEI}: Land fehlt: {', '.join(sorted(fehlend))}."
            raise StammdatenUngueltigError(msg)
        return cls(
            text(kopf["quelle"], f"{GERICHTE_DATEI}, quelle"),
            text(kopf["geprueft_von"], f"{GERICHTE_DATEI}, geprueft_von"),
            datum(kopf["stand"], f"{GERICHTE_DATEI}, stand"),
            tuple(gefunden[land] for land in sorted(gefunden)),
        )

    def fuer_land(self, land: str) -> Vollstreckungsgericht:
        """Zentrales Vollstreckungsgericht des Landes."""
        if land not in LAENDER:
            msg = "Unbekanntes Land."
            raise ValueError(msg)
        return next(g for g in self.gerichte if g.land == land)

    def alle(self) -> tuple[Vollstreckungsgericht, ...]:
        """Alle Gerichte, nach Kürzel des Landes sortiert."""
        return self.gerichte


@dataclass(frozen=True, slots=True)
class Auskunfteien:
    quelle: str
    geprueft_von: str
    stand: date
    auskunfteien: tuple[Auskunftei, ...]

    @classmethod
    def aus_daten(cls, daten: object) -> "Auskunfteien":
        """Liste aus dem Inhalt von ``auskunfteien.yaml``, in der Reihenfolge der Datei.

        Raises:
            StammdatenUngueltigError: bei fehlenden oder unbekannten Feldern, ungültiger oder
                doppelter Kennung, ungültiger Postleitzahl oder leerer Quelle.
        """
        kopf = zuordnung(
            daten, AUSKUNFTEIEN_DATEI, pflicht={*_KOPF, "auskunfteien"}, erlaubt={"hinweis"}
        )
        eintraege: list[Auskunftei] = []
        for nummer, roh in enumerate(
            liste(kopf["auskunfteien"], f"{AUSKUNFTEIEN_DATEI}, auskunfteien"), 1
        ):
            ort = f"{AUSKUNFTEIEN_DATEI}, auskunfteien {nummer}"
            f = zuordnung(roh, ort, pflicht={"kennung", *_EMPFAENGER}, erlaubt=set())
            kennung = text(f["kennung"], f"{ort}, kennung")
            if not _KENNUNG.fullmatch(kennung):
                msg = f"{ort}, kennung: Kleinbuchstaben, Ziffern und Unterstrich erwartet."
                raise StammdatenUngueltigError(msg)
            if any(a.kennung == kennung for a in eintraege):
                msg = f"{ort}: Kennung {kennung} doppelt."
                raise StammdatenUngueltigError(msg)
            eintraege.append(
                Auskunftei(kennung, _anschrift(f, ort), text(f["quelle"], f"{ort}, quelle"))
            )
        return cls(
            text(kopf["quelle"], f"{AUSKUNFTEIEN_DATEI}, quelle"),
            text(kopf["geprueft_von"], f"{AUSKUNFTEIEN_DATEI}, geprueft_von"),
            datum(kopf["stand"], f"{AUSKUNFTEIEN_DATEI}, stand"),
            tuple(eintraege),
        )

    def nach_kennung(self, kennung: str) -> Auskunftei:
        """Auskunftei mit der Kennung.

        Raises:
            StammdatenFehlenError: wenn es sie in der Datei nicht gibt.
        """
        for auskunftei in self.auskunfteien:
            if auskunftei.kennung == kennung:
                return auskunftei
        msg = f"Keine Auskunftei {kennung} in {AUSKUNFTEIEN_DATEI}."
        raise StammdatenFehlenError(msg)

    def alle(self) -> tuple[Auskunftei, ...]:
        return self.auskunfteien


def lade_vollstreckungsgerichte(pfad: Path | None = None) -> Vollstreckungsgerichte:
    """Liste aus ``stammdaten/vollstreckungsgerichte.yaml`` oder ``pfad`` laden."""
    return Vollstreckungsgerichte.aus_daten(
        lies_yaml(pfad or STAMMDATEN_VERZEICHNIS / GERICHTE_DATEI)
    )


def lade_auskunfteien(pfad: Path | None = None) -> Auskunfteien:
    """Liste aus ``stammdaten/auskunfteien.yaml`` oder ``pfad`` laden."""
    return Auskunfteien.aus_daten(lies_yaml(pfad or STAMMDATEN_VERZEICHNIS / AUSKUNFTEIEN_DATEI))
