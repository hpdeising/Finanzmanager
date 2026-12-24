# SPDX-License-Identifier: AGPL-3.0-or-later
"""Golden Files der Liquiditätsvorschau (Fachkonzept Kap. 5.6, 12; E-69).

Ein Fall ist ``konstruiert/GL-nnnn.yaml`` mit ``konstruiert/GL-nnnn.monate.csv``:

- ``id``, ``sorte: konstruiert``, ``beschreibung`` und ``erwartungswerte`` wie bei ``GK-nnnn``.
- Eingaben: ``stichtag``, ``startbestand``, ``puffer``; ``posten`` mit ``bezeichnung``,
  ``richtung``, ``betrag``, ``rhythmus``, ``beginn`` und ``ende`` (oder ``null``); ``zahlungen``
  aus dem Zahlungsplan mit ``tag``, ``richtung``, ``betrag`` und ``herkunft``.
- ``erwartung``: ``frei_je_monat``, ``niedrigster``, ``niedrigster_am``,
  ``niedrigster_ohne_puffer``.
- Die CSV-Datei hat je Monat eine Zeile: ``von,bis,einnahmen,ausgaben,ueberschuss,stand``.

Beträge stehen als Text mit zwei Nachkommastellen. Die Erwartungswerte liefert der Reviewer
(CLAUDE.md, Golden Files); sie stammen nie aus dem Programm. Dieser Test liest die Fälle, die es
gibt, und prüft das Format an einem kleinen Fall, der sich im Kopf nachrechnen lässt.
"""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, cast

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.kern.rhythmus import Rhythmus, faelligkeiten
from app.module.liquiditaet.db import Postenrichtung
from app.module.liquiditaet.vorschau import Zahlung, rechne, zeitraum

ORDNER = Path(__file__).resolve().parent / "konstruiert"
SPALTEN = ["von", "bis", "einnahmen", "ausgaben", "ueberschuss", "stand"]
Betrag = Annotated[str, Field(pattern=r"^-?\d+\.\d{2}$")]


class Modell(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Verfahren(Modell):
    art: str
    beleg: str | None = None


class Erwartungswerte(Modell):
    quelle: Literal["berechnung"]
    berechnet_am: date
    verfahren: list[Verfahren] = Field(min_length=2)


class Posten(Modell):
    bezeichnung: str
    richtung: Postenrichtung
    betrag: Betrag
    rhythmus: Rhythmus
    beginn: date
    ende: date | None


class Planzahlung(Modell):
    tag: date
    richtung: Postenrichtung
    betrag: Betrag
    herkunft: str


class Erwartung(Modell):
    frei_je_monat: Betrag
    niedrigster: Betrag
    niedrigster_am: date
    niedrigster_ohne_puffer: Betrag


class Fall(Modell):
    id: str = Field(pattern=r"^GL-\d{4}$")
    sorte: Literal["konstruiert"]
    beschreibung: str
    erwartungswerte: Erwartungswerte
    stichtag: date
    startbestand: Betrag
    puffer: Betrag
    posten: list[Posten]
    zahlungen: list[Planzahlung]
    erwartung: Erwartung


def pruefe(pfad: Path) -> None:
    """Einen Fall lesen, rechnen und jeden Erwartungswert vergleichen."""
    fall = Fall.model_validate(cast(object, yaml.safe_load(pfad.read_text(encoding="utf-8"))))
    assert fall.id == pfad.stem
    with pfad.with_name(f"{fall.id}.monate.csv").open(encoding="utf-8", newline="") as datei:
        kopf, *monate = list(csv.reader(datei))
    assert kopf == SPALTEN
    von, bis = zeitraum(fall.stichtag)
    zahlungen = [
        Zahlung(tag, Decimal(p.betrag), p.richtung, p.bezeichnung)
        for p in fall.posten
        for tag in faelligkeiten(p.rhythmus, p.beginn, p.ende, von, bis)
    ]
    zahlungen += [
        Zahlung(z.tag, Decimal(z.betrag), z.richtung, z.herkunft, "zahlungsplan")
        for z in fall.zahlungen
    ]
    v = rechne(
        stichtag=fall.stichtag,
        startbestand=Decimal(fall.startbestand),
        puffer=Decimal(fall.puffer),
        zahlungen=zahlungen,
    )
    assert [
        [
            m.von.isoformat(),
            m.bis.isoformat(),
            *(f"{b:.2f}" for b in (m.einnahmen, m.ausgaben, m.ueberschuss, m.stand)),
        ]
        for m in v.monate
    ] == monate
    assert fall.erwartung == Erwartung(
        frei_je_monat=f"{v.frei_je_monat:.2f}",
        niedrigster=f"{v.niedrigster:.2f}",
        niedrigster_am=v.niedrigster_am,
        niedrigster_ohne_puffer=f"{v.niedrigster_ohne_puffer:.2f}",
    )


def test_golden_files() -> None:
    for pfad in sorted(ORDNER.glob("*.yaml")):
        pruefe(pfad)


# Im Kopf gerechnet: 100,00 am Anfang; im Rest des Januars gehen 20,00 ab, im Februar kommen
# 12,00 dazu; 12,00 / 12 = 1,00.
BEISPIEL = """\
id: GL-9999
sorte: konstruiert
beschreibung: Beispiel für das Format
erwartungswerte:
  quelle: berechnung
  berechnet_am: 2026-12-24
  verfahren:
    - art: tabellenkalkulation
    - art: dezimalrechnung
stichtag: 2027-01-20
startbestand: "100.00"
puffer: "90.00"
posten:
  - bezeichnung: Erstattung
    richtung: einnahme
    betrag: "12.00"
    rhythmus: einmalig
    beginn: 2027-02-10
    ende: null
zahlungen:
  - tag: 2027-01-31
    richtung: ausgabe
    betrag: "20.00"
    herkunft: Muster Inkasso
erwartung:
  frei_je_monat: "1.00"
  niedrigster: "80.00"
  niedrigster_am: 2027-01-31
  niedrigster_ohne_puffer: "-10.00"
"""
MONATSENDEN = [28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def beispiel(ordner: Path, inhalt: str = BEISPIEL) -> Path:
    zeilen = [",".join(SPALTEN), "2027-01-21,2027-01-31,0.00,20.00,-20.00,80.00"]
    zeilen += [
        f"2027-{monat:02}-01,2027-{monat:02}-{tag},"
        + ("12.00,0.00,12.00,92.00" if monat == 2 else "0.00,0.00,0.00,92.00")
        for monat, tag in enumerate(MONATSENDEN, start=2)
    ]
    zeilen.append("2028-01-01,2028-01-31,0.00,0.00,0.00,92.00")
    (ordner / "GL-9999.monate.csv").write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    pfad = ordner / "GL-9999.yaml"
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad


def test_format_an_einem_beispiel(tmp_path: Path) -> None:
    pruefe(beispiel(tmp_path))


@pytest.mark.parametrize(
    ("alt", "neu", "fehler"),
    [
        ('frei_je_monat: "1.00"', 'frei_je_monat: "1.01"', AssertionError),
        ('puffer: "90.00"', "puffer: 90.00", ValidationError),
        ("    - art: dezimalrechnung\n", "", ValidationError),
        ("sorte: konstruiert", "sorte: real", ValidationError),
    ],
)
def test_fehler_fallen_auf(tmp_path: Path, alt: str, neu: str, fehler: type[Exception]) -> None:
    assert alt in BEISPIEL
    with pytest.raises(fehler):
        pruefe(beispiel(tmp_path, BEISPIEL.replace(alt, neu)))
