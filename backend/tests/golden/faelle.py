# SPDX-License-Identifier: AGPL-3.0-or-later
"""Golden Files einlesen und ihr Format prüfen (Fachkonzept Kap. 12, CLAUDE.md).

``lies_fall`` liest eine YAML-Datei mit ihren CSV-Dateien und prüft alles, was Kap. 12 über
das Format sagt. Es rechnet nichts nach: Erwartungswerte stammen nie aus dem Programm.
"""

import csv
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import cast

import yaml

from app.kern.geld import betrag
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Bestreitensumfang,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Tageszaehlung,
    Teilung,
    Vergleichspartei,
    Zahltag,
    Zahlung,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.status import Merkmal, Status

GOLDEN = Path(__file__).resolve().parent
SORTEN = {"real": "GR", "konstruiert": "GK"}

ANRECHNUNGSREGELN = {"bgb_367", "bgb_497", "individuell"}
TAGESZAEHLUNGEN = {"act_365", "act_act", "act_360", "30_360"}
ZINSBEGINNE = {"genannter_tag", "folgetag"}
ZAHLTAGE = {"alter_betrag", "verminderter_betrag"}
TEILUNGEN = {"kalender", "satzwechsel"}
BESTANDTEILARTEN = {
    "hauptforderung",
    "zinsen",
    "kosten_vorgerichtlich",
    "kosten_verfahren",
    "kosten_vollstreckung",
}
ZINSREGELTYPEN = {
    "gesetzlich_288_1",
    "gesetzlich_288_2",
    "kostenfestsetzung",
    "basiszins_plus",
    "fest",
    "keine",
}
# Gründe in der Reihenfolge aus Kap. 12; zinsbeginn steht immer allein.
GRUENDE = ("halbjahr", "jahreswechsel", "teilungstag", "zahlung", "erlass", "regelwechsel")
GRUPPEN = {"kosten", "zinsen", "hauptforderung", "ueberzahlung"}
# Ereignisse stehen in der YAML-Datei mit Typ, Datum und ihren Angaben (Kap. 12, M9b); Zahlungen
# stehen nur unter ``zahlungen``.
EREIGNISTYPEN = {t.value for t in Ereignistyp} - {Ereignistyp.ZAHLUNG.value}
EREIGNISANGABEN = {"von", "betrag", "gueltig_bis", "zahlbar_bis", "rate", "umfang", "bestandteile"}
# Buchungsarten einer Festschreibung in der Reihenfolge aus Kap. 12; Gegenkonten in dieser Folge
# hinter den Konten der Bestandteile.
BUCHUNGSARTEN = ("zinslauf", "anrechnung", "erlass")
GEGENKONTEN = ("zahlungen", "zinsaufwand", "erlass")
SUMMEN = ("hauptforderung", "zinsen", "kosten", "gesamt")

KOPF_RECHENWEG = [
    "bestandteil",
    "von",
    "bis",
    "grund",
    "tage",
    "tagesbasis",
    "basis",
    "basiszins",
    "satz",
    "zins_ungerundet",
    "zins_gerundet",
]
KOPF_ANRECHNUNG = ["zahlung", "betrag", "bestandteil", "gruppe", "angerechnet", "offen_danach"]
KOPF_ERLASS = ["erlass", "umfang", "bestandteil", "gruppe", "erlassen", "offen_danach"]
KOPF_FESTSCHREIBUNG = ["stichtag", "art", "korrigiert", "konto", "betrag"]

_BETRAG = re.compile(r"-?[0-9]+\.[0-9]{2}")
_UNGERUNDET = re.compile(r"-?[0-9]+\.[0-9]{6,}")
_SATZ = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_GANZ = re.compile(r"[0-9]+")
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class FormatError(Exception):
    """Ein Golden File verletzt das Format aus Fachkonzept Kap. 12."""


@dataclass(frozen=True)
class Csv:
    """Eine CSV-Datei: Name und Datenzeilen. Zeile ``i`` der Liste ist Editorzeile ``i + 2``."""

    name: str
    zeilen: list[dict[str, str]]


@dataclass(frozen=True)
class Fall:
    """Ein Golden File mit seinen CSV-Dateien."""

    pfad: Path
    id: str
    sorte: str
    daten: dict[str, object]
    kennungen: list[str]
    rechenweg: Csv | None
    anrechnung: Csv | None
    erlass: Csv | None = None
    festschreibung: Csv | None = None


def alle_faelle() -> list[Path]:
    """Alle YAML-Dateien des Moduls Verbindlichkeiten, ``verbindlichkeiten/<sorte>/``. Die anderen
    Module haben ihr eigenes Format und ihren eigenen Test."""
    return sorted(GOLDEN.glob("verbindlichkeiten/*/*.yaml"))


def kennungen(arten: list[str]) -> list[str]:
    """Kennungen der Bestandteile für die CSV-Dateien (Kap. 12, Spalte ``bestandteil``).

    Das erste Vorkommen einer Art trägt keine Nummer, jedes weitere eine laufende Nummer in der
    Reihenfolge der YAML-Datei: ``kosten_vollstreckung``, ``kosten_vollstreckung_2``.
    """
    gezaehlt: dict[str, int] = {}
    ergebnis: list[str] = []
    for art in arten:
        gezaehlt[art] = gezaehlt.get(art, 0) + 1
        ergebnis.append(art if gezaehlt[art] == 1 else f"{art}_{gezaehlt[art]}")
    return ergebnis


