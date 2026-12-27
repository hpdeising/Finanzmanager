# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse in fremder Währung in Euro umrechnen (Fachkonzept Kap. 5.7; E-75).

Reine Rechnung ohne Netz und ohne Datenbank. Der Referenzkurs der EZB nennt Einheiten der Währung
je Euro; der Kurs in Euro ist deshalb der Kurs der Quelle geteilt durch ihn. Gerundet wird einmal
am Ende.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.kern.geld import multipliziere, runde_stueck, teile
from app.module.depot.bestand import AbgerufenerKurs, Umrechnung
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError

EURO: Final = "EUR"
FRIST: Final = timedelta(days=7)
"""So alt darf der Referenzkurs am Kurstag höchstens sein; das prüft auch die Datenbank."""

# Untereinheiten: Währung des Referenzkurses und Teiler. Belegt ist nur „GBX“, Stand 27.12.2026:
# https://eodhd.com/financial-apis/api-splits-dividends („London tickers are quoted in pence […] the
# Fundamentals API reports their currency as GBX“).
UNTEREINHEITEN: Final[dict[str, tuple[str, Decimal]]] = {"GBX": ("GBP", Decimal(100))}

# Namen für Meldungen. Welche Währung einen Referenzkurs hat, entscheiden allein die Daten der
# EZB. Ein Kürzel, das hier fehlt, lehnt das Programm ab: Es könnte eine Untereinheit sein.
NAMEN: Final[dict[str, str]] = {
    "AED": "VAE-Dirham",
    "ARS": "Argentinischer Peso",
    "AUD": "Australischer Dollar",
    "BAM": "Konvertible Mark",
    "BDT": "Bangladeschischer Taka",
    "BGN": "Bulgarischer Lew",
    "BHD": "Bahrain-Dinar",
    "BRL": "Brasilianischer Real",
    "BWP": "Botsuanischer Pula",
    "CAD": "Kanadischer Dollar",
    "CHF": "Schweizer Franken",
    "CLP": "Chilenischer Peso",
    "CNY": "Chinesischer Yuan",
    "COP": "Kolumbianischer Peso",
    "CZK": "Tschechische Krone",
    "DKK": "Dänische Krone",
    "EGP": "Ägyptisches Pfund",
    "EUR": "Euro",
    "GBP": "Britisches Pfund",
    "GBX": "Britische Pence",
    "GEL": "Georgischer Lari",
    "GHS": "Ghanaischer Cedi",
    "HKD": "Hongkong-Dollar",
    "HRK": "Kroatische Kuna",
    "HUF": "Ungarischer Forint",
    "IDR": "Indonesische Rupiah",
    "ILS": "Israelischer Schekel",
    "INR": "Indische Rupie",
    "ISK": "Isländische Krone",
    "JOD": "Jordanischer Dinar",
    "JPY": "Japanischer Yen",
    "KES": "Kenia-Schilling",
    "KRW": "Südkoreanischer Won",
    "KWD": "Kuwait-Dinar",
    "KZT": "Kasachischer Tenge",
    "LKR": "Sri-Lanka-Rupie",
    "MAD": "Marokkanischer Dirham",
    "MKD": "Mazedonischer Denar",
    "MUR": "Mauritius-Rupie",
    "MXN": "Mexikanischer Peso",
    "MYR": "Malaysischer Ringgit",
    "NGN": "Nigerianischer Naira",
    "NOK": "Norwegische Krone",
    "NZD": "Neuseeland-Dollar",
    "OMR": "Omanischer Rial",
    "PEN": "Peruanischer Sol",
    "PHP": "Philippinischer Peso",
    "PKR": "Pakistanische Rupie",
    "PLN": "Polnischer Zloty",
    "QAR": "Katar-Riyal",
    "RON": "Rumänischer Leu",
    "RSD": "Serbischer Dinar",
    "RUB": "Russischer Rubel",
    "SAR": "Saudi-Rial",
    "SEK": "Schwedische Krone",
    "SGD": "Singapur-Dollar",
    "THB": "Thailändischer Baht",
    "TND": "Tunesischer Dinar",
    "TRY": "Türkische Lira",
    "TWD": "Neuer Taiwan-Dollar",
    "UAH": "Ukrainische Hrywnja",
    "USD": "US-Dollar",
    "VND": "Vietnamesischer Dong",
    "ZAR": "Südafrikanischer Rand",
}


