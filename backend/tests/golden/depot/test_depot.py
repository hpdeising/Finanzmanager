# SPDX-License-Identifier: AGPL-3.0-or-later
"""Golden Files des Depots (Fachkonzept Kap. 5.7, 12; E-71).

Ein Fall ist ``konstruiert/GD-nnnn.yaml`` mit zwei CSV-Dateien daneben. Er beschreibt ein Depot.

- ``id``, ``sorte: konstruiert``, ``beschreibung`` und ``erwartungswerte`` wie bei ``GK-nnnn``.
- Eingaben: ``stichtag``; ``wertpapiere`` mit ``kennung``, ``art`` und ``kurse`` (``tag``,
  ``kurs``; bei einer Anleihe in Prozent des Nennwerts); ``vorgaenge`` in der Reihenfolge der
  Erfassung mit ``art``, ``tag``, ``wertpapier`` und, je nach Art, ``stueck`` (bei einer Anleihe
  der Nennbetrag), ``betrag``, ``gebuehr``, ``steuer``, ``neu`` und ``alt``, ``einstand``,
  ``angeschafft_am``.
- ``GD-nnnn.abgaenge.csv``: ``tag,art,wertpapier,angeschafft_am,stueck,einstand,gewinn``, eine
  Zeile je verbrauchtem Posten in der Reihenfolge der Vorgänge. ``gewinn`` steht nur in der
  letzten Zeile eines Verkaufs und gilt für ihn als Ganzes. Leer heißt: nicht genannt.
- ``GD-nnnn.bestand.csv``: ``wertpapier,stueck,einstand,stueck_ohne_einstand,kurs_am,kurswert,
  gewinn``, eine Zeile je Wertpapier mit Bestand am Stichtag, in der Reihenfolge der Eingabe.

Die Erwartungswerte liefert der Reviewer (CLAUDE.md, Golden Files); sie stammen nie aus dem
Programm. Der Test liest die Fälle, die es gibt, und prüft das Format an einem kleinen Fall, der
sich im Kopf nachrechnen lässt.
"""

import csv
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, cast

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.module.depot.bestand import (
    NULL,
    Abgang,
    Vorgang,
    Vorgangsart,
    Wertpapierart,
    rechne_bestand,
)
from app.module.depot.inhalt import Kursstand, Position, Wertpapier

ORDNER = Path(__file__).resolve().parent / "konstruiert"
ABGAENGE = "tag,art,wertpapier,angeschafft_am,stueck,einstand,gewinn"
BESTAND = "wertpapier,stueck,einstand,stueck_ohne_einstand,kurs_am,kurswert,gewinn"
NULL_ID = uuid.UUID(int=0)
Betrag = Annotated[str, Field(pattern=r"^-?\d+\.\d{2}$")]
Zahl = Annotated[str, Field(pattern=r"^\d+(\.\d{1,8})?$")]


