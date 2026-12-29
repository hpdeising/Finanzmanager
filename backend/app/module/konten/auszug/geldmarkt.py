# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszugsvorlage „Revolut“ für Geldmarktfonds, „Flexible Cash Funds“ (Fachkonzept Kap. 8; E-84).

Je Datei ein Fonds, als CSV oder dieselbe Tabelle aus Excel. Einen Kontostand nennt sie nicht.
„Value, EUR“ einer fremden Währung und „FX Rate“ werden nicht verwendet, weil dort falsche Kurse
vorkommen.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Final, NamedTuple

from app.kern.geld import (
    EURO,
    SPEICHER_NACHKOMMASTELLEN,
    betrag,
    betrag_in,
    ist_waehrung,
    multipliziere,
    speicherbar,
)
from app.kern.import_ import (
    Dateiinhalt,
    Fehlerzeile,
    ImportUngueltigError,
    Kontokennung,
    Tabellenzeile,
    baue_merkmal,
    lies_merkmal,
    lies_vorlagentabelle,
    pruefe_schreibweise,
    pruefe_spaltenzahl,
    ueberschriften,
)
from app.kern.zeit import datum_text, heute, zukunftsmeldung
from app.module.konten.auszug.datei import (
    HOECHSTENS_ZEILEN,
    Auslassungsgrund,
    Auszugsdatei,
    Dateizeile,
    Einordnung,
    Gegenkonto,
    Uebergangen,
)
from app.module.konten.auszug.fondsereignis import (
    NULL,
    ZINSARTEN,
    Ereignis,
    Fondsart,
    Fondsauszug,
    wiederangelegt,
)
from app.module.konten.auszug.revolut import BANK, UNBEKANNT_LAENGE
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.umsaetze import Umsatzangaben

NAME: Final = "revolut_geldmarkt"
PRODUKT: Final = "Geldmarktfonds"
DATUM: Final = "Date"
TEXT: Final = "Description"
KURS: Final = "FX Rate"
PREIS: Final = "Price per share"
MENGE: Final = "Quantity of shares"
EINS: Final = Decimal(1)

_WERT: Final = re.compile(r"Value, ([A-Z]{3})")
_SCHREIBWEISE: Final = "%d.%m.%Y, %H:%M:%S"
_ZEITPUNKT: Final = re.compile(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}, [0-9]{2}:[0-9]{2}:[0-9]{2}")
# In der Excel-Datei fehlen die Anführungszeichen um das Datum.
_NACKTES_DATUM: Final = re.compile(rf"^({_ZEITPUNKT.pattern})(?=,)")
_DEUTSCH: Final = re.compile(r"-?(?:[0-9]{1,3}(?:\.[0-9]{3}){1,4}|[0-9]{1,15})(?:,[0-9]{1,8})?")
_MIT_PUNKT: Final = re.compile(r"[0-9]{1,15}(?:\.[0-9]{1,8})?")
_ISIN: Final = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
_ORDER: Final = re.compile(r"(BUY|SELL) ([A-Z]{3}) Class(?: \S+)? ([A-Z]{2}[A-Z0-9]{9}[0-9])")
_ORDERARTEN: Final = {"BUY": Fondsart.KAUF, "SELL": Fondsart.VERKAUF}
_ANFAENGE: Final = {
    "Return PAID": Fondsart.ERTRAG,
    "Return WITHDRAWN": Fondsart.AUSZAHLUNG,
    "Return Reinvested": Fondsart.WIEDERANLAGE,
    "Service Fee Charged": Fondsart.GEBUEHR,
}
_ZUGAENGE: Final = (Fondsart.KAUF, Fondsart.ERTRAG)
GEGENUEBER: Final = {
    Fondsart.KAUF: "Kauf von Anteilen",
    Fondsart.VERKAUF: "Verkauf von Anteilen",
    Fondsart.AUSZAHLUNG: "Auszahlung von Ertrag",
}
ZINSEN: Final = "Zinsen"


def _fehler(spalte: str, was: str) -> ImportUngueltigError:
    return ImportUngueltigError(f"Spalte „{spalte}“: {was}")


# --- Datei lesen --------------------------------------------------------------------------------