def lies_fall(pfad: Path) -> Fall:
    """Golden File lesen und sein Format prüfen.

    Raises:
        FormatError: mit Datei und Ort des ersten Verstoßes.
    """
    try:
        roh: object = yaml.safe_load(pfad.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as fehler:
        raise FormatError(f"{pfad.name}: nicht lesbar: {fehler}") from None
    ort = pfad.name
    daten = _zuordnung(
        roh,
        ort,
        pflicht={
            "id",
            "sorte",
            "erwartungswerte",
            "akte",
            "bestandteile",
            "erwartung",
            "toleranz",
        },
        erlaubt={
            "beschreibung",
            "dateien",
            "zahlungen",
            "abweichungen",
            "ereignisse",
            "festschreibungen",
        },
    )
    fall_id = _text(daten["id"], f"{ort}, id")
    sorte = _text(daten["sorte"], f"{ort}, sorte")
    if sorte not in SORTEN:
        raise FormatError(f"{ort}, sorte: real oder konstruiert erwartet.")
    if pfad.parent.name != sorte:
        raise FormatError(f"{ort}: liegt im Ordner {pfad.parent.name}/, sorte ist {sorte}.")
    if not re.fullmatch(rf"{SORTEN[sorte]}-[0-9]{{4}}", fall_id):
        raise FormatError(f"{ort}, id: {SORTEN[sorte]}-nnnn erwartet.")
    if pfad.stem != fall_id:
        raise FormatError(f"{ort}: Dateiname muss der id entsprechen.")
    if "beschreibung" in daten:
        _text(daten["beschreibung"], f"{ort}, beschreibung")

    _pruefe_erwartungswerte(daten["erwartungswerte"], sorte, f"{ort}, erwartungswerte")
    _pruefe_akte(daten["akte"], f"{ort}, akte")
    arten = _pruefe_bestandteile(daten["bestandteile"], f"{ort}, bestandteile")
    zahlungen = _pruefe_zahlungen(daten.get("zahlungen", []), f"{ort}, zahlungen")
    kennung = kennungen(arten)
    ereignisse = _pruefe_ereignisse(daten.get("ereignisse", []), kennung, f"{ort}, ereignisse")
    erlasse = [
        (e.datum, str(e.umfang))
        for e in ereignisse
        if e.typ is Ereignistyp.ERLASS and e.datum is not None
    ]
    stichtage = _pruefe_festschreibungen(
        daten.get("festschreibungen", []), f"{ort}, festschreibungen"
    )
    _pruefe_erwartung(daten["erwartung"], f"{ort}, erwartung")
    _betrag(daten["toleranz"], f"{ort}, toleranz")

    namen = _pruefe_dateien(
        daten.get("dateien"),
        pfad,
        fall_id,
        sorte,
        ort,
        zahlungen=bool(zahlungen),
        erlasse=bool(erlasse),
        festschreibungen=bool(stichtage),
    )
    real = sorte == "real"
    rechenweg = anrechnung = erlass = festschreibung = None
    if "rechenweg" in namen:
        rechenweg = _lies_csv(pfad.parent / namen["rechenweg"], KOPF_RECHENWEG)
        _pruefe_rechenweg(rechenweg, kennung, real)
    if "anrechnung" in namen:
        anrechnung = _lies_csv(pfad.parent / namen["anrechnung"], KOPF_ANRECHNUNG)
        _pruefe_anrechnung(anrechnung, kennung, zahlungen, real)
    if "erlass" in namen:
        erlass = _lies_csv(pfad.parent / namen["erlass"], KOPF_ERLASS)
        _pruefe_erlass(erlass, kennung, erlasse, real)
    if "festschreibung" in namen:
        festschreibung = _lies_csv(pfad.parent / namen["festschreibung"], KOPF_FESTSCHREIBUNG)
        _pruefe_festschreibung(festschreibung, kennung, stichtage, real)
    fall = Fall(pfad, fall_id, sorte, daten, kennung, rechenweg, anrechnung, erlass, festschreibung)

    if "abweichungen" in daten:
        if sorte != "real":
            raise FormatError(f"{ort}, abweichungen: nur bei realen Fällen.")
        _pruefe_abweichungen(daten["abweichungen"], fall, f"{ort}, abweichungen")
    return fall


# --- YAML ----------------------------------------------------------------------------------


def _pruefe_erwartungswerte(wert: object, sorte: str, ort: str) -> None:
    if sorte == "real":
        felder = _zuordnung(
            wert, ort, pflicht={"quelle", "stand", "freigegeben_von", "freigegeben_am"}
        )
        if felder["quelle"] != "aufstellung":
            raise FormatError(f"{ort}, quelle: bei realen Fällen aufstellung.")
        _datum(felder["stand"], f"{ort}, stand")
        _text(felder["freigegeben_von"], f"{ort}, freigegeben_von")
        _datum(felder["freigegeben_am"], f"{ort}, freigegeben_am")
        return
    felder = _zuordnung(wert, ort, pflicht={"quelle", "berechnet_am", "verfahren"})
    if felder["quelle"] != "berechnung":
        raise FormatError(f"{ort}, quelle: bei konstruierten Fällen berechnung.")
    _datum(felder["berechnet_am"], f"{ort}, berechnet_am")
    verfahren = _liste(felder["verfahren"], f"{ort}, verfahren")
    if len(verfahren) != 2:
        raise FormatError(f"{ort}, verfahren: genau zwei Rechenwege erwartet.")
    arten: set[str] = set()
    for nummer, eintrag in enumerate(verfahren, 1):
        e = _zuordnung(eintrag, f"{ort}, verfahren {nummer}", pflicht={"art"}, erlaubt={"beleg"})
        arten.add(_text(e["art"], f"{ort}, verfahren {nummer}, art"))
        if "beleg" in e:
            _text(e["beleg"], f"{ort}, verfahren {nummer}, beleg")
    if len(arten) != 2:
        raise FormatError(f"{ort}, verfahren: die beiden Rechenwege brauchen verschiedene art.")


def _pruefe_akte(wert: object, ort: str) -> None:
    felder = _zuordnung(
        wert,
        ort,
        pflicht={
            "titelart",
            "verbraucherdarlehen",
            "anrechnung",
            "tageszaehlung",
            "zinsbeginn",
            "zahltag",
            "teilung",
            "teilungstage",
        },
        erlaubt={"eroeffnet_am"},
    )
    _text(felder["titelart"], f"{ort}, titelart")
    if "eroeffnet_am" in felder:
        _datum(felder["eroeffnet_am"], f"{ort}, eroeffnet_am")
    if not isinstance(felder["verbraucherdarlehen"], bool):
        raise FormatError(f"{ort}, verbraucherdarlehen: true oder false erwartet.")
    for feld, werte in (
        ("anrechnung", ANRECHNUNGSREGELN),
        ("tageszaehlung", TAGESZAEHLUNGEN),
        ("zinsbeginn", ZINSBEGINNE),
        ("zahltag", ZAHLTAGE),
        ("teilung", TEILUNGEN),
    ):
        _wahl(felder[feld], werte, f"{ort}, {feld}")
    tage = felder["teilungstage"]
    if not isinstance(tage, list):
        raise FormatError(f"{ort}, teilungstage: Liste erwartet.")
    for nummer, tag in enumerate(cast("list[object]", tage), 1):
        _datum(tag, f"{ort}, teilungstage {nummer}")


def _pruefe_bestandteile(wert: object, ort: str) -> list[str]:
    arten: list[str] = []
    for nummer, eintrag in enumerate(_liste(wert, ort), 1):
        o = f"{ort} {nummer}"
        felder = _zuordnung(
            eintrag,
            o,
            pflicht={"art", "betrag", "zinsregel"},
            erlaubt={"entstanden_am", "faellig_am"},
        )
        arten.append(_wahl(felder["art"], BESTANDTEILARTEN, f"{o}, art"))
        _betrag(felder["betrag"], f"{o}, betrag")
        for feld in ("entstanden_am", "faellig_am"):
            if feld in felder:
                _datum(felder[feld], f"{o}, {feld}")
        regel = _zuordnung(
            felder["zinsregel"],
            f"{o}, zinsregel",
            pflicht={"typ"},
            erlaubt={"ab", "bis", "aufschlag", "satz"},
        )
        _wahl(regel["typ"], ZINSREGELTYPEN, f"{o}, zinsregel, typ")
        for feld in ("ab", "bis"):
            if feld in regel:
                _datum(regel[feld], f"{o}, zinsregel, {feld}")
        for feld in ("aufschlag", "satz"):
            if feld in regel:
                _satz(regel[feld], f"{o}, zinsregel, {feld}")
    return arten


def _pruefe_zahlungen(wert: object, ort: str) -> list[tuple[date, str]]:
    if wert == []:
        return []
    zahlungen: list[tuple[date, str]] = []
    for nummer, eintrag in enumerate(_liste(wert, ort), 1):
        felder = _zuordnung(eintrag, f"{ort} {nummer}", pflicht={"datum", "betrag"})
        zahlungen.append(
            (
                _datum(felder["datum"], f"{ort} {nummer}, datum"),
                _betrag(felder["betrag"], f"{ort} {nummer}, betrag"),
            )
        )
    return zahlungen


def _pruefe_ereignisse(wert: object, kennungen: list[str], ort: str) -> list[Ereignis]:
    """Ereignisse mit Typ, Datum und den Angaben ihres Typs (Kap. 4.5, 12); nach Datum geordnet.

    Gültig ist, was auch die Akte annähme; Bestandteile eines Erlasses stehen mit ihrer Kennung.
    """
    if wert == []:
        return []
    ereignisse: list[Ereignis] = []
    vorige: date | None = None
    for nummer, eintrag in enumerate(_liste(wert, ort), 1):
        o = f"{ort} {nummer}"
        felder = _zuordnung(eintrag, o, pflicht={"typ", "datum"}, erlaubt=EREIGNISANGABEN)
        typ = _wahl(felder["typ"], EREIGNISTYPEN, f"{o}, typ")
        datum = _datum(felder["datum"], f"{o}, datum")
        if vorige is not None and datum < vorige:
            raise FormatError(f"{o}: Ereignisse nach Datum ordnen.")
        vorige = datum
        for feld in ("gueltig_bis", "zahlbar_bis"):
            if feld in felder:
                _datum(felder[feld], f"{o}, {feld}")
        for feld in ("betrag", "rate"):
            if feld in felder:
                _betrag(felder[feld], f"{o}, {feld}")
        for feld in ("von", "umfang"):
            if feld in felder:
                _text(felder[feld], f"{o}, {feld}")
        bestandteile: list[str] = []
        if "bestandteile" in felder:
            for stelle, kennung in enumerate(_liste(felder["bestandteile"], o), 1):
                if _text(kennung, f"{o}, bestandteile {stelle}") not in kennungen:
                    raise FormatError(f"{o}, bestandteile {stelle}: unbekannte Kennung.")
                bestandteile.append(str(kennung))
        try:
            ereignisse.append(_ereignis(typ, datum, felder, tuple(bestandteile)))
        except (EingabeUngueltigError, ValueError) as fehler:
            raise FormatError(f"{o}: {fehler}") from None
    return ereignisse


def _ereignis(
    typ: str, datum: date, felder: dict[str, object], bestandteile: tuple[str, ...]
) -> Ereignis:
    """Ereignis der Domäne aus den Angaben einer YAML-Datei; prüft sie wie die Akte."""
    art = Ereignistyp(typ)
    roh_umfang = felder.get("umfang")
    umfang: Bestreitensumfang | Erlassumfang | None = None
    if roh_umfang is not None:
        bestritten = art is Ereignistyp.FORDERUNG_BESTRITTEN
        umfang = (Bestreitensumfang if bestritten else Erlassumfang)(str(roh_umfang))
    von = felder.get("von")
    return Ereignis(
        art,
        datum,
        von=Vergleichspartei(str(von)) if von is not None else None,
        betrag=betrag(felder["betrag"]) if "betrag" in felder else None,
        rate=betrag(felder["rate"]) if "rate" in felder else None,
        gueltig_bis=cast("date | None", felder.get("gueltig_bis")),
        zahlbar_bis=cast("date | None", felder.get("zahlbar_bis")),
        umfang=umfang,
        bestandteile=bestandteile,
    )


def _pruefe_festschreibungen(wert: object, ort: str) -> list[date]:
    """Festschreibungen mit Stichtag und Tag der Erfassung (Kap. 5.2 Schritt 7, Kap. 12).

    Jeder Stichtag liegt nach dem vorigen und höchstens auf dem Vortag der Erfassung.
    """
    if wert == []:
        return []
    stichtage: list[date] = []
    for nummer, eintrag in enumerate(_liste(wert, ort), 1):
        o = f"{ort} {nummer}"
        felder = _zuordnung(eintrag, o, pflicht={"stichtag", "erfasst_am"})
        stichtag = _datum(felder["stichtag"], f"{o}, stichtag")
        erfasst = _datum(felder["erfasst_am"], f"{o}, erfasst_am")
        if stichtag >= erfasst:
            raise FormatError(f"{o}: stichtag höchstens am Vortag von erfasst_am.")
        if stichtage and stichtag <= stichtage[-1]:
            raise FormatError(f"{o}: stichtag nach dem der vorigen Festschreibung erwartet.")
        stichtage.append(stichtag)
    return stichtage


def _pruefe_erwartung(wert: object, ort: str) -> None:
    felder = _zuordnung(
        wert,
        ort,
        pflicht={"stichtag", "hauptforderung", "zinsen", "kosten", "gesamt"},
        erlaubt={"ausgleichstag", "status", "merkmale"},
    )
    _datum(felder["stichtag"], f"{ort}, stichtag")
    for feld in ("hauptforderung", "zinsen", "kosten", "gesamt"):
        _betrag(felder[feld], f"{ort}, {feld}")
    if "ausgleichstag" in felder:
        _datum(felder["ausgleichstag"], f"{ort}, ausgleichstag")
    if "status" in felder:
        _wahl(felder["status"], {s.value for s in Status}, f"{ort}, status")
    if "merkmale" in felder:
        merkmale = felder["merkmale"]
        if not isinstance(merkmale, list):
            raise FormatError(f"{ort}, merkmale: Liste erwartet.")
        for nummer, merkmal in enumerate(cast("list[object]", merkmale), 1):
            _wahl(merkmal, {m.value for m in Merkmal}, f"{ort}, merkmale {nummer}")


def _pruefe_dateien(
    wert: object,
    pfad: Path,
    fall_id: str,
    sorte: str,
    ort: str,
    *,
    zahlungen: bool,
    erlasse: bool,
    festschreibungen: bool,
) -> dict[str, str]:
    namen: dict[str, str] = {}
    if wert is not None:
        felder = _zuordnung(
            wert,
            f"{ort}, dateien",
            pflicht=set(),
            erlaubt={"rechenweg", "anrechnung", "erlass", "festschreibung"},
        )
        for art, name in felder.items():
            if name != f"{fall_id}.{art}.csv":
                raise FormatError(f"{ort}, dateien, {art}: {fall_id}.{art}.csv erwartet.")
            if not (pfad.parent / f"{fall_id}.{art}.csv").is_file():
                raise FormatError(f"{ort}, dateien, {art}: Datei fehlt.")
            namen[art] = f"{fall_id}.{art}.csv"
    for datei in pfad.parent.glob(f"{fall_id}.*.csv"):
        if datei.name not in namen.values():
            raise FormatError(f"{ort}: {datei.name} liegt daneben, steht aber nicht unter dateien.")
    if sorte == "konstruiert":
        if "rechenweg" not in namen:
            raise FormatError(f"{ort}, dateien: rechenweg ist bei konstruierten Fällen Pflicht.")
        for art, pflichtig, wofuer in (
            ("anrechnung", zahlungen, "Zahlungen"),
            ("erlass", erlasse, "Erlass"),
            ("festschreibung", festschreibungen, "Festschreibung"),
        ):
            if pflichtig and art not in namen:
                raise FormatError(
                    f"{ort}, dateien: {art} ist bei konstruierten Fällen mit {wofuer} Pflicht."
                )
    return namen


def _pruefe_abweichungen(wert: object, fall: Fall, ort: str) -> None:
    """Am Ort jeder Abweichung steht der erwartete Wert (Kap. 12).

    Erlaubte Orte sind die Positionen des Abgleichs (Kap. 5.3): ``erwartung.<summe>``,
    ``bestandteile.<n>.betrag`` eines Kostenbestandteils (n ab 1) und jeder Wert der CSV-Dateien.
    Der Wert laut Aufstellung unterscheidet sich vom erwarteten; jeder Ort steht nur einmal.
    """
    gesehen: set[Ort] = set()
    for nummer, eintrag in enumerate(_liste(wert, ort), 1):
        o = f"{ort} {nummer}"
        felder = _zuordnung(eintrag, o, pflicht={"ort", "laut_aufstellung", "erwartet", "grund"})
        laut = _text(felder["laut_aufstellung"], f"{o}, laut_aufstellung")
        erwartet = _text(felder["erwartet"], f"{o}, erwartet")
        _text(felder["grund"], f"{o}, grund")
        if laut == erwartet:
            raise FormatError(f"{o}: laut_aufstellung und erwartet sind gleich.")
        stelle = _zuordnung(
            felder["ort"], f"{o}, ort", pflicht=set(), erlaubt={"feld", "datei", "zeile", "spalte"}
        )
        schluessel = _ort(stelle, o)
        if schluessel in gesehen:
            raise FormatError(f"{o}, ort: steht schon in einem anderen Eintrag.")
        gesehen.add(schluessel)
        if schluessel[0] == "feld":
            pfad = str(schluessel[1])
            if not _abgleichbares_feld(fall, pfad):
                raise FormatError(
                    f"{o}, ort: Feld {pfad} ist keine Position des Abgleichs (erwartung.<summe> "
                    "oder bestandteile.<n>.betrag eines Kostenbestandteils)."
                )
            istwert = _feldwert(fall.daten, pfad, o)
        else:
            istwert = _csvwert(fall, stelle, o)
        if istwert != erwartet:
            raise FormatError(f"{o}: am Ort steht nicht der erwartete Wert.")


Ort = tuple[str | int, ...]


def _ort(stelle: dict[str, object], o: str) -> Ort:
    if set(stelle) == {"feld"}:
        return ("feld", _text(stelle["feld"], f"{o}, ort, feld"))
    if set(stelle) == {"datei", "zeile", "spalte"}:
        zeile = stelle["zeile"]
        if not isinstance(zeile, int) or isinstance(zeile, bool):
            raise FormatError(f"{o}, ort, zeile: ganze Zahl erwartet.")
        return ("datei", str(stelle["datei"]), zeile, str(stelle["spalte"]))
    raise FormatError(f"{o}, ort: feld oder datei, zeile und spalte erwartet.")


def _abgleichbares_feld(fall: Fall, pfad: str) -> bool:
    if pfad in {f"erwartung.{summe}" for summe in SUMMEN}:
        return True
    teile = pfad.split(".")
    if len(teile) != 3 or teile[0] != "bestandteile" or teile[2] != "betrag":
        return False
    if not teile[1].isdigit() or not 1 <= int(teile[1]) <= len(fall.kennungen):
        return False
    art = cast("list[dict[str, object]]", fall.daten["bestandteile"])[int(teile[1]) - 1]["art"]
    return str(art).startswith("kosten_")


def abweichungen(fall: Fall) -> dict[Ort, str]:
    """Orte und Werte laut Aufstellung aus dem Block ``abweichungen`` eines geprüften Falls."""
    eintraege = cast("list[dict[str, object]]", fall.daten.get("abweichungen") or [])
    return {
        _ort(cast("dict[str, object]", e["ort"]), fall.id): str(e["laut_aufstellung"])
        for e in eintraege
    }


def _feldwert(daten: dict[str, object], pfad: str, ort: str) -> str:
    """Wert eines Felds; Listen werden ab 1 gezählt (``bestandteile.2.betrag``)."""
    wert: object = daten
    for teil in pfad.split("."):
        if isinstance(wert, list) and teil.isdigit():
            liste = cast("list[object]", wert)
            if not 1 <= int(teil) <= len(liste):
                raise FormatError(f"{ort}, ort: Feld {pfad} gibt es nicht.")
            wert = liste[int(teil) - 1]
            continue
        if not isinstance(wert, dict) or teil not in wert:
            raise FormatError(f"{ort}, ort: Feld {pfad} gibt es nicht.")
        wert = cast("dict[object, object]", wert)[teil]
    if not isinstance(wert, str):
        raise FormatError(f"{ort}, ort: Feld {pfad} ist kein Text.")
    return wert


def _csvwert(fall: Fall, stelle: dict[str, object], ort: str) -> str:
    dateien = {
        c.name: c
        for c in (fall.rechenweg, fall.anrechnung, fall.erlass, fall.festschreibung)
        if c is not None
    }
    datei = dateien.get(str(stelle["datei"]))
    zeile = stelle["zeile"]
    if datei is None or not isinstance(zeile, int) or not 2 <= zeile <= len(datei.zeilen) + 1:
        raise FormatError(f"{ort}, ort: Datei oder Zeile gibt es nicht.")
    werte = datei.zeilen[zeile - 2]
    spalte = str(stelle["spalte"])
    if spalte not in werte:
        raise FormatError(f"{ort}, ort: Spalte gibt es nicht.")
    return werte[spalte]


# --- CSV -----------------------------------------------------------------------------------


def _lies_csv(pfad: Path, kopf: list[str]) -> Csv:
    """UTF-8 ohne BOM, LF, Komma, eine Kopfzeile, Anführungszeichen nach RFC 4180 (Kap. 12)."""
    roh = pfad.read_bytes()
    if roh.startswith(b"\xef\xbb\xbf"):
        raise FormatError(f"{pfad.name}: UTF-8 ohne BOM erwartet.")
    if b"\r" in roh:
        raise FormatError(f"{pfad.name}: Zeilenende LF erwartet.")
    if not roh.endswith(b"\n"):
        raise FormatError(f"{pfad.name}: letzte Zeile ohne Zeilenende.")
    try:
        text = roh.decode("utf-8")
    except UnicodeDecodeError:
        raise FormatError(f"{pfad.name}: UTF-8 erwartet.") from None
    zeilen = list(csv.reader(text.splitlines(), strict=True))
    if not zeilen or zeilen[0] != kopf:
        raise FormatError(f"{pfad.name}, Zeile 1: Kopfzeile {','.join(kopf)} erwartet.")
    daten: list[dict[str, str]] = []
    for nummer, zeile in enumerate(zeilen[1:], 2):
        if len(zeile) != len(kopf):
            raise FormatError(f"{pfad.name}, Zeile {nummer}: {len(kopf)} Spalten erwartet.")
        daten.append(dict(zip(kopf, zeile, strict=True)))
    return Csv(pfad.name, daten)


def _pruefe_rechenweg(datei: Csv, kennungen: list[str], real: bool) -> None:
    """Spalten des Rechenwegs; bei realen Fällen darf jeder Wert leer sein (Kap. 12)."""
    vorige: tuple[int, date] | None = None
    for nummer, z in enumerate(datei.zeilen, 2):
        o = f"{datei.name}, Zeile {nummer}"
        z = {s: w for s, w in z.items() if w or not real}
        if "bestandteil" in z and z["bestandteil"] not in kennungen:
            raise FormatError(f"{o}, bestandteil: unbekannte Kennung.")
        von = _csv_datum(z["von"], f"{o}, von") if "von" in z else None
        bis = _csv_datum(z["bis"], f"{o}, bis") if "bis" in z else None
        if von is not None and bis is not None and bis < von:
            raise FormatError(f"{o}: bis liegt vor von.")
        if "grund" in z:
            _pruefe_grund(z["grund"], f"{o}, grund")
        for spalte in ("tage", "tagesbasis"):
            if spalte in z and not _GANZ.fullmatch(z[spalte]):
                raise FormatError(f"{o}, {spalte}: ganze Zahl erwartet.")
        for spalte, muster in (
            ("basis", _BETRAG),
            ("satz", _SATZ),
            ("zins_ungerundet", _UNGERUNDET),
            ("zins_gerundet", _BETRAG),
        ):
            if spalte in z:
                _csv_muster(z[spalte], muster, f"{o}, {spalte}")
        if z.get("basiszins"):
            _csv_muster(z["basiszins"], _SATZ, f"{o}, basiszins")
        if "bestandteil" not in z or von is None:
            continue
        position = (kennungen.index(z["bestandteil"]), von)
        if vorige is not None and position <= vorige:
            raise FormatError(
                f"{o}: Reihenfolge je Bestandteil wie in der YAML-Datei, darin nach von."
            )
        vorige = position


def _pruefe_grund(wert: str, ort: str) -> None:
    if wert == "zinsbeginn":
        return
    teile = wert.split("+")
    if not teile or any(t not in GRUENDE for t in teile):
        raise FormatError(f"{ort}: zinsbeginn allein oder {'+'.join(GRUENDE)} erwartet.")
    if teile != sorted(set(teile), key=GRUENDE.index):
        raise FormatError(f"{ort}: Gründe in der Reihenfolge {'+'.join(GRUENDE)}, ohne Doppelte.")


def _pruefe_anrechnung(
    datei: Csv, kennungen: list[str], zahlungen: list[tuple[date, str]], real: bool
) -> None:
    """Spalten der Anrechnung; bei realen Fällen darf jeder Wert leer sein (Kap. 12)."""
    vorige: date | None = None
    for nummer, z in enumerate(datei.zeilen, 2):
        o = f"{datei.name}, Zeile {nummer}"
        ueberzahlung = z["gruppe"] == "ueberzahlung"
        if ueberzahlung and (z["bestandteil"] or z["offen_danach"]):
            raise FormatError(f"{o}: bei ueberzahlung bleiben bestandteil und offen_danach leer.")
        z = {s: w for s, w in z.items() if w or not (real or ueberzahlung)}
        zahlung = _csv_datum(z["zahlung"], f"{o}, zahlung") if "zahlung" in z else None
        if "betrag" in z:
            _csv_muster(z["betrag"], _BETRAG, f"{o}, betrag")
            if zahlung is not None and (zahlung, z["betrag"]) not in zahlungen:
                raise FormatError(f"{o}: Zahlung steht nicht unter zahlungen.")
        if zahlung is not None:
            if vorige is not None and zahlung < vorige:
                raise FormatError(f"{o}: Zeilen nach der Wertstellung der Zahlung ordnen.")
            vorige = zahlung
        if "gruppe" in z and z["gruppe"] not in GRUPPEN:
            raise FormatError(f"{o}, gruppe: {', '.join(sorted(GRUPPEN))} erwartet.")
        if "angerechnet" in z:
            _csv_muster(z["angerechnet"], _BETRAG, f"{o}, angerechnet")
        if ueberzahlung:
            continue
        if "bestandteil" in z and z["bestandteil"] not in kennungen:
            raise FormatError(f"{o}, bestandteil: unbekannte Kennung.")
        if "offen_danach" in z:
            _csv_muster(z["offen_danach"], _BETRAG, f"{o}, offen_danach")


def _pruefe_erlass(
    datei: Csv, kennungen: list[str], erlasse: list[tuple[date, str]], real: bool
) -> None:
    """Spalten des Erlasses (Kap. 12); bei realen Fällen darf jeder Wert leer sein."""
    vorige: date | None = None
    for nummer, z in enumerate(datei.zeilen, 2):
        o = f"{datei.name}, Zeile {nummer}"
        z = {s: w for s, w in z.items() if w or not real}
        tag = _csv_datum(z["erlass"], f"{o}, erlass") if "erlass" in z else None
        if "umfang" in z and z["umfang"] not in {u.value for u in Erlassumfang}:
            raise FormatError(f"{o}, umfang: rest oder betrag erwartet.")
        if tag is not None:
            umfaenge = {u for d, u in erlasse if d == tag}
            if not umfaenge or ("umfang" in z and z["umfang"] not in umfaenge):
                raise FormatError(f"{o}: Erlass steht nicht unter ereignisse.")
            if vorige is not None and tag < vorige:
                raise FormatError(f"{o}: Zeilen nach dem Tag des Erlasses ordnen.")
            vorige = tag
        if "bestandteil" in z and z["bestandteil"] not in kennungen:
            raise FormatError(f"{o}, bestandteil: unbekannte Kennung.")
        if "gruppe" in z and z["gruppe"] not in GRUPPEN - {"ueberzahlung"}:
            raise FormatError(f"{o}, gruppe: hauptforderung, kosten oder zinsen erwartet.")
        for spalte in ("erlassen", "offen_danach"):
            if spalte in z:
                _csv_muster(z[spalte], _BETRAG, f"{o}, {spalte}")


def _pruefe_festschreibung(
    datei: Csv, kennungen: list[str], stichtage: list[date], real: bool
) -> None:
    """Spalten und Reihenfolge der Buchungen der Festschreibungen (Kap. 12).

    Je Stichtag, Art und ``korrigiert`` ist die Summe null; Konten mit 0,00 € stehen nicht
    darin. Bei realen Fällen darf jeder Wert leer sein; dann prüft das Format nur, was da ist.
    """
    summen: dict[tuple[str, str, str], Decimal] = {}
    vorige: tuple[object, ...] | None = None
    for nummer, z in enumerate(datei.zeilen, 2):
        o = f"{datei.name}, Zeile {nummer}"
        voll = all(z.values()) or not real
        werte = {s: w for s, w in z.items() if w or not real}
        stichtag = korrigiert = None
        if "stichtag" in werte:
            stichtag = _csv_datum(werte["stichtag"], f"{o}, stichtag")
            if stichtag not in stichtage:
                raise FormatError(f"{o}, stichtag: steht nicht unter festschreibungen.")
        if "art" in werte and werte["art"] not in BUCHUNGSARTEN:
            raise FormatError(f"{o}, art: {', '.join(BUCHUNGSARTEN)} erwartet.")
        if werte.get("korrigiert"):
            korrigiert = _csv_datum(werte["korrigiert"], f"{o}, korrigiert")
            if korrigiert not in stichtage or (stichtag is not None and korrigiert >= stichtag):
                raise FormatError(f"{o}, korrigiert: Stichtag einer früheren Festschreibung.")
        rang = _kontorang(werte["konto"], kennungen, o) if "konto" in werte else None
        if "betrag" in werte:
            _csv_muster(werte["betrag"], _BETRAG, f"{o}, betrag")
            if Decimal(werte["betrag"]) == 0:
                raise FormatError(f"{o}, betrag: Konten mit 0.00 stehen nicht darin.")
        if not voll or stichtag is None or rang is None:
            continue
        art = BUCHUNGSARTEN.index(z["art"])
        position = (stichtag, art, korrigiert is not None, korrigiert or date.min, rang)
        if vorige is not None and position <= vorige:
            raise FormatError(
                f"{o}: Reihenfolge nach stichtag, art, korrigiert und Konto wie in Kap. 12."
            )
        vorige = position
        schluessel = (z["stichtag"], z["art"], z["korrigiert"])
        summen[schluessel] = summen.get(schluessel, Decimal(0)) + Decimal(z["betrag"])
    for (stichtag, art, korrigiert), summe in summen.items():
        if summe != 0:
            raise FormatError(
                f"{datei.name}: Summe für {stichtag}, {art}, korrigiert {korrigiert or '-'} "
                "ist nicht null."
            )


def _kontorang(konto: str, kennungen: list[str], ort: str) -> tuple[int, int]:
    """Stelle eines Kontos in der Reihenfolge aus Kap. 12: Bestandteile in ihrer Reihenfolge,
    Zinskonten direkt nach ihrem Bestandteil, dann ``zahlungen``, ``zinsaufwand``, ``erlass``."""
    if konto in GEGENKONTEN:
        return (len(kennungen), GEGENKONTEN.index(konto))
    kennung, _, zinsen = konto.partition(".")
    if kennung in kennungen:
        if not zinsen:
            return (kennungen.index(kennung), 0)
        if zinsen == "zinsen":
            return (kennungen.index(kennung), 1)
        treffer = re.fullmatch(r"zinsen_([2-9]|[1-9][0-9]+)", zinsen)
        if treffer:
            return (kennungen.index(kennung), int(treffer.group(1)))
    raise FormatError(f"{ort}, konto: unbekanntes Konto.")


# --- Grundtypen ------------------------------------------------------------------------------


def _zuordnung(
    wert: object, ort: str, pflicht: set[str], erlaubt: set[str] | None = None
) -> dict[str, object]:
    if not isinstance(wert, dict):
        raise FormatError(f"{ort}: Zuordnung erwartet.")
    felder = {str(k): v for k, v in cast("dict[object, object]", wert).items()}
    if fehlend := pflicht - felder.keys():
        raise FormatError(f"{ort}: Pflichtfeld fehlt: {', '.join(sorted(fehlend))}.")
    if unbekannt := felder.keys() - pflicht - (erlaubt or set()):
        raise FormatError(f"{ort}: unbekanntes Feld: {', '.join(sorted(unbekannt))}.")
    return felder


def _liste(wert: object, ort: str) -> list[object]:
    if not isinstance(wert, list) or not wert:
        raise FormatError(f"{ort}: nicht leere Liste erwartet.")
    return list(cast("list[object]", wert))


def _text(wert: object, ort: str) -> str:
    if not isinstance(wert, str) or not wert.strip():
        raise FormatError(f"{ort}: nicht leerer Text erwartet.")
    return wert


def _wahl(wert: object, werte: set[str], ort: str) -> str:
    if wert not in werte:
        raise FormatError(f"{ort}: einer von {', '.join(sorted(werte))} erwartet.")
    return str(wert)


def _datum(wert: object, ort: str) -> date:
    if isinstance(wert, datetime) or not isinstance(wert, date):
        raise FormatError(f"{ort}: Datum JJJJ-MM-TT ohne Anführungszeichen erwartet.")
    return wert


def _betrag(wert: object, ort: str) -> str:
    """Beträge stehen als Text mit zwei Nachkommastellen, nie als YAML-Zahl (CLAUDE.md, Geld)."""
    if not isinstance(wert, str) or not _BETRAG.fullmatch(wert):
        raise FormatError(f'{ort}: Betrag als Text wie "125.30" erwartet.')
    return wert


def _satz(wert: object, ort: str) -> Decimal:
    if not isinstance(wert, str) or not _SATZ.fullmatch(wert):
        raise FormatError(f'{ort}: Satz als Text wie "2.5" erwartet.')
    return Decimal(wert)


def _csv_datum(wert: str, ort: str) -> date:
    if not _DATUM.fullmatch(wert):
        raise FormatError(f"{ort}: Datum JJJJ-MM-TT erwartet.")
    try:
        return date.fromisoformat(wert)
    except ValueError:
        raise FormatError(f"{ort}: kein gültiges Datum.") from None


def _csv_muster(wert: str, muster: re.Pattern[str], ort: str) -> None:
    if not muster.fullmatch(wert):
        raise FormatError(f"{ort}: Format verletzt.")


# --- Eingaben für das Programm ------------------------------------------------------------


@dataclass(frozen=True)
class Eingaben:
    """Die Angaben eines Golden Files als Eingaben der Berechnung."""

    parameter: Aktenparameter
    bestandteile: list[Bestandteil]
    zahlungen: list[Zahlung]
    stichtag: date
    ereignisse: list[Ereignis]
    festschreibungen: list[date]


def eingaben(fall: Fall) -> Eingaben:
    """Akte, Bestandteile und Zahlungen eines geprüften Falls für ``berechne``."""
    akte = cast("dict[str, object]", fall.daten["akte"])
    parameter = Aktenparameter(
        anrechnung=Anrechnungsregel(str(akte["anrechnung"])),
        tageszaehlung=Tageszaehlung(str(akte["tageszaehlung"])),
        zinsbeginn=Zinsbeginn(str(akte["zinsbeginn"])),
        zahltag=Zahltag(str(akte["zahltag"])),
        teilung=Teilung(str(akte["teilung"])),
        teilungstage=frozenset(cast("list[date]", akte["teilungstage"])),
    )
    bestandteile: list[Bestandteil] = []
    roh_bestandteile = cast("list[dict[str, object]]", fall.daten["bestandteile"])
    for kennung, roh in zip(fall.kennungen, roh_bestandteile, strict=True):
        regel = cast("dict[str, object]", roh["zinsregel"])
        bestandteile.append(
            Bestandteil(
                kennung,
                Bestandteilart(str(roh["art"])),
                betrag(roh["betrag"]),
                (
                    Zinsregel(
                        Zinsregeltyp(str(regel["typ"])),
                        ab=cast("date | None", regel.get("ab")),
                        bis=cast("date | None", regel.get("bis")),
                        aufschlag=_dezimal_oder_nichts(regel.get("aufschlag")),
                        satz=_dezimal_oder_nichts(regel.get("satz")),
                    ),
                ),
                entstanden_am=cast("date | None", roh.get("entstanden_am")),
                faellig_am=cast("date | None", roh.get("faellig_am")),
            )
        )
    zahlungen = [
        Zahlung(cast("date", z["datum"]), betrag(z["betrag"]))
        for z in cast("list[dict[str, object]]", fall.daten.get("zahlungen") or [])
    ]
    erwartung = cast("dict[str, object]", fall.daten["erwartung"])
    ereignisse = _pruefe_ereignisse(fall.daten.get("ereignisse", []), fall.kennungen, fall.id)
    festschreibungen = _pruefe_festschreibungen(fall.daten.get("festschreibungen", []), fall.id)
    return Eingaben(
        parameter,
        bestandteile,
        zahlungen,
        cast("date", erwartung["stichtag"]),
        ereignisse,
        festschreibungen,
    )


def _dezimal_oder_nichts(wert: object) -> Decimal | None:
    return None if wert is None else Decimal(str(wert))
