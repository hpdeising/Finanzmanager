# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszugsvorlage „Revolut“ für Kontoauszüge: CSV in UTF-8 mit Komma und Dezimalpunkt oder
dieselbe Tabelle aus Excel (Fachkonzept Kap. 8; E-78, E-79).

Je Produkt und Währung ist jeder Kontostand der vorige plus Betrag minus Gebühr. Daran zeigen sich
die Reihenfolge der Zeilen und ob welche fehlen.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from itertools import groupby, pairwise
from typing import Final

from app.kern.geld import (
    EURO,
    SPEICHER_NACHKOMMASTELLEN,
    als_text,
    betrag,
    ist_waehrung,
    ohne_nullen,
)
from app.kern.import_ import (
    Dateiinhalt,
    Dateisalden,
    Fehlerzeile,
    ImportUngueltigError,
    Kontokennung,
    Schlusssaldo,
    Tabellenzeile,
    baue_merkmale,
    hat_ueberschriften,
    lies_merkmal,
    lies_vorlagentabelle,
    pruefe_spaltenzahl,
)
from app.kern.zeit import heute, zukunftsmeldung
from app.module.konten.auszug.datei import (
    HOECHSTENS_ZEILEN,
    Auslassungsgrund,
    Auszugsdatei,
    Dateizeile,
    Gegenkonto,
    Uebergangen,
)
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.konten import geprueft_betrag
from app.module.konten.umsaetze import Umsatzangaben

ART, PRODUKT, BEGINN, ABSCHLUSS, BESCHREIBUNG, BETRAG, GEBUEHR, WAEHRUNG, STATUS, STAND = KOPF = (
    "Art",
    "Produkt",
    "Datum des Beginns",
    "Datum des Abschlusses",
    "Beschreibung",
    "Betrag",
    "Gebühr",
    "Währung",
    "Status",
    "Kontostand",
)
NAME: Final = "revolut"
BANK: Final = "Revolut"
GIRO: Final = "Giro"
ERSPARTES: Final = "Erspartes"
ABGESCHLOSSEN: Final = "ABGESCHLOSSEN"
NICHT_ABGESCHLOSSEN: Final = {
    "STORNIERT": Auslassungsgrund.STORNIERT,
    "AUSSTEHEND": Auslassungsgrund.AUSSTEHEND,
}
UNBEKANNT_LAENGE: Final = 60

_ZEITPUNKT: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
_SCHREIBWEISE: Final = "%Y-%m-%d %H:%M:%S"
_ZAHL: Final = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,8})?")
# „von“ kann auch im Namen stehen; gemeint ist das letzte.
_TOPF: Final = re.compile(r"Um [A-Z]{3} (.*\S) von [A-Z]{3} einzustecken")
_VORSILBE: Final = r"(?:von|nach|auf|from|to)"
# Texte für eigene Konten, je mit Schlüssel und Name eines neuen Kontos; verglichen wird klein.
_UMTAUSCH: Final = re.compile(r"umgetauscht in ([a-z]{3})")
_PERSONAL: Final = re.compile(rf"{_VORSILBE} ([a-z]{{3}}) personal")
_ANLAGEN: Final = (
    (
        re.compile(rf"{_VORSILBE} ([a-z]{{3}}) geldmarktinvest"),
        "geldmarkt",
        "Geldmarkt",
        Kontotyp.GELDMARKTFONDS,
    ),
    (
        re.compile(rf"{_VORSILBE} flexible geldmarktfonds"),
        "geldmarktfonds",
        "Geldmarktfonds",
        Kontotyp.GELDMARKTFONDS,
    ),
    (re.compile(rf"{_VORSILBE} anlagekonto"), "anlagekonto", "Anlagekonto", Kontotyp.SPAREN),
    (re.compile(rf"{_VORSILBE} robo portfolio"), "robo", "Robo-Portfolio", Kontotyp.SPAREN),
)
UMTAUSCH: Final = "umtausch"
GELDMARKT: Final = ("geldmarkt", "geldmarktfonds")
"""Schlüssel der festen Texte, die einen Geldmarktfonds nennen (E-84)."""
WEITERES_KONTO: Final = "Weiteres Konto"
NAMENSVORSILBEN: Final = (
    "To",
    "From",
    "Überweisung an",
    "Überweisung von",
    "Zahlung an",
    "Zahlung von",
)
NULL: Final = Decimal(0)


