# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufbewahrung: 7 tägliche und 4 wöchentliche Sicherungen (Fachkonzept 11.1, E-44)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from app.kern.sicherung import VOR_UPDATE, raeume_auf, vor_update, zu_behalten
from app.kern.sicherung.format import dateiname
from app.kern.zeit import tag_von

# Montag, 7. Dezember 2026, 12:00 UTC
MONTAG = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def test_taeglich_die_juengste_je_tag() -> None:
    frueh = MONTAG.replace(hour=6)
    spaet = MONTAG.replace(hour=18)
    assert zu_behalten([frueh, spaet]) == {spaet}


def test_sieben_tage_und_vier_wochen() -> None:
    # Jeden Tag eine Sicherung über 60 Tage
    zeitpunkte = [MONTAG - timedelta(days=n) for n in range(60)]
    behalten = sorted(zu_behalten(zeitpunkte), reverse=True)
    # Die jüngsten 7 Tage ...
    assert behalten[:7] == zeitpunkte[:7]
    # ... und je Kalenderwoche die jüngste: Woche 50 (Montag) und 49 (Sonntag, 6.12.) decken
    # schon die täglichen ab; dazu die Sonntage der Wochen 48 und 47.
    sonntage = [MONTAG - timedelta(days=n) for n in (8, 15)]
    assert behalten[7:] == sonntage
    assert len(behalten) == 9


def test_seltene_sicherungen_bleiben() -> None:
    """Gezählt werden Tage mit Sicherung, nicht Kalendertage."""
    zeitpunkte = [MONTAG - timedelta(days=90 * n) for n in range(3)]
    assert zu_behalten(zeitpunkte) == set(zeitpunkte)


def test_tag_gilt_in_der_zeitzone_der_installation() -> None:
    # 23:30 UTC am 6.12. ist in Berlin schon der 7.12.
    nachts = datetime(2026, 12, 6, 23, 30, tzinfo=UTC)
    mittags = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    assert zu_behalten([nachts, mittags]) == {mittags}


@given(
    st.lists(
        st.datetimes(
            min_value=datetime(2020, 1, 1),  # noqa: DTZ001 - Hypothesis setzt die Zone
            max_value=datetime(2030, 1, 1),  # noqa: DTZ001
            timezones=st.just(UTC),
        ),
        max_size=80,
    )
)
def test_eigenschaften(zeitpunkte: list[datetime]) -> None:
    behalten = zu_behalten(zeitpunkte)
    assert behalten <= set(zeitpunkte)
    if zeitpunkte:
        assert max(zeitpunkte) in behalten
    tage = {tag_von(z) for z in behalten}
    assert len(behalten) <= 7 + 4
    # Je Tag höchstens eine Sicherung, und zwar die jüngste dieses Tages.
    assert len(tage) == len(behalten)
    for zeitpunkt in behalten:
        assert zeitpunkt == max(z for z in zeitpunkte if tag_von(z) == tag_von(zeitpunkt))


def test_raeume_auf_loescht_nur_sicherungen(tmp_path: Path) -> None:
    zeitpunkte = [MONTAG - timedelta(days=n) for n in range(10)]
    for zeitpunkt in zeitpunkte:
        (tmp_path / dateiname(zeitpunkt)).write_bytes(b"x")
    fremd = tmp_path / "finanzmanager-notizen.txt"
    fremd.write_bytes(b"x")
    zwischen = tmp_path / f".{dateiname(MONTAG - timedelta(days=30))}.neu"
    zwischen.write_bytes(b"x")
    geloescht = raeume_auf(tmp_path)
    # Tage 0 bis 6 täglich, Tag 8 (Sonntag 29.11.) für Woche 48; Tag 7 (Montag 30.11.) liegt
    # in Woche 49, die Tag 1 schon abdeckt, Tag 9 in Woche 48.
    assert [p.name for p in geloescht] == [dateiname(zeitpunkte[n]) for n in (9, 7)]
    assert fremd.exists()
    assert zwischen.exists()


# Sicherung von vor dem Update (Fachkonzept 11.1, Aufbewahrung; Kap. 11.2, Ablauf eines Updates)


def test_sicherung_von_vor_dem_update_bleibt(tmp_path: Path) -> None:
    vorher = MONTAG.replace(hour=9)
    danach = MONTAG.replace(hour=10)
    for zeitpunkt in (vorher, danach):
        (tmp_path / dateiname(zeitpunkt)).write_bytes(b"x")
    (tmp_path / VOR_UPDATE).write_text(dateiname(vorher) + "\n", encoding="utf-8")
    assert raeume_auf(tmp_path) == []
    assert (tmp_path / dateiname(vorher)).exists()
    assert (tmp_path / VOR_UPDATE).exists()


def test_nur_die_juengste_gekennzeichnete_bleibt(tmp_path: Path) -> None:
    """Ein neueres Update kennzeichnet seine Sicherung; die ältere fällt in die Aufbewahrung."""
    erstes = MONTAG.replace(hour=8)
    zweites = MONTAG.replace(hour=9)
    danach = MONTAG.replace(hour=10)
    for zeitpunkt in (erstes, zweites, danach):
        (tmp_path / dateiname(zeitpunkt)).write_bytes(b"x")
    (tmp_path / VOR_UPDATE).write_text(dateiname(zweites) + "\n", encoding="utf-8")
    assert [p.name for p in raeume_auf(tmp_path)] == [dateiname(erstes)]


def test_kennzeichnung_ohne_datei_stoert_nicht(tmp_path: Path) -> None:
    jetzt = MONTAG
    (tmp_path / dateiname(jetzt)).write_bytes(b"x")
    (tmp_path / VOR_UPDATE).write_text(
        dateiname(MONTAG - timedelta(days=3)) + "\n", encoding="utf-8"
    )
    assert raeume_auf(tmp_path) == []
    assert (tmp_path / dateiname(jetzt)).exists()


def test_ungueltige_kennzeichnung_schuetzt_nichts(tmp_path: Path) -> None:
    """Nur ein genauer Name einer Sicherung zählt, kein Pfad und kein Muster."""
    frueh = MONTAG.replace(hour=6)
    spaet = MONTAG.replace(hour=18)
    for zeitpunkt in (frueh, spaet):
        (tmp_path / dateiname(zeitpunkt)).write_bytes(b"x")
    for inhalt in (f"./{dateiname(frueh)}", f"{dateiname(frueh)}x", "finanzmanager-*", ""):
        (tmp_path / VOR_UPDATE).write_text(inhalt + "\n", encoding="utf-8")
        assert vor_update(tmp_path) is None
    assert [p.name for p in raeume_auf(tmp_path)] == [dateiname(frueh)]


def test_kennzeichnung_als_verzeichnis_oder_verweis_zaehlt_nicht(tmp_path: Path) -> None:
    (tmp_path / VOR_UPDATE).mkdir()
    assert vor_update(tmp_path) is None