class Modell(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Verfahren(Modell):
    art: str
    beleg: str | None = None


class Erwartungswerte(Modell):
    quelle: Literal["berechnung"]
    berechnet_am: date
    verfahren: list[Verfahren] = Field(min_length=2)


class Kurs(Modell):
    tag: date
    kurs: Zahl


class Papier(Modell):
    kennung: str
    art: Wertpapierart
    kurse: list[Kurs]


class Geschehen(Modell):
    art: Vorgangsart
    tag: date
    wertpapier: str | None = None
    stueck: Zahl | None = None
    betrag: Betrag | None = None
    gebuehr: Betrag | None = None
    steuer: Betrag | None = None
    neu: Zahl | None = None
    alt: Zahl | None = None
    einstand: Betrag | None = None
    angeschafft_am: date | None = None


class Fall(Modell):
    id: str = Field(pattern=r"^GD-\d{4}$")
    sorte: Literal["konstruiert"]
    beschreibung: str
    erwartungswerte: Erwartungswerte
    stichtag: date
    wertpapiere: list[Papier]
    vorgaenge: list[Geschehen]


def _dezimal(wert: str | None) -> Decimal | None:
    return None if wert is None else Decimal(wert)


def _vorgang(nummer: int, g: Geschehen) -> Vorgang:
    return Vorgang(
        uuid.UUID(int=nummer),
        g.art,
        g.tag,
        nummer,
        stueck=_dezimal(g.stueck) or NULL,
        betrag=_dezimal(g.betrag) or NULL,
        gebuehr=_dezimal(g.gebuehr) or NULL,
        steuer=_dezimal(g.steuer) or NULL,
        neu=_dezimal(g.neu),
        alt=_dezimal(g.alt),
        einstand=_dezimal(g.einstand),
        angeschafft_am=g.angeschafft_am,
    )


def _wertpapier(papier: Papier, stichtag: date) -> Wertpapier:
    kurse = [k for k in papier.kurse if k.tag <= stichtag]
    letzter = max(kurse, key=lambda k: k.tag, default=None)
    kurs = None if letzter is None else Kursstand(NULL_ID, letzter.tag, Decimal(letzter.kurs))
    return Wertpapier(NULL_ID, papier.kennung, papier.art, papier.kennung, kurs)


def _betrag(wert: Decimal | None) -> str:
    return "" if wert is None else f"{wert:.2f}"


def _stueck(wert: Decimal) -> str:
    return "0" if wert == 0 else f"{wert.normalize():f}"


def _zeilen(pfad: Path, name: str, kopf: str) -> list[dict[str, str]]:
    with pfad.with_name(f"{pfad.stem}.{name}.csv").open(encoding="utf-8", newline="") as datei:
        leser = csv.DictReader(datei)
        assert leser.fieldnames == kopf.split(",")
        return list(leser)


def _abgang(kennung: str, abgang: Abgang) -> list[dict[str, str]]:
    letzte = len(abgang.verbrauch) - 1
    return [
        {
            "tag": abgang.tag.isoformat(),
            "art": abgang.art.value,
            "wertpapier": kennung,
            "angeschafft_am": teil.angeschafft_am.isoformat(),
            "stueck": _stueck(teil.stueck),
            "einstand": _betrag(teil.einstand),
            "gewinn": _betrag(abgang.gewinn) if stelle == letzte else "",
        }
        for stelle, teil in enumerate(abgang.verbrauch)
    ]


def pruefe(pfad: Path) -> None:
    """Einen Fall lesen, rechnen und jeden Erwartungswert vergleichen."""
    fall = Fall.model_validate(cast(object, yaml.safe_load(pfad.read_text(encoding="utf-8"))))
    assert fall.id == pfad.stem
    vorgaenge = [(g.wertpapier, _vorgang(n, g)) for n, g in enumerate(fall.vorgaenge, start=1)]
    positionen = [
        Position(
            _wertpapier(p, fall.stichtag),
            rechne_bestand((v for w, v in vorgaenge if w == p.kennung), fall.stichtag),
        )
        for p in fall.wertpapiere
    ]
    abgaenge = sorted(
        ((a, p.wertpapier.isin) for p in positionen for a in p.bestand.abgaenge),
        key=lambda paar: (paar[0].tag, paar[0].vorgang_id.int),
    )
    assert _zeilen(pfad, "abgaenge", ABGAENGE) == [
        zeile for abgang, kennung in abgaenge for zeile in _abgang(kennung, abgang)
    ]
    assert _zeilen(pfad, "bestand", BESTAND) == [
        {
            "wertpapier": p.wertpapier.isin,
            "stueck": _stueck(p.bestand.stueck),
            "einstand": _betrag(p.bestand.einstand),
            "stueck_ohne_einstand": _stueck(p.bestand.stueck_ohne_einstand),
            "kurs_am": "" if p.wertpapier.kurs is None else p.wertpapier.kurs.tag.isoformat(),
            "kurswert": _betrag(p.kurswert),
            "gewinn": _betrag(p.gewinn),
        }
        for p in positionen
        if p.bestand.posten
    ]


def test_golden_files() -> None:
    for pfad in sorted(ORDNER.glob("*.yaml")):
        pruefe(pfad)


# Im Kopf gerechnet: 10 Stück kosten 100 + 1 = 101,00, weitere 10 kosten 200,00. Verkauft werden
# 15: die ersten zehn zu 101,00 und fünf zu 100,00; 300 - 2 - 201 = 97,00. Es bleiben fünf Stück
# zu 100,00; fünf mal 21,50 sind 107,50.
BEISPIEL = """\
id: GD-9999
sorte: konstruiert
beschreibung: Beispiel für das Format
erwartungswerte:
  quelle: berechnung
  berechnet_am: 2026-12-24
  verfahren:
    - art: tabellenkalkulation
    - art: dezimalrechnung
stichtag: 2025-06-30
wertpapiere:
  - kennung: Fonds
    art: etf
    kurse:
      - {tag: 2025-06-01, kurs: "21.50"}
      - {tag: 2025-07-01, kurs: "30.00"}
vorgaenge:
  - {art: kauf, tag: 2025-01-02, wertpapier: Fonds, stueck: "10", betrag: "100.00", gebuehr: "1.00"}
  - {art: kauf, tag: 2025-02-03, wertpapier: Fonds, stueck: "10", betrag: "200.00"}
  - {art: verkauf, tag: 2025-03-04, wertpapier: Fonds, stueck: "15", betrag: "300.00", gebuehr: "2.00"}
"""  # noqa: E501
DATEIEN = {
    "abgaenge": ABGAENGE
    + """
2025-03-04,verkauf,Fonds,2025-01-02,10,101.00,
2025-03-04,verkauf,Fonds,2025-02-03,5,100.00,97.00
""",
    "bestand": BESTAND + "\nFonds,5,100.00,0,2025-06-01,107.50,7.50\n",
}


def beispiel(ordner: Path, inhalt: str = BEISPIEL) -> Path:
    for name, text in DATEIEN.items():
        (ordner / f"GD-9999.{name}.csv").write_text(text, encoding="utf-8")
    pfad = ordner / "GD-9999.yaml"
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad


def test_format_an_einem_beispiel(tmp_path: Path) -> None:
    pruefe(beispiel(tmp_path))


@pytest.mark.parametrize(
    ("alt", "neu", "fehler"),
    [
        ('betrag: "200.00"', 'betrag: "200.01"', AssertionError),
        ('kurs: "21.50"', 'kurs: "21.51"', AssertionError),
        ("    - art: dezimalrechnung\n", "", ValidationError),
        ("art: etf", "art: muenze", ValidationError),
    ],
)
def test_fehler_fallen_auf(tmp_path: Path, alt: str, neu: str, fehler: type[Exception]) -> None:
    assert alt in BEISPIEL
    with pytest.raises(fehler):
        pruefe(beispiel(tmp_path, BEISPIEL.replace(alt, neu)))