def _kopf(daten: Dateiinhalt) -> tuple[tuple[str, ...], str] | None:
    """Überschriften der Vorlage und die Währung des Fonds."""
    for gefunden in ueberschriften(daten):
        waehrungen = [t[1] for s in gefunden if (t := _WERT.fullmatch(s)) is not None]
        fremde = [w for w in waehrungen if w != EURO]
        if len(fremde) > 1 or not all(ist_waehrung(w) for w in waehrungen):
            continue
        waehrung = fremde[0] if fremde else EURO
        fremd = (f"Value, {waehrung}", KURS) if fremde else ()
        kopf = (DATUM, TEXT, f"Value, {EURO}", *fremd, PREIS, MENGE)
        if sorted(gefunden) == sorted(kopf):
            return kopf, waehrung
    return None


def _setze_anfuehrungszeichen(zeile: str) -> str:
    return _NACKTES_DATUM.sub(r'"\1"', zeile)


@dataclass(frozen=True, slots=True)
class _Zeile:
    """Eine Zeile der Datei. Ob Excel Zahlen anders liest, zeigt sich nur an Spalten derselben
    Schreibweise; deshalb gibt es sie doppelt."""

    deutsch: Tabellenzeile
    mit_punkt: Tabellenzeile
    waehrung: str

    def zeitpunkt(self) -> datetime:
        """Ohne Zeitzone, wie es da steht: Maßgeblich ist der genannte Tag."""
        text = self.deutsch.datum(DATUM, _SCHREIBWEISE)
        try:
            if _ZEITPUNKT.fullmatch(text) is None:
                raise ValueError
            zeitpunkt = datetime.strptime(text, _SCHREIBWEISE)  # noqa: DTZ007
        except ValueError:
            raise _fehler(DATUM, "Das ist kein Zeitpunkt, wie Revolut ihn schreibt.") from None
        if zeitpunkt.date() > heute():
            raise _fehler(DATUM, zukunftsmeldung("Der Tag"))
        return zeitpunkt

    def zahl(self, spalte: str) -> Decimal | None:
        """Zahl mit Komma als Dezimalzeichen und Punkt für Tausender; ``None``, wenn sie fehlt."""
        text = self.deutsch.zahl(spalte, stellen=SPEICHER_NACHKOMMASTELLEN, dezimaltrennzeichen=",")
        if not text:
            return None
        if _DEUTSCH.fullmatch(text) is None:
            raise _unlesbar(spalte)
        try:
            return speicherbar(text.replace(".", "").replace(",", "."))
        except ValueError:
            raise _unlesbar(spalte) from None

    def preis(self) -> Decimal | None:
        text = self.mit_punkt.zahl(PREIS, stellen=SPEICHER_NACHKOMMASTELLEN)
        if not text:
            return None
        if _MIT_PUNKT.fullmatch(text) is None:
            raise _unlesbar(PREIS)
        return betrag(text)


def _unlesbar(spalte: str) -> ImportUngueltigError:
    return _fehler(
        spalte,
        "Die Zahl ist nicht lesbar. Lade den Auszug neu herunter, ohne ihn in einem anderen"
        " Programm zu speichern.",
    )


def _art(text: str) -> Fondsart | None:
    """``None`` bei einem Text, den die Vorlage nicht kennt."""
    if (order := _ORDER.fullmatch(text)) is not None:
        return _ORDERARTEN[order[1]]
    return next((a for anfang, a in _ANFAENGE.items() if _beginnt(text, anfang)), None)


def _beginnt(text: str, anfang: str) -> bool:
    return text == anfang or text.startswith(f"{anfang} ")


def _pruefe_waehrung(text: str, waehrung: str) -> None:
    genannte = {w for w in re.findall(r"\b[A-Z]{3}\b", text) if ist_waehrung(w)}
    if genannte - {waehrung}:
        raise _fehler(TEXT, "Hier steht eine andere Währung als in den Überschriften.")


def _wert(zeile: _Zeile, art: Fondsart) -> Decimal:
    spalte = f"Value, {zeile.waehrung}"
    wert = zeile.zahl(spalte)
    if wert is None:
        raise _fehler(spalte, "Hier fehlt etwas. Lade den Auszug neu herunter.")
    if wert == 0 or (wert > 0) != (art in _ZUGAENGE):
        raise _fehler(spalte, "Der Betrag passt nicht zur Art der Zeile.")
    if art not in ZINSARTEN:
        try:
            betrag_in(wert, zeile.waehrung)
        except ValueError as grund:
            raise _fehler(spalte, str(grund)) from None
    return wert


