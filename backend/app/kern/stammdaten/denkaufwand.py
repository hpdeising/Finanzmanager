# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stufen des Denkaufwands je Anbieter und Modell (Fachkonzept Kap. 7, 11.1; E-66).

Gebraucht wird die Datei nur für Modelle, deren Stufen die Schnittstelle des Anbieters nicht
selbst meldet. Sie ist keine Rechen- oder Rechtsgrundlage: Anders als bei den übrigen Stammdaten
ist ein fehlender Eintrag kein Fehler. Eine kaputte Datei verhindert den Start wie dort.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

from app.kern.stammdaten.fehler import StammdatenUngueltigError
from app.kern.stammdaten.yaml_datei import (
    STAMMDATEN_VERZEICHNIS,
    datum,
    lies_yaml,
    liste,
    text,
    zuordnung,
)

DENKAUFWAND_DATEI: Final = "denkaufwand.yaml"
_KOPF: Final = {"quelle", "geprueft_von", "stand", "eintraege"}
_EINTRAG: Final = {"anbieter", "modelle", "stufen", "quelle", "geprueft_am"}


@dataclass(frozen=True, slots=True)
class Denkstufen:
    """Stufen eines Modells mit den Namen des Anbieters; ``standard`` gilt ohne Angabe."""

    stufen: tuple[str, ...]
    standard: str | None
    quelle: str
    geprueft_am: date


@dataclass(frozen=True, slots=True)
class Denkaufwand:
    stand: date
    eintraege: Mapping[tuple[str, str], Denkstufen]

    def stufen(self, anbieter: str, modell: str) -> Denkstufen | None:
        """Stufen des Modells; ``None``, wenn die Datei es nicht kennt (kein Fehler, E-66)."""
        return self.eintraege.get((anbieter, modell))

    @classmethod
    def aus_daten(cls, daten: object) -> "Denkaufwand":
        """Stufen aus dem Inhalt von ``denkaufwand.yaml``.

        Raises:
            StammdatenUngueltigError: bei fehlenden oder unbekannten Feldern, doppelten Modellen
                oder Stufen und bei einem Standard, der keine der Stufen ist.
        """
        kopf = zuordnung(daten, DENKAUFWAND_DATEI, pflicht=_KOPF, erlaubt={"hinweis"})
        text(kopf["quelle"], f"{DENKAUFWAND_DATEI}, quelle")
        text(kopf["geprueft_von"], f"{DENKAUFWAND_DATEI}, geprueft_von")
        eintraege: dict[tuple[str, str], Denkstufen] = {}
        roh_liste = liste(kopf["eintraege"], f"{DENKAUFWAND_DATEI}, eintraege")
        for nummer, roh in enumerate(roh_liste, start=1):
            ort = f"{DENKAUFWAND_DATEI}, Eintrag {nummer}"
            felder = zuordnung(roh, ort, pflicht=_EINTRAG, erlaubt={"standard"})
            anbieter = text(felder["anbieter"], f"{ort}, anbieter")
            stufen = tuple(text(s, f"{ort}, stufen") for s in liste(felder["stufen"], ort))
            standard = felder.get("standard")
            if len(set(stufen)) != len(stufen):
                msg = f"{ort}: Eine Stufe steht doppelt."
                raise StammdatenUngueltigError(msg)
            if standard is not None and standard not in stufen:
                msg = f"{ort}: Der Standard ist keine der Stufen."
                raise StammdatenUngueltigError(msg)
            denkstufen = Denkstufen(
                stufen=stufen,
                standard=None if standard is None else text(standard, f"{ort}, standard"),
                quelle=text(felder["quelle"], f"{ort}, quelle"),
                geprueft_am=datum(felder["geprueft_am"], f"{ort}, geprueft_am"),
            )
            for modell in liste(felder["modelle"], f"{ort}, modelle"):
                schluessel = (anbieter, text(modell, f"{ort}, modelle"))
                if schluessel in eintraege:
                    msg = f"{ort}: Das Modell {schluessel[1]} steht doppelt."
                    raise StammdatenUngueltigError(msg)
                eintraege[schluessel] = denkstufen
        return cls(stand=datum(kopf["stand"], f"{DENKAUFWAND_DATEI}, stand"), eintraege=eintraege)


def lade_denkaufwand(pfad: Path | None = None) -> Denkaufwand:
    """Stufen aus ``stammdaten/denkaufwand.yaml`` oder ``pfad`` laden."""
    return Denkaufwand.aus_daten(lies_yaml(pfad or STAMMDATEN_VERZEICHNIS / DENKAUFWAND_DATEI))