@dataclass(frozen=True, slots=True)
class _Zeile:
    nummer: int
    konto: Kontokennung = field(repr=False)
    beginn: datetime
    abschluss: datetime
    beschreibung: str = field(repr=False)
    art: str = field(repr=False)
    betrag: Decimal = field(repr=False)
    gebuehr: Decimal = field(repr=False)
    stand: Decimal = field(repr=False)

    @property
    def netto(self) -> Decimal:
        return self.betrag - self.gebuehr

    @property
    def vorher(self) -> Decimal:
        return self.stand - self.netto

    @property
    def merkmal(self) -> tuple[str, ...]:
        return (
            self.konto.produkt or "",
            self.konto.waehrung or "",
            self.beginn.isoformat(sep=" "),
            self.abschluss.isoformat(sep=" "),
            self.art,
            self.beschreibung,
            *(als_text(ohne_nullen(w)) for w in (self.betrag, self.gebuehr, self.stand)),
        )


def _fehler(spalte: str, was: str) -> ImportUngueltigError:
    return ImportUngueltigError(f"Spalte „{spalte}“: {was}")


def _vorhanden(spalte: str, wert: str) -> str:
    if not wert:
        raise _fehler(spalte, "Hier fehlt etwas. Lade den Auszug neu herunter.")
    return wert


def _wert(zeile: Tabellenzeile, spalte: str) -> str:
    return _vorhanden(spalte, zeile.text(spalte))


def _zeitpunkt(zeile: Tabellenzeile, spalte: str) -> datetime:
    """Ohne Zeitzone, wie es da steht: Maßgeblich ist der genannte Tag."""
    text = _vorhanden(spalte, zeile.datum(spalte, _SCHREIBWEISE))
    try:
        if _ZEITPUNKT.fullmatch(text) is None:
            raise ValueError
        zeitpunkt = datetime.fromisoformat(text)
    except ValueError:
        raise _fehler(spalte, "Das ist kein Zeitpunkt, wie Revolut ihn schreibt.") from None
    if zeitpunkt.date() > heute():
        raise _fehler(spalte, zukunftsmeldung("Der Tag"))
    return zeitpunkt


def _zahl(zeile: Tabellenzeile, spalte: str, waehrung: str) -> Decimal:
    text = _vorhanden(spalte, zeile.zahl(spalte, stellen=SPEICHER_NACHKOMMASTELLEN))
    if _ZAHL.fullmatch(text) is None:
        raise _fehler(
            spalte,
            "Der Betrag ist nicht lesbar. Lade den Auszug neu herunter, ohne ihn in einem anderen"
            " Programm zu speichern.",
        )
    try:
        return geprueft_betrag(betrag(text), waehrung)
    except EingabeUngueltigError as grund:
        raise _fehler(spalte, str(grund)) from None


def _lies_zeile(zeile: Tabellenzeile) -> _Zeile:
    waehrung = _wert(zeile, WAEHRUNG)
    if not ist_waehrung(waehrung):
        raise _fehler(WAEHRUNG, "Diese Währung kennt das Programm nicht.")
    produkt = _wert(zeile, PRODUKT)
    beschreibung = " ".join(_wert(zeile, BESCHREIBUNG).split())
    return _Zeile(
        nummer=zeile.nummer,
        konto=Kontokennung(
            waehrung=waehrung,
            vorlage=NAME,
            produkt=produkt,
            topf=_topfname(beschreibung) if produkt == ERSPARTES else None,
        ),
        beginn=_zeitpunkt(zeile, BEGINN),
        abschluss=_zeitpunkt(zeile, ABSCHLUSS),
        beschreibung=beschreibung,
        art=_wert(zeile, ART),
        betrag=_zahl(zeile, BETRAG, waehrung),
        gebuehr=_zahl(zeile, GEBUEHR, waehrung),
        stand=_zahl(zeile, STAND, waehrung),
    )