def _pruefe_anteile(zeile: _Zeile, art: Fondsart, wert: Decimal) -> None:
    """Ein Anteil kostet 1,00; nur dann ist der Fonds ein Konto (E-84). Bei Erträgen und Gebühren
    dürfen Preis und Menge fehlen."""
    preis, menge = zeile.preis(), zeile.zahl(MENGE)
    noetig = art in (Fondsart.KAUF, Fondsart.VERKAUF)
    if (preis is None and noetig) or preis not in (None, EINS):
        raise _fehler(
            PREIS,
            "Ein Anteil kostet hier nicht 1,00. Nur ein Geldmarktfonds mit festem Anteilspreis"
            " lässt sich als Konto führen.",
        )
    if menge is None:
        if noetig:
            raise _fehler(MENGE, "Hier fehlt etwas. Lade den Auszug neu herunter.")
    elif multipliziere(menge.copy_abs(), preis or EINS) != wert.copy_abs():
        raise _fehler(MENGE, "Betrag und Menge mal Preis stimmen nicht überein.")


def _fonds_der_datei(texte: Iterable[str]) -> str:
    isins = {i for text in texte for i in _ISIN.findall(text)}
    if not isins:
        msg = (
            "Die Datei nennt keine ISIN. Lade den Auszug des Geldmarktfonds neu herunter, am besten"
            " für einen längeren Zeitraum."
        )
        raise ImportUngueltigError(msg)
    if len(isins) > 1:
        msg = (
            "Die Datei enthält mehrere Fonds. Lade für jeden Geldmarktfonds einen eigenen Auszug"
            " herunter."
        )
        raise ImportUngueltigError(msg)
    return isins.pop()


def _lies_zeilen(tabelle: list[_Zeile], texte: list[str | None], waehrung: str) -> Fondsauszug:
    fehler: list[Fehlerzeile] = []
    unbekannte: Counter[str] = Counter()
    gelesen: list[tuple[int, Fondsart, datetime, Decimal]] = []
    gestoert: set[date] = set()
    """Tage, an denen eine Zeile fehlt; ihr Zins wäre sonst still zu hoch oder zu niedrig."""
    for zeile, text in zip(tabelle, texte, strict=True):
        nummer = zeile.deutsch.nummer
        zeitpunkt: datetime | None = None
        try:
            pruefe_spaltenzahl(zeile.deutsch)
            if text is None:
                raise _fehler(TEXT, "Hier steht kein Text.")
            art = _art(text)
            if art is None:
                unbekannte[text[:UNBEKANNT_LAENGE]] += 1
                continue
            zeitpunkt = zeile.zeitpunkt()
            _pruefe_waehrung(text, waehrung)
            wert = _wert(zeile, art)
            _pruefe_anteile(zeile, art, wert)
        except ImportUngueltigError as grund:
            fehler.append(Fehlerzeile(nummer, str(grund)))
            if zeitpunkt is not None:
                gestoert.add(zeitpunkt.date())
            continue
        gelesen.append((nummer, art, zeitpunkt, wert))
    gezaehlt: Counter[tuple[Fondsart, datetime, Decimal]] = Counter()
    zeilen: dict[Ereignis, int] = {}
    for nummer, art, zeitpunkt, wert in gelesen:
        if art in ZINSARTEN and zeitpunkt.date() in gestoert:
            msg = (
                "Am selben Tag ist eine andere Zeile nicht lesbar. Der Zins dieses Tages wäre sonst"
                " falsch."
            )
            fehler.append(Fehlerzeile(nummer, msg))
            continue
        gezaehlt[art, zeitpunkt, wert] += 1
        zeilen[Ereignis(art, zeitpunkt, wert, gezaehlt[art, zeitpunkt, wert])] = nummer
    return Fondsauszug(
        isin=_fonds_der_datei(t for t in texte if t is not None),
        waehrung=waehrung,
        zeilen=zeilen,
        unbekannte=unbekannte,
        fehler=tuple(fehler),
    )


# --- Merkmale -----------------------------------------------------------------------------------


def merkmal_von(fonds: Fondsauszug, ereignisse: Collection[Ereignis]) -> str:
    """Eine Order oder die Zinszeilen eines Tages, je mit Zeitpunkt und Betrag der Bank."""
    geordnet = sorted(ereignisse, key=lambda e: e.folge)
    return baue_merkmal(NAME, (fonds.isin, fonds.waehrung, *(e.als_text() for e in geordnet)), 1)


