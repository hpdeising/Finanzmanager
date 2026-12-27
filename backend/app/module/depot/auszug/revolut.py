# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszugsvorlage „Revolut“: CSV in UTF-8 mit Komma und Dezimalpunkt (Fachkonzept Kap. 5.7,
E-74)."""

import csv
import re
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from app.kern.geld import betrag, ohne_nullen
from app.kern.import_ import lies_tabelle
from app.kern.import_.umsatz import ImportUngueltigError
from app.kern.zeit import heute, tag_von, zukunftsmeldung
from app.module.depot.auszug.vorlage import (
    AUS_EXCEL,
    ZEILEN_HOECHSTENS,
    Auszug,
    Auszugszeile,
    Fehlerzeile,
    Zahl,
    in_euro,
    pruefe_datei,
    vermutete_gebuehr,
)
from app.module.depot.bestand import NULL, Vorgangsart
from app.module.depot.fehler import EingabeUngueltigError

DATUM, KUERZEL, ART, STUECK, PREIS, GESAMT, WAEHRUNG, KURS = KOPF = (
    "Date",
    "Ticker",
    "Type",
    "Quantity",
    "Price per share",
    "Total Amount",
    "Currency",
    "FX Rate",
)
ARTEN: Final = {
    "BUY - MARKET": Vorgangsart.KAUF,
    "SELL - MARKET": Vorgangsart.VERKAUF,
    "DIVIDEND": Vorgangsart.AUSSCHUETTUNG,
}
EIN_AUSZAHLUNGEN: Final = frozenset({"CASH TOP-UP", "CASH WITHDRAWAL"})
EURO: Final = "EUR"
KUERZEL_LAENGE: Final = 40
ART_LAENGE: Final = 60

_ZEITPUNKT: Final = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{3}|\.[0-9]{6})?Z"
)
# Was die Spalten der Datenbank aufnehmen: Stück und Kurs NUMERIC(19,8), Beträge 15 Stellen.
_STUECK: Final = re.compile(r"-?[0-9]{1,11}(\.[0-9]{1,8})?")
_GELD: Final = re.compile(r"([A-Z]{3}) (-?[0-9]{1,15}(?:\.[0-9]{1,8})?)")
_WAEHRUNG: Final = re.compile(r"[A-Z]{3}")

Zeile = dict[str, str | None]


def _fehler(spalte: str, was: str) -> EingabeUngueltigError:
    return EingabeUngueltigError(f"Spalte „{spalte}“: {was}")


def _wert(zeile: Zeile, spalte: str) -> str:
    wert = (zeile.get(spalte) or "").strip()
    if not wert:
        raise _fehler(spalte, "Hier fehlt etwas. Lade den Auszug neu herunter.")
    return wert


def _zeitpunkt(zeile: Zeile) -> datetime:
    text = _wert(zeile, DATUM)
    try:
        if _ZEITPUNKT.fullmatch(text) is None:
            raise ValueError
        zeitpunkt = datetime.fromisoformat(text).astimezone(UTC)
        tag = tag_von(zeitpunkt)
    except (ValueError, OverflowError):
        raise _fehler(DATUM, "Das ist kein Zeitpunkt, wie Revolut ihn schreibt.") from None
    if tag > heute():
        raise _fehler(DATUM, zukunftsmeldung("Der Tag"))
    return zeitpunkt


def _positiv(zeile: Zeile, spalte: str) -> Decimal:
    text = _wert(zeile, spalte)
    if _STUECK.fullmatch(text) is None:
        raise _fehler(
            spalte,
            (
                "Die Zahl ist nicht lesbar. Lade den Auszug neu herunter, ohne ihn in einem "
                "anderen Programm zu speichern."
            ),
        )
    zahl = betrag(text)
    if zahl <= 0:
        raise _fehler(spalte, "Die Zahl muss größer als null sein.")
    return zahl


def _geld(zeile: Zeile, spalte: str, waehrung: str) -> Zahl:
    treffer = _GELD.fullmatch(_wert(zeile, spalte))
    if treffer is None:
        raise _fehler(
            spalte,
            (
                "Der Betrag ist nicht lesbar. Lade den Auszug neu herunter, ohne ihn in einem "
                "anderen Programm zu speichern."
            ),
        )
    if treffer[1] != waehrung:
        raise _fehler(spalte, f"Die Währung ist eine andere als in der Spalte „{WAEHRUNG}“.")
    return Zahl(betrag(treffer[2]), len(treffer[2].partition(".")[2]))


def _kurs(zeile: Zeile, waehrung: str) -> Decimal | None:
    """Einheiten der Währung je Euro; ``None`` bei Euro."""
    if waehrung != EURO:
        return _positiv(zeile, KURS)
    if (zeile.get(KURS) or "").strip() and _positiv(zeile, KURS) != 1:
        raise _fehler(KURS, "Bei Euro muss der Kurs eins sein.")
    return None


def _lies_zeile(nummer: int, zeile: Zeile, art: Vorgangsart) -> Auszugszeile:
    zeitpunkt = _zeitpunkt(zeile)
    kuerzel = _wert(zeile, KUERZEL)
    if len(kuerzel) > KUERZEL_LAENGE:
        raise _fehler(KUERZEL, "Das Kürzel ist zu lang.")
    waehrung = _wert(zeile, WAEHRUNG)
    if _WAEHRUNG.fullmatch(waehrung) is None:
        raise _fehler(WAEHRUNG, "Die Währung besteht aus drei Großbuchstaben.")
    kurs = _kurs(zeile, waehrung)
    mit_vorzeichen = _geld(zeile, GESAMT, waehrung)
    if art is Vorgangsart.AUSSCHUETTUNG and mit_vorzeichen.wert < 0:
        raise _fehler(
            GESAMT, "Eine Ausschüttung mit Minus kann eine Rückbuchung sein. Prüfe sie selbst."
        )
    gesamt = Zahl(mit_vorzeichen.wert.copy_abs(), mit_vorzeichen.stellen)
    if in_euro(gesamt.wert, kurs) <= 0:
        raise _fehler(GESAMT, "Der Betrag ergibt keinen ganzen Cent.")
    stueck, gebuehr, abweichung = None, NULL, False
    if art is not Vorgangsart.AUSSCHUETTUNG:
        stueck = _positiv(zeile, STUECK)
        preis = _geld(zeile, PREIS, waehrung)
        if preis.wert < 0:
            raise _fehler(PREIS, "Der Preis ist negativ.")
        gebuehr, abweichung = vermutete_gebuehr(art, stueck, preis, gesamt, kurs)
    return Auszugszeile(
        nummer=nummer,
        zeitpunkt=zeitpunkt,
        kuerzel=kuerzel,
        art=art,
        stueck=stueck,
        gesamt=in_euro(gesamt.wert, kurs),
        gebuehr=gebuehr,
        waehrung=None if kurs is None else waehrung,
        kurs=kurs,
        abweichung=abweichung,
        merkmal=(
            zeitpunkt.isoformat(timespec="microseconds"),
            kuerzel,
            _wert(zeile, ART),
            "" if stueck is None else str(ohne_nullen(stueck)),
            f"{waehrung} {ohne_nullen(mit_vorzeichen.wert)}",
        ),
    )


class Revolut:
    """Umsetzung von ``Vorlage``."""

    def passt(self, daten: bytes) -> bool:
        try:
            erste = daten.split(b"\n", 1)[0].decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
        return self._ist_kopf(erste, ",")

    @staticmethod
    def _ist_kopf(zeile: str, trennzeichen: str) -> bool:
        spalten = [s for z in csv.reader([zeile.strip()], delimiter=trennzeichen) for s in z]
        return sorted(s.strip() for s in spalten) == sorted(KOPF)

    def lies(self, daten: bytes) -> Auszug:
        """Alle Zeilen, auch die, aus denen kein Vorgang wird.

        Raises:
            EingabeUngueltigError: wenn die Datei kein Auszug von Revolut ist.
        """
        pruefe_datei(daten)
        if not self.passt(daten):
            erste = daten.split(b"\n", 1)[0].decode("utf-8-sig", "replace")
            if self._ist_kopf(erste, ";") or self._ist_kopf(erste, "\t"):
                raise EingabeUngueltigError(AUS_EXCEL)
            msg = (
                "Die Überschriften passen nicht zu einem Auszug von Revolut. Prüfe, ob du die "
                "richtige Datei gewählt hast."
            )
            raise EingabeUngueltigError(msg)
        try:
            _, tabelle = lies_tabelle(daten, kodierung="utf-8", trennzeichen=",")
        except (ImportUngueltigError, csv.Error):
            msg = "Die Datei ist beschädigt. Bitte lade den Auszug neu herunter."
            raise EingabeUngueltigError(msg) from None
        if not tabelle:
            msg = (
                "Die Datei hat keine Zeilen unter den Überschriften. Wähle beim Export einen "
                "längeren Zeitraum."
            )
            raise EingabeUngueltigError(msg)
        if len(tabelle) > ZEILEN_HOECHSTENS:
            msg = (
                f"Die Datei hat mehr als {ZEILEN_HOECHSTENS} Zeilen. Lade den Auszug für einen"
                " kürzeren Zeitraum herunter."
            )
            raise EingabeUngueltigError(msg)
        return _lies_tabelle(tabelle)


def _lies_tabelle(tabelle: list[tuple[int, Zeile]]) -> Auszug:
    zeilen: list[Auszugszeile] = []
    fehler: list[Fehlerzeile] = []
    unbekannt: Counter[str] = Counter()
    ein_auszahlungen = 0
    for nummer, zeile in tabelle:
        try:
            if len(zeile) > len(KOPF):  # csv.DictReader sammelt überzählige Spalten.
                msg = "Die Zeile hat mehr Spalten als die Überschriften."
                raise EingabeUngueltigError(msg)
            art = _wert(zeile, ART)
            if art in EIN_AUSZAHLUNGEN:
                ein_auszahlungen += 1
            elif art in ARTEN:
                zeilen.append(_lies_zeile(nummer, zeile, ARTEN[art]))
            else:
                unbekannt[art[:ART_LAENGE]] += 1
        except EingabeUngueltigError as grund:
            fehler.append(Fehlerzeile(nummer, str(grund)))
    if zeilen and zeilen[0].zeitpunkt > zeilen[-1].zeitpunkt:
        zeilen.reverse()  # Neueste oben: Bei gleichem Zeitpunkt gilt die untere zuerst.
    zeilen.sort(key=lambda z: z.zeitpunkt)
    return Auszug(tuple(zeilen), tuple(fehler), ein_auszahlungen, unbekannt)


VORLAGE: Final = Revolut()