def gepruefte_waehrung(roh: str | None) -> str:
    """Kürzel in Großbuchstaben. Gemischte Schreibweisen gelten als unbekannt: ``GBp`` heißt
    mancherorts Pence und würde als ``GBP`` hundertmal zu hoch gerechnet.

    Raises:
        KursabrufError: bei jedem Kürzel, das das Programm nicht kennt.
    """
    kuerzel = roh or ""
    gross = kuerzel.upper()
    if gross not in NAMEN or kuerzel not in {gross, gross.lower()}:
        raise KursabrufError(Abrufart.WAEHRUNG, waehrung=kuerzel)
    return gross


def waehrungsname(waehrung: str) -> str:
    """``US-Dollar (USD)``"""
    return f"{NAMEN[waehrung]} ({waehrung})"


def referenzwaehrung(waehrung: str) -> str:
    """Die Währung, deren Referenzkurs gilt: für ``GBX`` das Pfund."""
    return UNTEREINHEITEN.get(waehrung, (waehrung, Decimal(1)))[0]


@dataclass(frozen=True, slots=True)
class Referenzkurse:
    """Referenzkurse der EZB, soweit sie vorliegen.

    Von ``von`` bis ``bis`` ist jeder Tag bekannt; fehlt dort einer in ``kurse``, gab es keinen
    Referenzkurs. ``kurse`` darf sich auf die gefragten Währungen beschränken, nennt aber jeden Tag.
    """

    von: date | None = None
    bis: date | None = None
    heute_geladen: bool = False
    kurse: Mapping[date, Mapping[str, Decimal]] = field(
        default_factory=dict[date, dict[str, Decimal]]
    )

    def reicht_zurueck(self, tag: date) -> bool:
        return self.von is not None and self.von <= tag - FRIST

    def steht_fest(self, tag: date) -> bool:
        """Ob es für ``tag`` oder einen späteren Tag schon Referenzkurse gibt."""
        return self.bis is not None and tag <= self.bis

    def genuegt(self, tag: date) -> bool:
        return self.reicht_zurueck(tag) and self.steht_fest(tag)


def rechne_um(
    kurs: Decimal, waehrung: str, tag: date, referenz: Referenzkurse
) -> Umrechnung | None:
    """Referenzkurs für einen Kurs in fremder Währung; ``None``, solange Referenzkurse fehlen.

    Es gilt der des Kurstags, sonst der letzte davor, höchstens ``FRIST`` alt. Ist seit dem Kurstag
    noch keiner erschienen, ist die Umrechnung vorläufig; das gilt nur, wenn heute geladen wurde.

    Raises:
        KursabrufError: wenn die EZB für die Währung keinen veröffentlicht.
    """
    if not referenz.reicht_zurueck(tag):
        return None
    fest = referenz.steht_fest(tag)
    if not fest and not referenz.heute_geladen:
        return None
    gesucht = referenzwaehrung(waehrung)
    erschienen = fest
    for zurueck in range(FRIST.days + 1):
        stand = tag - timedelta(days=zurueck)
        tageskurse = referenz.kurse.get(stand)
        if tageskurse is None:
            continue
        erschienen = True
        if gesucht in tageskurse:
            return Umrechnung(kurs, waehrung, tageskurse[gesucht], stand, vorlaeufig=not fest)
    if not erschienen:
        return None
    raise KursabrufError(Abrufart.REFERENZKURS, waehrung=waehrungsname(gesucht))


def in_euro(umrechnung: Umrechnung, *, vorlaeufig: bool) -> AbgerufenerKurs:
    """Kurs in Euro auf acht Nachkommastellen. ``vorlaeufig`` gilt dem Kurs der Quelle selbst."""
    teiler = UNTEREINHEITEN.get(umrechnung.waehrung, ("", Decimal(1)))[1]
    euro = teile(umrechnung.kurs, multipliziere(umrechnung.referenzkurs, teiler))
    return AbgerufenerKurs(runde_stueck(euro), vorlaeufig=vorlaeufig, umrechnung=umrechnung)
