# SPDX-License-Identifier: AGPL-3.0-or-later
"""Golden Files der eigenen Forderungen (Fachkonzept Kap. 5, 12; E-70).

Ein Fall ist ``konstruiert/GF-nnnn.yaml`` mit drei CSV-Dateien daneben:

- ``id``, ``sorte: konstruiert``, ``beschreibung`` und ``erwartungswerte`` wie bei ``GK-nnnn``.
- Eingaben: ``stichtag``, ``land`` (des Haushalts); ``forderung`` mit den Vorgaben der Rechnung
  (``anrechnung``, ``reihenfolge`` oder ``null``, ``tageszaehlung``, ``zinsbeginn``, ``zahltag``,
  ``teilung``) und den Prüfpunkten ``p01``, ``p02``, ``p17``; ``bestandteile`` mit ``kennung``,
  ``art``, ``betrag``, ``entstanden_am``, ``faellig_am``, ``kenntnis_am`` und ``zinsregeln``;
  ``ereignisse`` mit ``typ``, ``datum`` und, je nach Typ, ``betrag``, ``umfang``,
  ``bestandteile``. ``zahlung_zurueckgegeben`` ist eine zurückgegebene Zahlung (P-17); sie
  mindert den offenen Betrag nicht.
- ``erwartung``: ``hauptforderung``, ``zinsen``, ``kosten``, ``gesamt``.
- ``GF-nnnn.rechenweg.csv`` und ``GF-nnnn.anrechnung.csv`` mit den Spalten aus Kap. 12.
- ``GF-nnnn.verjaehrung.csv``: ``gegenstand,ende``, je Gegenstand das früheste Ende der
  zulässigen Varianten (Kap. 5.5), in der Reihenfolge der Bestandteile, Zinsen je Kalenderjahr
  direkt nach ihrem Bestandteil.

Die Erwartungswerte liefert der Reviewer (CLAUDE.md, Golden Files); sie stammen nie aus dem
Programm. Der Test liest die Fälle, die es gibt, und prüft das Format an einem kleinen Fall, der
sich im Kopf nachrechnen lässt.
"""

import csv
import uuid
from collections.abc import Container
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, cast

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.kern.geld import schneide_ab
from app.kern.stammdaten import (
    Stammdaten,
    lade_auskunfteien,
    lade_basiszinsreihe,
    lade_feiertagskalender,
    lade_vollstreckungsgerichte,
)
from app.module.forderungen.inhalt import Bestandteildaten, Ereignisdaten, Inhalt, Schuldnerdaten
from app.module.forderungen.inhalt import rechne as rechne_forderung
from app.rechenwerk import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Gruppe,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
)
from app.rechenwerk.verjaehrung import (
    Neubeginnwahl,
    Pruefpunkte,
    Ruecklastschriftwahl,
    Werktagswahl,
)

ORDNER = Path(__file__).resolve().parent / "konstruiert"
RECHENWEG = (
    "bestandteil,von,bis,grund,tage,tagesbasis,basis,basiszins,satz,zins_ungerundet,zins_gerundet"
)
ANRECHNUNG = "zahlung,betrag,bestandteil,gruppe,angerechnet,offen_danach"
VERJAEHRUNG = "gegenstand,ende"
ZURUECKGEGEBEN = "zahlung_zurueckgegeben"
STAMMDATEN = Stammdaten(
    lade_basiszinsreihe(),
    lade_feiertagskalender(),
    lade_vollstreckungsgerichte(),
    lade_auskunfteien(),
)
NULL_ID = uuid.UUID(int=0)
Betrag = Annotated[str, Field(pattern=r"^\d+\.\d{2}$")]
Satz = Annotated[str, Field(pattern=r"^\d+(\.\d+)?$")]


