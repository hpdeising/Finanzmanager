# SPDX-License-Identifier: AGPL-3.0-or-later
"""Erfundene Auszüge eines Geldmarktfonds in der Form von Revolut (Fachkonzept Kap. 8, E-84). Die
ISIN gibt es nicht."""

import csv
import io
from datetime import datetime, timedelta

from tests.exceldatei import tabelle

ISIN = "ZZ00000FOND1"
ANDERE_ISIN = "ZZ00000FOND2"


def deutsch(wert: str) -> str:
    """„1600.00“ wird „1.600,00“."""
    vorzeichen, zahl = ("-", wert[1:]) if wert.startswith("-") else ("", wert)
    ganze, _, bruch = zahl.partition(".")
    return f"{vorzeichen}{int(ganze):_}".replace("_", ".") + (f",{bruch}" if bruch else "")


class Fondsbau:
    """Schreibt Zeilen in zeitlicher Folge; die Datei nennt die jüngste zuerst, wie die Bank."""

    def __init__(self, waehrung: str = "EUR", isin: str = ISIN, tag: str = "2025-03-03") -> None:
        self.waehrung, self.isin = waehrung, isin
        self.uhr = datetime.fromisoformat(f"{tag} 09:00:00")
        self.zeilen: list[list[str]] = []

    @property
    def kopf(self) -> list[str]:
        fremd = [] if self.waehrung == "EUR" else [f"Value, {self.waehrung}"]
        kurs = [] if self.waehrung == "EUR" else ["FX Rate"]
        return [
            *("Date", "Description", *fremd, "Value, EUR", *kurs),
            *("Price per share", "Quantity of shares"),
        ]

    def am(self, zeitpunkt: str) -> "Fondsbau":
        text = zeitpunkt if " " in zeitpunkt else f"{zeitpunkt} 09:00:00"
        self.uhr = datetime.fromisoformat(text)
        return self

    def roh(self, text: str, wert: str, preis: str = "", menge: str = "") -> "Fondsbau":
        """Zahlen, wie sie in der Datei stehen. Betrag in Euro und Kurs sind absichtlich falsch."""
        werte = [wert] if self.waehrung == "EUR" else [wert, "999.999,99", "77.7777"]
        self.zeilen.append([f"{self.uhr:%d.%m.%Y, %H:%M:%S}", text, *werte, preis, menge])
        return self

    def zeile(self, text: str, wert: str, *, mit_menge: bool = False) -> "Fondsbau":
        menge = deutsch(wert.removeprefix("-")) if mit_menge else ""
        self.roh(text, deutsch(wert), "1.00" if mit_menge else "", menge)
        self.uhr += timedelta(minutes=1)
        return self

    def kauf(self, wert: str) -> "Fondsbau":
        return self.zeile(f"BUY {self.waehrung} Class R {self.isin}", wert, mit_menge=True)

    def verkauf(self, wert: str) -> "Fondsbau":
        text = f"SELL {self.waehrung} Class R {self.isin}"
        return self.zeile(text, f"-{wert}", mit_menge=True)

    def zins(self, brutto: str, gebuehr: str = "0.0012", *, abstand: int = 1) -> "Fondsbau":
        """Ertrag und Gebühr, ``abstand`` Sekunden auseinander."""
        beginn = self.uhr
        self.zeile(f"Return PAID {self.waehrung} Class R {self.isin}", brutto)
        self.uhr = beginn + timedelta(seconds=abstand)
        return self.zeile(f"Service Fee Charged {self.waehrung} Class R {self.isin}", f"-{gebuehr}")

    def reinvestiert(self, wert: str) -> "Fondsbau":
        return self.zeile(f"Return Reinvested Class R {self.waehrung} {self.isin}", f"-{wert}")

    def ausgezahlt(self, wert: str) -> "Fondsbau":
        return self.zeile(f"Return WITHDRAWN {self.waehrung} Class R {self.isin}", f"-{wert}")

    def tag_spaeter(self, tage: int = 1) -> "Fondsbau":
        self.uhr = self.uhr.replace(hour=9, minute=0, second=0) + timedelta(days=tage)
        return self

    def daten(self, zeilen: slice = slice(None)) -> bytes:
        ziel = io.StringIO()
        csv.writer(ziel, lineterminator="\n").writerows([self.kopf, *self.zeilen[zeilen][::-1]])
        return ziel.getvalue().encode()

    def excel(self, zeilen: slice = slice(None)) -> bytes:
        return in_spalte_a(self.daten(zeilen))


def ohne_anfuehrungszeichen_am_datum(daten: bytes) -> list[str]:
    """Excel liest das erste Feld in Anführungszeichen und lässt den Rest der Zeile stehen."""
    ergebnis: list[str] = []
    for zeile in daten.decode().splitlines():
        if zeile.startswith('"'):
            datum, rest = zeile[1:].split('"', 1)
            ergebnis.append(datum + rest)
        else:
            ergebnis.append(zeile)
    return ergebnis


def in_spalte_a(daten: bytes) -> bytes:
    return tabelle(*([zeile] for zeile in ohne_anfuehrungszeichen_am_datum(daten)))


def beispiel(waehrung: str = "EUR") -> Fondsbau:
    """Das erfundene Beispiel aus dem Auftrag."""
    bau = Fondsbau(waehrung).kauf("100.00").tag_spaeter()
    bau.zins("0.0212").tag_spaeter().zins("0.0312").reinvestiert("0.05").kauf("0.05")
    return bau.tag_spaeter().zins("0.0212").verkauf("40.00").ausgezahlt("0.02")
