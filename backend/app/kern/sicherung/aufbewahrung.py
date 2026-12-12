# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufbewahrung der Sicherungen: 7 tägliche und 4 wöchentliche (Fachkonzept 11.1, E-44).

Behalten wird je Tag die jüngste Sicherung, für die jüngsten 7 Tage, an denen es eine gibt,
und je Kalenderwoche (ISO 8601) die jüngste, für die jüngsten 4 Wochen mit einer Sicherung.
Gezählt werden also Tage und Wochen mit Sicherung, nicht Kalendertage: Wer selten sichert,
verliert seine letzte ältere Sicherung nicht, nur weil sie länger zurückliegt. Tag und Woche
gelten in der Zeitzone der Installation.

Ausgenommen ist die Sicherung von vor dem Update: Vor dem Umschalten auf eine neue Fassung
schreibt das Update ihren Namen in ``VOR_UPDATE`` im Ziel der Sicherungen (Fachkonzept 11.2,
„Ablauf eines Updates“). Sie bleibt, bis ein neueres Update eine neue solche Sicherung
kennzeichnet; danach gilt für sie die Aufbewahrung wie für jede andere. Die Datei nennt nur den
Dateinamen, ohne personenbezogene Daten; zählt nur, wenn sie genau den Namen einer Sicherung
enthält.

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
VOR_UPDATE: Final = "finanzmanager-vor-update.txt"
"""Kennzeichnung der Sicherung von vor dem Update im Ziel; Inhalt: ihr Dateiname."""


def vor_update(verzeichnis: Path) -> datetime | None:
    """Zeitpunkt der gekennzeichneten Sicherung von vor dem Update; ``None`` ohne gültige."""
    pfad = verzeichnis / VOR_UPDATE
    if not pfad.is_file() or pfad.is_symlink():
        return None
    try:
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    return zeitpunkt_aus_name(zeilen[0].strip()) if zeilen else None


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
    gekennzeichnet = vor_update(verzeichnis)
    if gekennzeichnet is not None:
        behalten.add(gekennzeichnet)
    geloescht: list[Path] = []
    for zeitpunkt, pfad in sorted(sicherungen.items()):
        if zeitpunkt not in behalten:
            pfad.unlink(missing_ok=True)
            geloescht.append(pfad)
    return geloescht