class Modell(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Verfahren(Modell):
    art: str
    beleg: str | None = None


class Erwartungswerte(Modell):
    quelle: Literal["berechnung"]
    berechnet_am: date
    verfahren: list[Verfahren] = Field(min_length=2)


class Vorgaben(Modell):
    anrechnung: Literal["bgb_367", "individuell"]
    reihenfolge: tuple[Gruppe, ...] | None
    tageszaehlung: Tageszaehlung
    zinsbeginn: Zinsbeginn
    zahltag: Zahltag
    teilung: Teilung
    p01: Werktagswahl
    p02: Neubeginnwahl
    p17: Ruecklastschriftwahl


class Regel(Modell):
    typ: Zinsregeltyp
    ab: date
    bis: date | None = None
    satz: Satz | None = None
    aufschlag: Satz | None = None


class Teil(Modell):
    kennung: str
    art: Bestandteilart
    betrag: Betrag
    entstanden_am: date | None
    faellig_am: date | None
    kenntnis_am: date | None = None
    zinsregeln: list[Regel]


class Geschehen(Modell):
    typ: Literal["zahlung_zurueckgegeben"] | Ereignistyp
    datum: date
    betrag: Betrag | None = None
    umfang: Erlassumfang | None = None
    bestandteile: tuple[str, ...] = ()


class Erwartung(Modell):
    hauptforderung: Betrag
    zinsen: Betrag
    kosten: Betrag
    gesamt: Betrag


class Fall(Modell):
    id: str = Field(pattern=r"^GF-\d{4}$")
    sorte: Literal["konstruiert"]
    beschreibung: str
    erwartungswerte: Erwartungswerte
    stichtag: date
    land: str
    forderung: Vorgaben
    bestandteile: list[Teil]
    ereignisse: list[Geschehen]
    erwartung: Erwartung


def _teil(b: Teil) -> Bestandteildaten:
    regeln = [
        Zinsregel(
            r.typ,
            ab=r.ab,
            bis=r.bis,
            satz=None if r.satz is None else Decimal(r.satz),
            aufschlag=None if r.aufschlag is None else Decimal(r.aufschlag),
        )
        for r in b.zinsregeln
    ]
    teil = Bestandteil(
        b.kennung,
        b.art,
        Decimal(b.betrag),
        regeln,
        b.entstanden_am,
        faellig_am=b.faellig_am,
        kenntnis_am=b.kenntnis_am,
    )
    return Bestandteildaten(
        NULL_ID, b.kennung, None, nicht_lesbar=False, storniert_am=None, teil=teil
    )


def _ereignis(g: Geschehen) -> Ereignisdaten:
    zurueck = g.typ == ZURUECKGEGEBEN
    typ = Ereignistyp.ZAHLUNG if g.typ == ZURUECKGEGEBEN else g.typ
    zahlung = typ is Ereignistyp.ZAHLUNG
    betrag = None if g.betrag is None else Decimal(g.betrag)
    ereignis = Ereignis(
        typ,
        g.datum,
        betrag=None if zahlung else betrag,
        umfang=g.umfang,
        bestandteile=g.bestandteile,
        zurueckgegeben=zurueck,
    )
    buchung = NULL_ID if zahlung and not zurueck else None
    return Ereignisdaten(NULL_ID, typ, g.datum, betrag, buchung, storniert=False, ereignis=ereignis)


def _inhalt(fall: Fall) -> Inhalt:
    v = fall.forderung
    return Inhalt(
        id=NULL_ID,
        schuldner=Schuldnerdaten(NULL_ID, "Muster", None, None, None, nicht_lesbar=False),
        bezeichnung=fall.id,
        rechtsgrund=None,
        notiz=None,
        nicht_lesbar=False,
        parameter=Aktenparameter(
            anrechnung=Anrechnungsregel(v.anrechnung),
            tageszaehlung=v.tageszaehlung,
            zinsbeginn=v.zinsbeginn,
            zahltag=v.zahltag,
            teilung=v.teilung,
            reihenfolge=v.reihenfolge,
        ),
        pruefpunkte=Pruefpunkte(v.p01, v.p02, v.p17),
        eroeffnet_am=fall.stichtag,
        irrtuemlich_am=None,
        bestandteile=tuple(_teil(b) for b in fall.bestandteile),
        ereignisse=tuple(_ereignis(g) for g in fall.ereignisse),
        haushalt_land=fall.land,
    )


def _zeilen(pfad: Path, fall: Fall, name: str, kopf: str) -> list[dict[str, str]]:
    with pfad.with_name(f"{fall.id}.{name}.csv").open(encoding="utf-8", newline="") as datei:
        leser = csv.DictReader(datei)
        assert leser.fieldnames == kopf.split(",")
        return list(leser)


def _zahl(wert: Decimal | None) -> str:
    """Zahl so, wie sie in den CSV-Dateien steht: ohne Nullen am Ende, sonst wie geschrieben."""
    return "" if wert is None else f"{wert.normalize():f}"


def _norm(zeile: dict[str, str], zahlen: Container[str]) -> dict[str, str]:
    return {k: _zahl(Decimal(v)) if k in zahlen and v else v for k, v in zeile.items()}


def pruefe(pfad: Path) -> None:
    """Einen Fall lesen, rechnen und jeden Erwartungswert vergleichen."""
    fall = Fall.model_validate(cast(object, yaml.safe_load(pfad.read_text(encoding="utf-8"))))
    assert fall.id == pfad.stem
    stand = rechne_forderung(_inhalt(fall), fall.stichtag, STAMMDATEN)
    e = stand.ergebnis
    assert e is not None, stand.hinweise
    assert fall.erwartung == Erwartung(
        hauptforderung=f"{e.hauptforderung:.2f}",
        zinsen=f"{e.zinsen:.2f}",
        kosten=f"{e.kosten:.2f}",
        gesamt=f"{e.gesamt:.2f}",
    )

    rechenweg = _zeilen(pfad, fall, "rechenweg", RECHENWEG)
    zahlen = set(RECHENWEG.split(",")[4:])
    assert [_norm(z, zahlen) for z in rechenweg] == [
        {
            "bestandteil": a.bestandteil,
            "von": a.von.isoformat(),
            "bis": a.bis.isoformat(),
            "grund": "+".join(g.value for g in a.gruende),
            "tage": str(a.tage),
            "tagesbasis": str(a.tagesbasis),
            "basis": _zahl(a.basis),
            "basiszins": _zahl(a.basiszins),
            "satz": _zahl(a.satz),
            # Der exakte Wert beginnt mit den angegebenen Stellen (Kap. 12).
            "zins_ungerundet": _zahl(
                schneide_ab(a.zins_exakt, len(z["zins_ungerundet"].partition(".")[2]))
            ),
            "zins_gerundet": _zahl(a.zins),
        }
        for a, z in zip(e.abschnitte, rechenweg, strict=True)
    ]

    anrechnung = _zeilen(pfad, fall, "anrechnung", ANRECHNUNG)
    assert [_norm(z, {"betrag", "angerechnet", "offen_danach"}) for z in anrechnung] == [
        {
            "zahlung": z.zahlung.datum.isoformat(),
            "betrag": _zahl(z.zahlung.betrag),
            "bestandteil": z.bestandteil or "",
            "gruppe": "ueberzahlung" if z.gruppe is None else z.gruppe.value,
            "angerechnet": _zahl(z.angerechnet),
            "offen_danach": _zahl(z.offen_danach),
        }
        for z in e.anrechnungen
    ]

    assert stand.verjaehrung is not None, stand.hinweise
    assert _zeilen(pfad, fall, "verjaehrung", VERJAEHRUNG) == [
        {
            "gegenstand": v.eintrag.gegenstand,
            "ende": "" if v.eintrag.ende is None else v.eintrag.ende.isoformat(),
        }
        for v in stand.verjaehrung
    ]


def test_golden_files() -> None:
    for pfad in sorted(ORDNER.glob("*.yaml")):
        pruefe(pfad)


# Im Kopf gerechnet: 3,65 % aus 1.000,00 sind 0,10 am Tag, vom 01.01. bis 10.01.2026 also 1,00.
# Die Zahlung über 1,00 tilgt die Zinsen, danach laufen bis zum 20.01. wieder 10 Tage. Die Frist
# begänne am 01.01.2027; zählt die Zahlung schon vorher als Neubeginn, endet sie drei Jahre nach
# dem 10.01.2026 und damit früher. Dasselbe gilt für die Zinsen aus 2026.
BEISPIEL = """\
id: GF-9999
sorte: konstruiert
beschreibung: Beispiel für das Format
erwartungswerte:
  quelle: berechnung
  berechnet_am: 2026-12-24
  verfahren:
    - art: tabellenkalkulation
    - art: dezimalrechnung
stichtag: 2026-01-20
land: SH
forderung:
  anrechnung: bgb_367
  reihenfolge: null
  tageszaehlung: act_365
  zinsbeginn: genannter_tag
  zahltag: alter_betrag
  teilung: kalender
  p01: frueheres_ende
  p02: frueheres_ende
  p17: frueheres_ende
bestandteile:
  - kennung: Hauptforderung
    art: hauptforderung
    betrag: "1000.00"
    entstanden_am: 2026-01-01
    faellig_am: 2026-01-01
    zinsregeln:
      - {typ: fest, satz: "3.65", ab: 2026-01-01}
ereignisse:
  - {typ: zahlung, datum: 2026-01-10, betrag: "1.00"}
erwartung:
  hauptforderung: "1000.00"
  zinsen: "1.00"
  kosten: "0.00"
  gesamt: "1001.00"
"""
DATEIEN = {
    "rechenweg": RECHENWEG
    + """
Hauptforderung,2026-01-01,2026-01-10,zinsbeginn,10,365,1000.00,,3.65,1.000000,1.00
Hauptforderung,2026-01-11,2026-01-20,zahlung,10,365,1000.00,,3.65,1.000000,1.00
""",
    "anrechnung": ANRECHNUNG + "\n2026-01-10,1.00,Hauptforderung,zinsen,1.00,0.00\n",
    "verjaehrung": VERJAEHRUNG
    + "\nHauptforderung,2029-01-10\nHauptforderung: Zinsen 2026,2029-01-10\n",
}


def beispiel(ordner: Path, inhalt: str = BEISPIEL) -> Path:
    for name, text in DATEIEN.items():
        (ordner / f"GF-9999.{name}.csv").write_text(text, encoding="utf-8")
    pfad = ordner / "GF-9999.yaml"
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad


def test_format_an_einem_beispiel(tmp_path: Path) -> None:
    pruefe(beispiel(tmp_path))


@pytest.mark.parametrize(
    ("alt", "neu", "fehler"),
    [
        ('gesamt: "1001.00"', 'gesamt: "1001.01"', AssertionError),
        ("  p02: frueheres_ende\n", "", ValidationError),
        ("    - art: dezimalrechnung\n", "", ValidationError),
        ("anrechnung: bgb_367", "anrechnung: bgb_497", ValidationError),
    ],
)
def test_fehler_fallen_auf(tmp_path: Path, alt: str, neu: str, fehler: type[Exception]) -> None:
    assert alt in BEISPIEL
    with pytest.raises(fehler):
        pruefe(beispiel(tmp_path, BEISPIEL.replace(alt, neu)))