def _topfname(text: str) -> str | None:
    treffer = _TOPF.fullmatch(" ".join(text.split()))
    return None if treffer is None else treffer[1]


def _gegenkonto(text: str, waehrung: str, art: Kontotyp) -> Gegenkonto | None:
    klein = " ".join(text.split()).casefold()
    if (treffer := _UMTAUSCH.fullmatch(klein)) is not None:
        genannt = treffer[1].upper()
        # Nennt der Text die eigene Währung, kam das Geld aus einer anderen, die nicht dasteht.
        return _unbekannt(UMTAUSCH) if genannt == waehrung else _giro(UMTAUSCH, genannt)
    if (treffer := _PERSONAL.fullmatch(klein)) is not None:
        genannt = treffer[1].upper()
        frueher = ("personal", genannt)
        # Auf dem Giro in dieser Währung nennt der Text nur das Konto des Umsatzes selbst. Nur von
        # einer Geldanlage aus ist es sicher ein anderes.
        if genannt == waehrung and art not in (Kontotyp.SPAREN, Kontotyp.GELDMARKTFONDS):
            return _unbekannt("personal", frueher)
        return _giro("giro", genannt, frueher)
    for muster, schluessel, name, anlageart in _ANLAGEN:
        if (treffer := muster.fullmatch(klein)) is not None:
            genannt = treffer[1].upper() if muster.groups else waehrung
            if ist_waehrung(genannt):
                return Gegenkonto(
                    schluessel,
                    genannt,
                    anlageart,
                    _kontoname(name, genannt),
                    waehrung_vermutet=not muster.groups,
                )
    return None


def _kontoname(produkt: str, waehrung: str) -> str:
    return " ".join((BANK, produkt, *(() if waehrung == EURO else (waehrung,))))


def _unbekannt(schluessel: str, frueher: tuple[str, str] | None = None) -> Gegenkonto:
    return Gegenkonto(schluessel, None, Kontotyp.GIRO, WEITERES_KONTO, frueher=frueher)


def _giro(
    schluessel: str, waehrung: str, frueher: tuple[str, str] | None = None
) -> Gegenkonto | None:
    if not ist_waehrung(waehrung):
        return None
    return Gegenkonto(
        schluessel,
        waehrung,
        Kontotyp.GIRO,
        _kontoname(GIRO, waehrung),
        Kontokennung(waehrung=waehrung, vorlage=NAME, produkt=GIRO),
        frueher=frueher,
    )


class Revolut:
    """Umsetzung von ``Kontovorlage``."""

    def passt(self, daten: Dateiinhalt) -> bool:
        return hat_ueberschriften(daten, KOPF)

    @property
    def bank(self) -> str:
        return BANK

    def kontoart(self, konto: Kontokennung) -> Kontotyp:
        return Kontotyp.SPAREN if konto.produkt == ERSPARTES else Kontotyp.GIRO

    def topfname(self, text: str) -> str | None:
        return _topfname(text)

    def gegenkonto(self, text: str, waehrung: str, art: Kontotyp) -> Gegenkonto | None:
        return _gegenkonto(text, waehrung, art)

    @property
    def namensvorsilben(self) -> tuple[str, ...]:
        return NAMENSVORSILBEN

    def beginn(self, merkmal: str) -> datetime | None:
        angaben = lies_merkmal(NAME, merkmal)
        return None if angaben is None else datetime.fromisoformat(angaben[2])

    def lies(self, daten: Dateiinhalt) -> Auszugsdatei:
        """Raises:
        ImportUngueltigError: wenn die Datei kein Auszug von Revolut ist.
        """
        tabelle = lies_vorlagentabelle(
            daten, kopf=KOPF, bank=BANK, zeilen_hoechstens=HOECHSTENS_ZEILEN
        )
        je_konto: dict[Kontokennung, list[_Zeile]] = defaultdict(list)
        fehler: list[Fehlerzeile] = []
        uebergangen: Counter[tuple[Auslassungsgrund, str | None]] = Counter()
        for zeile in tabelle:
            try:
                pruefe_spaltenzahl(zeile)
                if (grund := _uebergehe(zeile)) is not None:
                    uebergangen[grund] += 1
                    continue
                gelesen = _lies_zeile(zeile)
            except ImportUngueltigError as grund:
                fehler.append(Fehlerzeile(zeile.nummer, str(grund)))
                continue
            je_konto[gelesen.konto.ohne_topf].append(gelesen)
        return _baue(je_konto, fehler, uebergangen)


