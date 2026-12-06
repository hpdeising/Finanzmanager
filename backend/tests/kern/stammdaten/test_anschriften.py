# SPDX-License-Identifier: AGPL-3.0-or-later
"""Empfänger aus den Stammdaten: zentrale Vollstreckungsgerichte und Auskunfteien (Kap. 7, 9).

Alle Anschriften hier sind ausgedacht; sie zeigen nur das Format und die Prüfungen.
"""

from datetime import date

import pytest

from app.kern.stammdaten import (
    LAENDER,
    Anschrift,
    Auskunfteien,
    StammdatenFehlenError,
    StammdatenUngueltigError,
    Vollstreckungsgerichte,
)


def gericht(land: str, **abweichung: object) -> dict[str, object]:
    return {
        "land": land,
        "name": f"Amtsgericht Musterstadt {land} – Zentrales Vollstreckungsgericht",
        "anschrift": ["Musterweg 1"],
        "plz": "12345",
        "ort": "Musterstadt",
        "quelle": "https://example.org/gericht",
        **abweichung,
    }


def gerichte(*eintraege: dict[str, object], **kopf: object) -> dict[str, object]:
    return {
        "quelle": "Ausgedachte Liste",
        "geprueft_von": "Test",
        "stand": date(2026, 12, 6),
        "gerichte": list(eintraege) or [gericht(land) for land in sorted(LAENDER)],
        **kopf,
    }


def auskunftei(kennung: str, **abweichung: object) -> dict[str, object]:
    return {
        "kennung": kennung,
        "name": f"Muster Auskunftei {kennung}",
        "anschrift": ["Postfach 12 34"],
        "plz": "54321",
        "ort": "Beispielstadt",
        "quelle": "https://example.org/auskunftei",
        **abweichung,
    }


def auskunfteien(*eintraege: dict[str, object]) -> dict[str, object]:
    return {
        "quelle": "Ausgedachte Liste",
        "geprueft_von": "Test",
        "stand": date(2026, 12, 6),
        "auskunfteien": list(eintraege) or [auskunftei("eins"), auskunftei("zwei")],
    }


def test_gericht_je_land() -> None:
    liste = Vollstreckungsgerichte.aus_daten(gerichte())
    gefunden = liste.fuer_land("SH")
    assert gefunden.land == "SH"
    assert gefunden.anschrift == Anschrift(
        "Amtsgericht Musterstadt SH – Zentrales Vollstreckungsgericht",
        ("Musterweg 1",),
        "12345",
        "Musterstadt",
    )
    assert gefunden.quelle == "https://example.org/gericht"
    assert [g.land for g in liste.alle()] == sorted(LAENDER)
    assert (liste.quelle, liste.geprueft_von, liste.stand) == (
        "Ausgedachte Liste",
        "Test",
        date(2026, 12, 6),
    )


def test_unbekanntes_land() -> None:
    liste = Vollstreckungsgerichte.aus_daten(gerichte())
    with pytest.raises(ValueError, match="Land"):
        liste.fuer_land("XX")


@pytest.mark.parametrize(
    ("daten", "meldung"),
    [
        (gerichte(*(gericht(land) for land in sorted(LAENDER - {"SH"}))), "fehlt"),
        (gerichte(*(gericht(land) for land in sorted(LAENDER)), gericht("SH")), "doppelt"),
        (gerichte(gericht("XX")), "Land"),
        (gerichte(gericht("SH", plz="1234")), "plz"),
        (gerichte(gericht("SH", anschrift=[])), "anschrift"),
        (gerichte(gericht("SH", quelle="")), "quelle"),
        (gerichte(gericht("SH", telefon="0")), "unbekanntes Feld"),
    ],
)
def test_ungueltige_gerichte(daten: dict[str, object], meldung: str) -> None:
    """Jedes der 16 Länder genau einmal, mit Anschrift und Quelle (Kap. 7)."""
    with pytest.raises(StammdatenUngueltigError, match=meldung):
        Vollstreckungsgerichte.aus_daten(daten)


def test_auskunfteien() -> None:
    liste = Auskunfteien.aus_daten(auskunfteien())
    assert [a.kennung for a in liste.alle()] == ["eins", "zwei"]
    assert liste.nach_kennung("zwei").anschrift.ort == "Beispielstadt"
    with pytest.raises(StammdatenFehlenError):
        liste.nach_kennung("drei")


@pytest.mark.parametrize(
    ("daten", "meldung"),
    [
        (auskunfteien(auskunftei("eins"), auskunftei("eins")), "doppelt"),
        (auskunfteien(auskunftei("Eins!")), "kennung"),
        (auskunfteien(auskunftei("eins", loeschfrist="3 Jahre")), "unbekanntes Feld"),
    ],
)
def test_ungueltige_auskunfteien(daten: dict[str, object], meldung: str) -> None:
    """Löschfristen bleiben zurückgestellt (Kap. 5.4); die Datei nennt nur Empfänger."""
    with pytest.raises(StammdatenUngueltigError, match=meldung):
        Auskunfteien.aus_daten(daten)
