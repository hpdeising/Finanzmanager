# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zeitplan der täglichen Sicherung (Fachkonzept 11.1, E-44).

Der Termin gilt in der Zeitzone der Installation (Europe/Berlin); die Zeitpunkte unten sind
UTC. Fällig ist die tägliche Sicherung, solange es seit dem letzten Termin keine Sicherung im
Ziel gibt, gleich aus welchem Anlass.
"""

from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest

from app.kern.sicherung.format import dateiname
from app.kern.sicherung.zeitplan import (
    STANDARD_UHRZEIT,
    ist_faellig,
    juengste_sicherung,
    letzter_termin,
    lies_uhrzeit,
)

# Mittwoch, 9. Dezember 2026; in Berlin gilt Winterzeit (UTC+1).
WINTER = datetime(2026, 12, 9, tzinfo=UTC)


def test_standard_ist_nachts_ausserhalb_der_zeitumstellung() -> None:
    """Die Uhren springen zwischen 2 und 3 Uhr; 3:30 gibt es an jedem Tag genau einmal."""
    assert time(3, 30) == STANDARD_UHRZEIT


@pytest.mark.parametrize(
    ("jetzt", "erwartet"),
    [
        # 3:00 Uhr in Berlin: Der heutige Termin liegt noch vor uns, es gilt der gestrige.
        (WINTER.replace(hour=2), datetime(2026, 12, 8, 2, 30, tzinfo=UTC)),
        # Genau 3:30 Uhr in Berlin
        (WINTER.replace(hour=2, minute=30), datetime(2026, 12, 9, 2, 30, tzinfo=UTC)),
        # 4:00 Uhr in Berlin
        (WINTER.replace(hour=3), datetime(2026, 12, 9, 2, 30, tzinfo=UTC)),
        # 0:30 Uhr in Berlin, aber noch 8. Dezember in UTC
        (datetime(2026, 12, 8, 23, 30, tzinfo=UTC), datetime(2026, 12, 8, 2, 30, tzinfo=UTC)),
        # Im Sommer gilt UTC+2.
        (datetime(2026, 7, 1, 12, tzinfo=UTC), datetime(2026, 7, 1, 1, 30, tzinfo=UTC)),
    ],
)
def test_letzter_termin(jetzt: datetime, erwartet: datetime) -> None:
    assert letzter_termin(jetzt, STANDARD_UHRZEIT) == erwartet


def test_termin_in_der_uebersprungenen_stunde_kommt_eine_stunde_spaeter() -> None:
    """29. März 2026: Auf 1:59:59 folgt 3:00 Uhr; 2:30 Uhr gilt als 3:30 Uhr Sommerzeit."""
    jetzt = datetime(2026, 3, 29, 12, tzinfo=UTC)
    assert letzter_termin(jetzt, time(2, 30)) == datetime(2026, 3, 29, 1, 30, tzinfo=UTC)


def test_termin_in_der_doppelten_stunde_gilt_beim_ersten_mal() -> None:
    """25. Oktober 2026: 2:30 Uhr gibt es zweimal; der Termin ist das erste, in Sommerzeit."""
    jetzt = datetime(2026, 10, 25, 12, tzinfo=UTC)
    assert letzter_termin(jetzt, time(2, 30)) == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)


def test_letzter_termin_braucht_eine_zeitzone() -> None:
    with pytest.raises(ValueError, match="Zeitzone"):
        letzter_termin(datetime(2026, 12, 9, 12), STANDARD_UHRZEIT)  # noqa: DTZ001


TERMIN = datetime(2026, 12, 9, 2, 30, tzinfo=UTC)
NACH_DEM_TERMIN = TERMIN + timedelta(hours=10)


@pytest.mark.parametrize(
    ("juengste", "faellig"),
    [
        # Noch nie gesichert: sofort nachholen, auch vor dem ersten Termin.
        (None, True),
        # Die jüngste Sicherung ist von gestern Abend; der Rechner war um 3:30 Uhr aus.
        (TERMIN - timedelta(hours=5), True),
        (TERMIN - timedelta(seconds=1), True),
        # Um 3:30 Uhr gesichert
        (TERMIN, False),
        # Nach dem Termin gesichert, etwa nach einem neuen Passwort (Variante C)
        (TERMIN + timedelta(hours=2), False),
    ],
)
def test_ist_faellig(juengste: datetime | None, faellig: bool) -> None:
    assert (
        ist_faellig(juengste=juengste, jetzt=NACH_DEM_TERMIN, uhrzeit=STANDARD_UHRZEIT) is faellig
    )


def test_vor_dem_heutigen_termin_zaehlt_der_gestrige() -> None:
    vor_dem_termin = TERMIN - timedelta(hours=1)
    gestern_abend = TERMIN - timedelta(hours=5)
    assert not ist_faellig(juengste=gestern_abend, jetzt=vor_dem_termin, uhrzeit=STANDARD_UHRZEIT)


def test_juengste_sicherung_im_ziel(tmp_path: Path) -> None:
    assert juengste_sicherung(tmp_path) is None
    aeltere = datetime(2026, 12, 7, 18, tzinfo=UTC)
    juengere = datetime(2026, 12, 8, 18, tzinfo=UTC)
    for zeitpunkt in (aeltere, juengere):
        (tmp_path / dateiname(zeitpunkt)).write_bytes(b"")
    # Fremde Dateien und halb geschriebene Sicherungen zählen nicht.
    (tmp_path / f".{dateiname(WINTER)}.neu").write_bytes(b"")
    (tmp_path / "notizen.txt").write_bytes(b"")
    (tmp_path / "finanzmanager-kaputt.sicherung").write_bytes(b"")
    (tmp_path / dateiname(WINTER + timedelta(days=1))).mkdir()

    assert juengste_sicherung(tmp_path) == juengere


@pytest.mark.parametrize(
    ("wert", "erwartet"),
    [("03:30", time(3, 30)), ("00:00", time(0, 0)), ("23:59", time(23, 59))],
)
def test_lies_uhrzeit(wert: str, erwartet: time) -> None:
    assert lies_uhrzeit(wert) == erwartet


@pytest.mark.parametrize("wert", ["", "3:30", "24:00", "03:60", "0330", "03:30:00", " 03:30"])
def test_lies_uhrzeit_lehnt_anderes_ab(wert: str) -> None:
    with pytest.raises(ValueError, match="HH:MM"):
        lies_uhrzeit(wert)