def ereignisse_von(merkmal: str) -> tuple[Ereignis, ...]:
    """Die Zeilen der Bank, aus denen ein Umsatz entstand; leer bei einer anderen Vorlage."""
    angaben = lies_merkmal(NAME, merkmal)
    return () if angaben is None else tuple(Ereignis.aus_text(t) for t in angaben[2:])


def fonds_von(merkmal: str) -> tuple[str, str] | None:
    """ISIN und Währung."""
    angaben = lies_merkmal(NAME, merkmal)
    return None if angaben is None else (angaben[0], angaben[1])


# --- Umsätze ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bekannte:
    """Was das Programm vom Fonds schon weiß."""

    umsaetze: Mapping[Ereignis, str] = field(default_factory=dict[Ereignis, str], repr=False)
    """Je Ereignis das Merkmal seines Umsatzes, auch eines stornierten."""
    gemerkte: Collection[Ereignis] = field(default=(), repr=False)
    """Wiederanlagen, aus denen kein Umsatz wurde."""


NICHTS: Final = Bekannte()


class _Zinstag(NamedTuple):
    """Zinsen und Gebühren eines Tages, aus denen ein Umsatz wird oder schon wurde."""

    tag: date
    merkmal: str
    zeilen: Collection[Ereignis]
    nummern: list[int]


def als_auszug(fonds: Fondsauszug, bekannte: Bekannte = NICHTS) -> Auszugsdatei:
    """Welche Zeilen Umsätze sind, zusammen mit allem, was schon bekannt ist.

    Zeigt sich erst jetzt, dass ein gemerkter Kauf keine Wiederanlage war, kommt er dazu. Von einem
    Tag, dessen Zins schon teilweise gebucht ist, bleibt nur der Rest.
    """
    alle = {*fonds.ereignisse, *bekannte.umsaetze, *bekannte.gemerkte}
    wieder = wiederangelegt(alle)
    zurueck = [
        e
        for e in bekannte.gemerkte
        if e.art is Fondsart.KAUF and e not in wieder and e not in fonds.zeilen
    ]
    naechste = max(fonds.zeilen.values(), default=1) + 1
    zeilen = fonds.zeilen | {e: nummer for nummer, e in enumerate(zurueck, start=naechste)}
    kennung = Kontokennung(
        waehrung=fonds.waehrung, vorlage=NAME, produkt=PRODUKT, nummer=fonds.isin
    )
    fehler = list(fonds.fehler)
    uebergangen: Counter[tuple[Auslassungsgrund, str | None]] = Counter()
    for text, anzahl in fonds.unbekannte.items():
        uebergangen[Auslassungsgrund.UNBEKANNTER_TEXT, text] = anzahl
    umsaetze: list[tuple[int, Umsatzangaben, datetime, Einordnung]] = []
    zinsen: list[_Zinstag] = []
    zinstage: dict[date, list[Ereignis]] = defaultdict(list)
    for e, nummer in zeilen.items():
        if e.art in ZINSARTEN:
            zinstage[e.tag].append(e)
        elif e in wieder:
            uebergangen[Auslassungsgrund.WIEDERANLAGE, None] += 1
        elif e.art is not Fondsart.WIEDERANLAGE:
            angaben = Umsatzangaben(
                buchungstag=e.tag,
                betrag=e.betrag,
                gegenueber=GEGENUEBER[e.art],
                begonnen_am=e.tag,
                merkmal=merkmal_von(fonds, [e]),
            )
            umsaetze.append((nummer, angaben, e.zeitpunkt, Einordnung.UMSCHICHTUNG))
    for tag, ereignisse in zinstage.items():
        rest = [e for e in ereignisse if e not in bekannte.umsaetze]
        gebucht = {bekannte.umsaetze[e] for e in ereignisse if e in bekannte.umsaetze}
        teile = [(merkmal, ereignisse_von(merkmal)) for merkmal in sorted(gebucht)]
        if rest:
            teile.append((merkmal_von(fonds, rest), tuple(rest)))
        for merkmal, zaehlt in teile:
            nummern = sorted(zeilen[e] for e in zaehlt if e in zeilen)
            zinsen.append(_Zinstag(tag, merkmal, zaehlt, nummern))
    for tag, merkmal, zaehlt, nummern in zinsen:
        netto = sum((e.betrag for e in zaehlt), NULL)
        gebuehr = -sum((e.betrag for e in zaehlt if e.art is Fondsart.GEBUEHR), NULL)
        if not _ganze_cent(netto, fonds.waehrung):
            msg = (
                f"Zins und Gebühr vom {datum_text(tag)} ergeben zusammen keinen ganzen Cent."
                " Gerundet wird nicht. Lade den Auszug für einen längeren Zeitraum herunter."
            )
            fehler += [Fehlerzeile(n, msg) for n in nummern]
        elif not netto:
            uebergangen[Auslassungsgrund.OHNE_BETRAG, None] += 1
        else:
            angaben = Umsatzangaben(
                buchungstag=tag,
                betrag=netto,
                gegenueber=ZINSEN,
                begonnen_am=tag,
                gebuehr=gebuehr or None,
                merkmal=merkmal,
            )
            zeitpunkt = min(e.zeitpunkt for e in zaehlt)
            umsaetze.append((nummern[0], angaben, zeitpunkt, Einordnung.ZINS))
    umsaetze.sort(key=lambda u: (u[2], u[3] is not Einordnung.ZINS, u[1].merkmal))
    return Auszugsdatei(
        format=Auszugsformat.REVOLUT_GELDMARKT,
        zeilen=tuple(
            Dateizeile(
                nummer=nummer,
                position=len(umsaetze) - platz,
                konto=kennung,
                angaben=angaben,
                beginn=zeitpunkt,
                abschluss=zeitpunkt,
                einordnung=einordnung,
            )
            for platz, (nummer, angaben, zeitpunkt, einordnung) in enumerate(umsaetze)
        ),
        salden={},
        uebergangen=tuple(
            Uebergangen(grund, name, anzahl) for (grund, name), anzahl in uebergangen.items()
        ),
        fehler=tuple(sorted(fehler, key=lambda f: f.nummer)),
        fonds=fonds,
        fonds_kennung=kennung,
    )


