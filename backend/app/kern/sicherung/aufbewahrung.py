# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufbewahrung der Sicherungen: 7 tägliche und 4 wöchentliche (Fachkonzept 11.1, E-44).

Behalten wird je Tag die jüngste Sicherung, für die jüngsten 7 Tage, an denen es eine gibt,
und je Kalenderwoche (ISO 8601) die jüngste, für die jüngsten 4 Wochen mit einer Sicherung.
Gezählt werden also Tage und Wochen mit Sicherung, nicht Kalendertage: Wer selten sichert,
verliert seine letzte ältere Sicherung nicht, nur weil sie länger zurückliegt. Tag und Woche
gelten in der Zeitzone der Installation.

Gelöscht werden nur Dateien, deren Name genau dem einer Sicherung entspricht. Räumen zwei
Läufe gleichzeitig auf (Dienst ``sicherung`` und ``sichern.sh``), stört es nicht, wenn der
andere eine Datei schon gelöscht hat.
"""

from collections.abc import Collection
from datetime import date, datetime
from pathlib import Path
from typing import Final

from app.kern.sicherung.format import zeitpunkt_aus_name
from app.kern.zeit import tag_von

TAEGLICH: Final = 7
WOECHENTLICH: Final = 4


def zu_behalten(zeitpunkte: Collection[datetime]) -> set[datetime]:
    """Die Zeitpunkte der Sicherungen, die bleiben; die jüngste ist immer dabei."""
    tage: set[date] = set()
    wochen: set[tuple[int, int]] = set()
    behalten: set[datetime] = set()
    for zeitpunkt in sorted(set(zeitpunkte), reverse=True):
        tag = tag_von(zeitpunkt)
        jahr, woche, _ = tag.isocalendar()
        if tag not in tage and len(tage) < TAEGLICH:
            tage.add(tag)
            behalten.add(zeitpunkt)
        if (jahr, woche) not in wochen and len(wochen) < WOECHENTLICH:
            wochen.add((jahr, woche))
            behalten.add(zeitpunkt)
    return behalten


def raeume_auf(verzeichnis: Path) -> list[Path]:
    """Sicherungen außerhalb der Aufbewahrung löschen; gibt die gelöschten Pfade zurück."""
    sicherungen: dict[datetime, Path] = {}
    for pfad in verzeichnis.iterdir():
        zeitpunkt = zeitpunkt_aus_name(pfad.name)
        if zeitpunkt is not None and pfad.is_file() and not pfad.is_symlink():
            sicherungen[zeitpunkt] = pfad
    behalten = zu_behalten(sicherungen)
    geloescht: list[Path] = []
    for zeitpunkt, pfad in sorted(sicherungen.items()):
        if zeitpunkt not in behalten:
            pfad.unlink(missing_ok=True)
            geloescht.append(pfad)
    return geloescht
