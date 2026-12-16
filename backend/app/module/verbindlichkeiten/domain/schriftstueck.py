# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand eines Schriftstücks an seiner Zuordnung (Fachkonzept Kap. 4.5, 9; E-60, E-62).

An der Zuordnung eines Dokuments zu einer Akte oder einem Gläubiger stehen Bezeichnung, Datum
des Schreibens, versendet am und gegenstandslos. Datei und Inhalt bleiben unveränderlich
(E-43); diese Angaben lassen sich ändern. „Gegenstandslos“ ist etwas anderes als „Entwurf“
(Kap. 9): Ein Entwurf kann versendet werden, ein gegenstandsloses Schriftstück ist erledigt.

Die Bezeichnung wird mit dem DEK verschlüsselt (E-62). Meldungen nennen nie den Wert.
"""

from dataclasses import dataclass
from datetime import date
from typing import Final

from app.module.verbindlichkeiten.domain.fehler import EingabeUngueltigError

BEZEICHNUNG_LAENGE: Final = 2_000
"""Höchstlänge der Bezeichnung in Zeichen (E-60)."""


@dataclass(frozen=True, slots=True)
class Schriftstueck:
    """Was der Nutzer an einem Dokument über das Schriftstück angibt (E-60).

    Alles ist freiwillig. Eine Bezeichnung nur aus Leerraum ist keine; sonst fällt nur ihr
    Rand weg. Die Daten prüft das Programm nicht gegeneinander: Es kennt keine Regel dafür.
    """

    bezeichnung: str | None = None
    datum_schreiben: date | None = None
    versendet_am: date | None = None
    gegenstandslos: bool = False

    def __post_init__(self) -> None:
        if self.bezeichnung is None:
            return
        bezeichnung = self.bezeichnung.strip()
        if len(bezeichnung) > BEZEICHNUNG_LAENGE:
            msg = f"Die Bezeichnung hat höchstens {BEZEICHNUNG_LAENGE:_} Zeichen.".replace("_", ".")
            raise EingabeUngueltigError(msg)
        object.__setattr__(self, "bezeichnung", bezeichnung or None)
