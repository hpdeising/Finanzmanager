# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was ``docs/import/schema.json`` an Text erlaubt, nimmt der Import auch an (E-63).

Ein Werkzeug, das ein Paket gegen das Schema prüft, soll sich darauf verlassen können: Besteht
das Paket das Schema, scheitert keine Einheit an der Länge oder am Zeichenvorrat eines Texts.

Der Test liest dazu jedes freie Textfeld aus dem Schema, also jeden Text ohne Aufzählung, ohne
Format und ohne festes Muster. Ein festes Muster haben Herkunftsschlüssel, Beträge, Uhrzeiten,
Länder, Dateinamen und Prüfsummen; Länder und Dateinamen prüfen eigene Tests unten. Frei sind
die Muster, die nur „eine Zeile“ oder „nicht leer“ verlangen. Jedes freie Feld bekommt im
Beispielpaket nacheinander die Grenzwerte, die das Schema zulässt:

- die größte erlaubte Länge aus Zeichen mit vier Bytes in UTF-8, ohne Grenze 100.000 Zeichen,
- Zeilenumbruch und Tabulator,
- nur Leerzeichen.

Danach muss die Übernahme gelingen, ohne dass das Paket abgelehnt wird oder eine Einheit
scheitert. Ein neues Feld ohne Grenze lässt den Test also scheitern, bis das Schema die Grenze
des Imports nennt. Alle Werte sind erfunden.
"""

import json
import random
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final, cast

import pytest
from sqlalchemy import Engine

from app.kern.dokumente import Ablage
from app.kern.stammdaten.feiertage import LAENDER
from app.kern.uebernahme import Bericht
from app.kern.uebernahme.bericht import Ausgang
from app.module.verbindlichkeiten.uebernahme.modelle import (
    EINE_ZEILE,
    EINE_ZEILE_NICHT_LEER,
    NICHT_LEER,
)
from tests.kern.uebernahme.testmodul import Person, archiv
from tests.module.uebernahme.pakete import (
    IMPORT,
    beispiel_dateien,
    beispiel_json,
    beispielpaket,
    lauf,
)

SCHEMA = cast("dict[str, Any]", json.loads((IMPORT / "schema.json").read_text("utf-8")))
# Muster, die nur Zeichenvorrat und Pflicht eines freien Texts regeln.
FREIE_MUSTER: Final = frozenset({EINE_ZEILE, EINE_ZEILE_NICHT_LEER, NICHT_LEER})
UNBEGRENZT = 100_000
# Zeichen mit vier Bytes in UTF-8 aus dem Block CJK Unified Ideographs Extension B, zufällig
# und fest gesetzt: Gleiche Zeichen ließen sich so gut packen, dass schon die Grenze des Archivs
# für das Verhältnis von entpackter zu gepackter Größe anschlüge.
_ZUFALL = random.Random(63)  # noqa: S311 - fester Testwert, keine Kryptografie
VIER_BYTE = "".join(chr(0x20000 + _ZUFALL.randrange(0xA6DF)) for _ in range(UNBEGRENZT))


@dataclass(frozen=True)
class Feld:
    """Ein freies Textfeld: Definition, Eigenschaft und, bei Listen, ``[]``."""

    definition: str
    name: str
    liste: bool
    teil: dict[str, Any]

    @property
    def kennung(self) -> str:
        return f"{self.definition}.{self.name}" + ("[]" if self.liste else "")


def _aufgeloest(teil: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in teil:
        return cast("dict[str, Any]", SCHEMA["$defs"][teil["$ref"].removeprefix("#/$defs/")])
    return teil


def _textzweig(teil: dict[str, Any]) -> dict[str, Any] | None:
    """Der Zweig für Text, wenn er frei ist; sonst ``None``."""
    for zweig in teil.get("anyOf", [teil]):
        zweig = _aufgeloest(zweig)
        if zweig.get("type") != "string":
            continue
        if {"enum", "const", "format"} & zweig.keys():
            return None
        if "pattern" in zweig and zweig["pattern"] not in FREIE_MUSTER:
            return None
        return zweig
    return None


def freie_felder() -> list[Feld]:
    felder: list[Feld] = []
    for definition, teil in sorted(SCHEMA["$defs"].items()):
        for name, eigenschaft in sorted(teil.get("properties", {}).items()):
            eigenschaft = cast("dict[str, Any]", eigenschaft)
            if (zweig := _textzweig(eigenschaft)) is not None:
                felder.append(Feld(definition, name, liste=False, teil=zweig))
            elif eigenschaft.get("type") == "array":
                zweig = _textzweig(cast("dict[str, Any]", eigenschaft.get("items", {})))
                if zweig is not None:
                    felder.append(Feld(definition, name, liste=True, teil=zweig))
    return felder


def _stellen(
    wert: object, teil: dict[str, Any], definition: str | None, pfad: tuple[str | int, ...]
) -> Iterator[tuple[str, str, tuple[str | int, ...]]]:
    """Alle Stellen im Paket mit Definition und Eigenschaft, nach dem Schema."""
    if "$ref" in teil:
        name = teil["$ref"].removeprefix("#/$defs/")
        yield from _stellen(wert, SCHEMA["$defs"][name], name, pfad)
        return
    if "anyOf" in teil:
        for zweig in teil["anyOf"]:
            ziel = _aufgeloest(zweig)
            passt = {
                "object": isinstance(wert, dict),
                "array": isinstance(wert, list),
                "string": isinstance(wert, str),
            }.get(ziel.get("type", ""), False)
            if passt:
                yield from _stellen(wert, zweig, definition, pfad)
                return
        return
    if isinstance(wert, list) and "items" in teil:
        for nummer, eintrag in enumerate(cast("list[object]", wert)):
            yield from _stellen(eintrag, teil["items"], definition, (*pfad, nummer))
    if isinstance(wert, dict) and "properties" in teil:
        for name, eintrag in cast("dict[str, object]", wert).items():
            if name not in teil["properties"]:
                continue
            if definition is not None:
                yield definition, name, (*pfad, name)
            yield from _stellen(eintrag, teil["properties"][name], None, (*pfad, name))


def testpaket() -> dict[str, Any]:
    """Das Beispielpaket mit allen freien Feldern; was ihm fehlt, kommt hier dazu."""
    paket = beispiel_json()
    paket["glaeubiger"][0].update(
        {
            "ansprechpartner": "Frau Erfunden",
            "telefon": "0000 111111",
            "email": "post@beispiel.invalid",
            "iban": "DE00 0000 0000 0000 0000 00",
            "notiz": "Erfundene Notiz zum Gläubiger",
        }
    )
    paket["vertreter"][0].update(
        {
            "anschrift": "Musterweg 2\n12345 Musterstadt",
            "ansprechpartner": "Herr Erfunden",
            "email": "inkasso@beispiel.invalid",
            "notiz": "Erfundene Notiz zum Vertreter",
        }
    )
    akte, zweite = paket["akten"]
    akte["einschaetzung"] = "Erfundene Einschätzung"
    akte["titel"][0]["land"] = "NW"
    akte["zahlungen"][0]["belege"] = ["D1"]
    akte["wiedervorlagen"][0]["notiz"] = "Erfundene Notiz zur Wiedervorlage"
    akte["ereignisse"].append(
        {
            "typ": "eintragungsanordnung",
            "datum": "2022-08-01",
            "bekanntgabe_am": "2022-08-03",
            "dr_aktenzeichen": "DR 1/22",
            "gerichtsvollzieher": "Erfundene Gerichtsvollzieherin",
            "gericht_land": "NW",
            "belege": ["D1"],
        }
    )
    zweite["ereignisse"] = [
        {
            "typ": "erlass",
            "datum": "2026-12-05",
            "umfang": "betrag",
            "betrag": "10.00",
            "bestandteile": ["hauptforderung"],
        }
    ]
    zweite["vergleichswert"].update(
        {"abweichung_bestaetigt": True, "begruendung": "Erfundene Begründung"}
    )
    return paket


# Schlüssel und die Verweise darauf; sie werden innerhalb einer Akte oder eines Eintrags am
# Gläubiger gemeinsam geändert, damit der Verweis nicht ins Leere geht.
VERWEISE: Final = (
    {
        ("DokumentPaket", "schluessel"),
        ("EreignisPaket", "belege"),
        ("SchriftverkehrPaket", "belege"),
        ("ZahlungPaket", "belege"),
    },
    {("TitelPaket", "schluessel"), ("EreignisPaket", "titel")},
    {("BestandteilPaket", "kennung"), ("EreignisPaket", "bestandteile")},
)


def stelle(paket: dict[str, Any], feld: Feld) -> tuple[str | int, ...]:
    for definition, name, pfad in _stellen(paket, SCHEMA, None, ()):
        if (definition, name) == (feld.definition, feld.name):
            return (*pfad, 0) if feld.liste else pfad
    raise AssertionError(f"{feld.kennung} kommt im Testpaket nicht vor; bitte ergänzen.")


def _lies(paket: dict[str, Any], pfad: tuple[str | int, ...]) -> Any:
    ziel: Any = paket
    for schritt in pfad:
        ziel = ziel[schritt]
    return ziel


def setze(paket: dict[str, Any], feld: Feld, wert: str) -> None:
    """``wert`` an die erste Stelle von ``feld``; bei einem Schlüssel auch an die Verweise
    derselben Akte oder desselben Eintrags."""
    pfad = stelle(paket, feld)
    alt = _lies(paket, pfad)
    gruppe: set[tuple[str, str]] = next(
        (g for g in VERWEISE if (feld.definition, feld.name) in g), set[tuple[str, str]]()
    )
    for definition, name, ort in list(_stellen(paket, SCHEMA, None, ())):
        if (definition, name) not in gruppe or ort[:2] != pfad[:2]:
            continue
        inhalt = _lies(paket, ort)
        if isinstance(inhalt, list):
            liste = cast("list[object]", inhalt)
            liste[:] = [wert if eintrag == alt else eintrag for eintrag in liste]
        elif inhalt == alt:
            _lies(paket, ort[:-1])[ort[-1]] = wert
    _lies(paket, pfad[:-1])[pfad[-1]] = wert


def grenzwerte(teil: dict[str, Any]) -> dict[str, str]:
    """Die Werte, die das Schema am Rand noch zulässt."""
    hoechstens = cast("int", teil.get("maxLength", UNBEGRENZT))
    werte = {"laengster": VIER_BYTE[:hoechstens]}
    for name, wert in (("umbruch", "Erfunden\nTab\tText"), ("leer", " ")):
        if len(wert) >= teil.get("minLength", 0) and (
            "pattern" not in teil or re.search(teil["pattern"], wert)
        ):
            werte[name] = wert
    return werte


def befunde(bericht: Bericht) -> list[str]:
    """Was abgelehnt wurde oder gescheitert ist; lange Werte gekürzt."""
    zeilen = [str(b) for b in bericht.abgelehnt] + [
        str(m) for m in bericht.meldungen if m.ausgang is Ausgang.GESCHEITERT
    ]
    return [re.sub(r"[\U00020000-\U0002A6DF]{20,}", "…", z)[:500] for z in zeilen]


FAELLE = [
    pytest.param(feld, name, wert, id=f"{feld.kennung}-{name}")
    for feld in freie_felder()
    for name, wert in grenzwerte(feld.teil).items()
]


def test_jedes_freie_feld_kommt_im_testpaket_vor() -> None:
    paket = testpaket()
    for feld in freie_felder():
        stelle(paket, feld)


@pytest.mark.parametrize(("feld", "art", "wert"), FAELLE)
def test_grenzwert_des_schemas_wird_uebernommen(
    app: Engine, person: Person, ablage: Ablage, feld: Feld, art: str, wert: str
) -> None:
    paket = testpaket()
    setze(paket, feld, wert)
    bericht = lauf(app, person, ablage, beispielpaket(paket))
    assert not bericht.gescheitert, befunde(bericht)


def test_testpaket_wird_uebernommen(app: Engine, person: Person, ablage: Ablage) -> None:
    """Grundlage: Ohne Grenzwerte gelingt die Übernahme des Testpakets."""
    bericht = lauf(app, person, ablage, beispielpaket(testpaket()))
    assert not bericht.gescheitert, befunde(bericht)


def _muster(definition: str, name: str) -> str:
    eigenschaft = cast("dict[str, Any]", SCHEMA["$defs"][definition]["properties"][name])
    zweige = [z for z in eigenschaft.get("anyOf", [eigenschaft]) if "pattern" in z]
    assert len(zweige) == 1, f"{definition}.{name} hat kein Muster."
    return cast("str", zweige[0]["pattern"])


@pytest.mark.parametrize(
    ("definition", "name"), [("EreignisPaket", "gericht_land"), ("TitelPaket", "land")]
)
def test_land_im_schema_sind_genau_die_bekannten_laender(definition: str, name: str) -> None:
    """Das Muster nennt genau die Kürzel, die der Import kennt (``LAENDER``)."""
    muster = _muster(definition, name)
    kuerzel = re.fullmatch(r"\^\(\?:([A-Z|]+)\)\$", muster)
    assert kuerzel is not None, muster
    assert set(kuerzel.group(1).split("|")) == LAENDER


def _datei_erlaubt(datei: str) -> bool:
    teil = cast("dict[str, Any]", SCHEMA["$defs"]["DokumentPaket"]["properties"]["datei"])
    return len(datei) <= teil["maxLength"] and re.search(teil["pattern"], datei) is not None


DATEINAMEN = [
    "a",
    ".a",
    "a.",
    "...",
    ". .",
    "  a  ",
    "Erfunden ä€\N{GRINNING FACE}.pdf",
    "x" * 251 + ".pdf",
]


@pytest.mark.parametrize("dateiname", DATEINAMEN, ids=lambda n: f"{len(n)} Zeichen {n[:12]!r}")
def test_dateiname_am_rand_des_musters_wird_uebernommen(
    app: Engine, person: Person, ablage: Ablage, dateiname: str
) -> None:
    """Ein Name, den das Schema für ``datei`` zulässt, besteht auch die Prüfungen des Archivs
    und der Ablage (``normalisiere_dateiname``)."""
    datei = f"dokumente/{dateiname}"
    assert _datei_erlaubt(datei)
    paket = testpaket()
    dokument = paket["akten"][0]["dokumente"][0]
    inhalt = beispiel_dateien()[dokument["datei"]]
    dokument["datei"] = datei
    text = json.dumps(paket)
    dateien = [(n, d) for n, d in beispiel_dateien().items() if json.dumps(n) in text]
    bericht = lauf(app, person, ablage, archiv(paket, [*dateien, (datei, inhalt)]))
    assert not bericht.gescheitert, befunde(bericht)


@pytest.mark.parametrize(
    "dateiname",
    [".", "..", " . ", " .. ", "", " ", "a\\b", "a\tb", "a\x85b", "a/b", "x" * 256],
    ids=repr,
)
def test_schema_lehnt_dateinamen_ab_die_der_import_ablehnt(dateiname: str) -> None:
    """Gegenprobe: Archiv und Ablage lehnen diese Namen ab, also auch das Schema."""
    assert not _datei_erlaubt(f"dokumente/{dateiname}")