def _uebergehe(zeile: Tabellenzeile) -> tuple[Auslassungsgrund, str | None] | None:
    """Warum aus der Zeile kein Umsatz wird; Unbekanntes mit seinem Namen."""
    status, produkt = _wert(zeile, STATUS), _wert(zeile, PRODUKT)
    if status in NICHT_ABGESCHLOSSEN:
        return NICHT_ABGESCHLOSSEN[status], None
    if status != ABGESCHLOSSEN:
        return Auslassungsgrund.UNBEKANNTER_STATUS, status[:UNBEKANNT_LAENGE]
    if produkt not in (GIRO, ERSPARTES):
        return Auslassungsgrund.UNBEKANNTES_PRODUKT, produkt[:UNBEKANNT_LAENGE]
    return None


def _baue(
    je_konto: dict[Kontokennung, list[_Zeile]],
    fehler: list[Fehlerzeile],
    uebergangen: Counter[tuple[Auslassungsgrund, str | None]],
) -> Auszugsdatei:
    zeilen: list[Dateizeile] = []
    salden: dict[Kontokennung, Dateisalden] = {}
    luecken: list[int] = []
    for konto, liste in je_konto.items():
        geordnet, luecke = ordne(liste)
        if luecke is not None:
            luecken.append(luecke)
        salden[konto] = _salden(konto, geordnet, mit_verlauf=luecke is None)
        merkmale = baue_merkmale(NAME, (z.merkmal for z in geordnet))
        for platz, (zeile, merkmal) in enumerate(zip(geordnet, merkmale, strict=True)):
            if not zeile.netto:
                uebergangen[Auslassungsgrund.OHNE_BETRAG, None] += 1
                continue
            try:
                zeilen.append(_als_umsatz(zeile, merkmal, position=len(geordnet) - platz))
            except EingabeUngueltigError as grund:
                fehler.append(Fehlerzeile(zeile.nummer, str(grund)))
    return Auszugsdatei(
        format=Auszugsformat.REVOLUT,
        zeilen=tuple(zeilen),
        salden=salden,
        uebergangen=tuple(
            Uebergangen(grund, name, anzahl) for (grund, name), anzahl in uebergangen.items()
        ),
        fehler=tuple(sorted(fehler, key=lambda f: f.nummer)),
        luecken=tuple(sorted(luecken)),
    )


def _als_umsatz(zeile: _Zeile, merkmal: str, position: int) -> Dateizeile:
    return Dateizeile(
        nummer=zeile.nummer,
        position=position,
        konto=zeile.konto,
        angaben=Umsatzangaben(
            buchungstag=zeile.abschluss.date(),
            betrag=zeile.netto,
            gegenueber=zeile.beschreibung,
            verwendungszweck=zeile.art,
            begonnen_am=zeile.beginn.date(),
            gebuehr=zeile.gebuehr or None,
            merkmal=merkmal,
        ),
        beginn=zeile.beginn,
        abschluss=zeile.abschluss,
        topf_offen=zeile.konto.produkt == ERSPARTES and zeile.konto.topf is None,
        stand_vorher=zeile.vorher,
    )


# --- Reihenfolge und Kontostände ----------------------------------------------------------------