def _ganze_cent(wert: Decimal, waehrung: str) -> bool:
    try:
        betrag_in(wert, waehrung)
    except ValueError:
        return False
    return True


# --- Vorlage ------------------------------------------------------------------------------------


class Geldmarkt:
    """Umsetzung von ``Kontovorlage``."""

    def passt(self, daten: Dateiinhalt) -> bool:
        return _kopf(daten) is not None

    @property
    def bank(self) -> str:
        return BANK

    def kontoart(self, konto: Kontokennung) -> Kontotyp:
        del konto
        return Kontotyp.GELDMARKTFONDS

    def topfname(self, text: str) -> str | None:
        del text
        return None

    def gegenkonto(self, text: str, waehrung: str, art: Kontotyp) -> Gegenkonto | None:
        del text, waehrung, art
        return None

    @property
    def namensvorsilben(self) -> tuple[str, ...]:
        return ()

    def beginn(self, merkmal: str) -> datetime | None:
        ereignisse = ereignisse_von(merkmal)
        return min((e.zeitpunkt for e in ereignisse), default=None)

    def lies(self, daten: Dateiinhalt) -> Auszugsdatei:
        """Raises:
        ImportUngueltigError: wenn die Datei kein Auszug eines Geldmarktfonds ist.
        """
        gefunden = _kopf(daten)
        if gefunden is None:
            msg = (
                f"Die Überschriften passen nicht zum Auszug eines Geldmarktfonds von {BANK}."
                " Prüfe, ob du die richtige Datei gewählt hast."
            )
            raise ImportUngueltigError(msg)
        kopf, waehrung = gefunden
        tabelle = lies_vorlagentabelle(
            daten,
            kopf=kopf,
            bank=BANK,
            zeilen_hoechstens=HOECHSTENS_ZEILEN,
            bereite_vor=_setze_anfuehrungszeichen,
        )
        deutsch = pruefe_schreibweise(tabelle, (f"Value, {waehrung}", MENGE), ",")
        mit_punkt = pruefe_schreibweise(tabelle, (PREIS,), ".")
        zeilen = [_Zeile(d, p, waehrung) for d, p in zip(deutsch, mit_punkt, strict=True)]
        return als_auszug(_lies_zeilen(zeilen, [_text(z) for z in tabelle], waehrung))


def _text(zeile: Tabellenzeile) -> str | None:
    try:
        return " ".join(zeile.text(TEXT).split()) or None
    except ImportUngueltigError:
        return None


VORLAGE: Final = Geldmarkt()
