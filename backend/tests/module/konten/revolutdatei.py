# SPDX-License-Identifier: AGPL-3.0-or-later
"""Erfundene Kontoauszüge in der Form von Revolut (Fachkonzept Kap. 8, E-78)."""

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from app.module.konten.auszug.revolut import KOPF

GIRO, ERSPARTES = "Giro", "Erspartes"


def in_topf(name: str, waehrung: str = "EUR") -> str:
    return f"Um {waehrung} {name} von {waehrung} einzustecken"


AUS_TOPF = "Auszahlung bei Pocket"


class Auszugsbau:
    """Schreibt Zeilen und rechnet den Kontostand je Produkt und Währung mit, wie die Bank."""

    def __init__(self, tag: str = "2025-03-03", **anfang: str) -> None:
        """``anfang`` nennt je Produkt den Stand in Euro vor der ersten Zeile."""
        self.uhr = datetime.fromisoformat(f"{tag} 09:00:00")
        self.staende: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for produkt, stand in anfang.items():
            self.staende[produkt, "EUR"] = Decimal(stand)
        self.zeilen: list[list[str]] = []

    def am(self, zeitpunkt: str) -> "Auszugsbau":
        text = zeitpunkt if " " in zeitpunkt else f"{zeitpunkt} 09:00:00"
        self.uhr = datetime.fromisoformat(text)
        return self

    def zeile(
        self,
        betrag: str,
        text: str = "Musterladen",
        *,
        produkt: str = GIRO,
        waehrung: str = "EUR",
        gebuehr: str = "0.00",
        art: str = "Kartenbezahlung",
        beginn: str | None = None,
        status: str = "ABGESCHLOSSEN",
    ) -> "Auszugsbau":
        zeit = f"{self.uhr:%Y-%m-%d %H:%M:%S}"
        fertig = status == "ABGESCHLOSSEN"
        if fertig:
            self.staende[produkt, waehrung] += Decimal(betrag) - Decimal(gebuehr)
        stand = f"{self.staende[produkt, waehrung]:.2f}" if fertig else ""
        self.zeilen.append(
            [
                *(art, produkt, beginn or zeit, zeit if fertig else "", text),
                *(betrag, gebuehr, waehrung, status, stand),
            ]
        )
        self.uhr += timedelta(minutes=1)
        return self

    def sparen(self, betrag: str, name: str, waehrung: str = "EUR") -> "Auszugsbau":
        """Beide Seiten: vom Giro in einen Topf."""
        zeit, text = self.uhr, in_topf(name, waehrung)
        self.zeile(f"-{betrag}", text, art="Transfer", waehrung=waehrung)
        self.uhr = zeit
        return self.zeile(betrag, text, art="Transfer", produkt=ERSPARTES, waehrung=waehrung)

    def entnehmen(self, betrag: str, waehrung: str = "EUR") -> "Auszugsbau":
        """Beide Seiten: aus einem Topf, den die Datei nicht nennt, ins Giro."""
        zeit = self.uhr
        self.zeile(f"-{betrag}", AUS_TOPF, art="Transfer", produkt=ERSPARTES, waehrung=waehrung)
        self.uhr = zeit
        return self.zeile(betrag, AUS_TOPF, art="Transfer", waehrung=waehrung)

    def daten(self, zeilen: slice = slice(None)) -> bytes:
        return als_datei(self.zeilen[zeilen])


def als_datei(zeilen: list[list[str]]) -> bytes:
    ziel = io.StringIO()
    csv.writer(ziel, lineterminator="\n").writerows([list(KOPF), *zeilen])
    return ziel.getvalue().encode()