def ordne(zeilen: Sequence[_Zeile]) -> tuple[list[_Zeile], int | None]:
    """Zeitliche Reihenfolge der Zeilen eines Kontos und die Nummer der ersten, vor der die Kette
    der Kontostände reißt."""
    passende = [
        folge
        for folge in (list(zeilen), list(zeilen[::-1]))
        if all(a.stand == b.vorher for a, b in pairwise(folge))
    ]
    for folge in passende:
        if all(a.abschluss <= b.abschluss for a, b in pairwise(folge)):
            return folge, None
    if len(passende) == 1:
        return passende[0], None
    return _nach_abschluss(zeilen)


def _nach_abschluss(zeilen: Sequence[_Zeile]) -> tuple[list[_Zeile], int | None]:
    if zeilen[0].abschluss > zeilen[-1].abschluss:
        zeilen = zeilen[::-1]  # Neueste oben: Bei gleichem Zeitpunkt gilt die untere zuerst.
    ergebnis: list[_Zeile] = []
    luecke: int | None = None
    for _, gruppe in groupby(sorted(zeilen, key=lambda z: z.abschluss), key=lambda z: z.abschluss):
        gleichzeitige = list(gruppe)
        folge = _verkette(gleichzeitige, ergebnis[-1].stand if ergebnis else None)
        if folge is None:
            passt = {ergebnis[-1].stand} if ergebnis else {z.stand for z in gleichzeitige}
            erste = next((z for z in gleichzeitige if z.vorher not in passt), gleichzeitige[0])
            luecke = luecke or erste.nummer
            folge = _verkette(gleichzeitige, None) or gleichzeitige
        ergebnis += folge
    return ergebnis, luecke


def _verkette(zeilen: list[_Zeile], start: Decimal | None) -> list[_Zeile] | None:
    """Folge, in der jeder Kontostand auf den vorigen folgt, sonst ``None``.

    Jede Zeile führt von einem Kontostand zum nächsten; gesucht ist ein Weg über alle Zeilen
    (Eulerweg nach Hierholzer). Ohne ``start`` beginnt er, wo mehr Zeilen ab- als ankommen.
    """
    ab: dict[Decimal, list[_Zeile]] = defaultdict(list)
    ueberschuss: Counter[Decimal] = Counter()
    for z in reversed(zeilen):
        ab[z.vorher].append(z)
        ueberschuss[z.vorher] += 1
        ueberschuss[z.stand] -= 1
    if start is None:
        start = next((stand for stand, n in ueberschuss.items() if n > 0), zeilen[0].vorher)
    weg: list[_Zeile] = []
    stapel: list[tuple[Decimal, _Zeile | None]] = [(start, None)]
    while stapel:
        stand, gekommen = stapel[-1]
        if ab[stand]:
            naechste = ab[stand].pop()
            stapel.append((naechste.stand, naechste))
            continue
        stapel.pop()
        if gekommen is not None:
            weg.append(gekommen)
    weg.reverse()
    vollstaendig = len(weg) == len(zeilen) and all(a.stand == b.vorher for a, b in pairwise(weg))
    return weg if vollstaendig and weg[0].vorher == start else None


def _salden(konto: Kontokennung, zeilen: Sequence[_Zeile], *, mit_verlauf: bool) -> Dateisalden:
    """Der letzte Kontostand; mit Verlauf auch die Stände an jedem Tag, an dem danach nur noch
    Zeilen späterer Tage folgen."""
    letzter = Schlusssaldo(
        max(z.abschluss.date() for z in zeilen), zeilen[-1].stand, konto.waehrung, konto
    )
    if not mit_verlauf:
        return Dateisalden((letzter,), neueste_zuerst=False)
    frueheste: list[date] = []
    for z in reversed(zeilen):
        tag = z.abschluss.date()
        frueheste.append(min(tag, frueheste[-1]) if frueheste else tag)
    frueheste.reverse()
    staende: list[Schlusssaldo] = []
    spaetester = date.min
    for platz, z in enumerate(zeilen[:-1]):
        spaetester = max(spaetester, z.abschluss.date())
        if spaetester < frueheste[platz + 1]:
            staende.append(Schlusssaldo(spaetester, z.stand, konto.waehrung, konto))
    return Dateisalden((*staende, letzter), neueste_zuerst=False)


VORLAGE: Final = Revolut()
