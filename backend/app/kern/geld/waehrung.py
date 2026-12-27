# SPDX-License-Identifier: AGPL-3.0-or-later
"""Währungen mit Namen und Nachkommastellen (Fachkonzept Kap. 5.9; E-77).

Kürzel und Nachkommastellen nach ISO 4217, Liste 1 vom 01.01.2026
(https://www.six-group.com/en/products-services/financial-information/data-standards.html).
Aufgeführt sind umlaufende Währungen, dazu Kuna und Lew, die zuletzt im Euro aufgingen und noch in
älteren Auszügen stehen. Nicht aufgeführt sind Fondswährungen, Edelmetalle, Testkürzel und
Untereinheiten wie Pence.

Welche Währung einen Wechselkurs hat, entscheiden allein die Daten der EZB.
"""

from decimal import Decimal
from typing import Final

from app.kern.geld.betrag import nachkommastellen, speicherbar

EURO: Final = "EUR"

WAEHRUNGEN: Final[dict[str, tuple[str, int]]] = {
    "AED": ("VAE-Dirham", 2),
    "AFN": ("Afghanischer Afghani", 2),
    "ALL": ("Albanischer Lek", 2),
    "AMD": ("Armenischer Dram", 2),
    "AOA": ("Angolanischer Kwanza", 2),
    "ARS": ("Argentinischer Peso", 2),
    "AUD": ("Australischer Dollar", 2),
    "AWG": ("Aruba-Florin", 2),
    "AZN": ("Aserbaidschan-Manat", 2),
    "BAM": ("Konvertible Mark", 2),
    "BBD": ("Barbados-Dollar", 2),
    "BDT": ("Bangladeschischer Taka", 2),
    "BGN": ("Bulgarischer Lew", 2),
    "BHD": ("Bahrain-Dinar", 3),
    "BIF": ("Burundi-Franc", 0),
    "BMD": ("Bermuda-Dollar", 2),
    "BND": ("Brunei-Dollar", 2),
    "BOB": ("Bolivianischer Boliviano", 2),
    "BRL": ("Brasilianischer Real", 2),
    "BSD": ("Bahamas-Dollar", 2),
    "BTN": ("Bhutan-Ngultrum", 2),
    "BWP": ("Botsuanischer Pula", 2),
    "BYN": ("Belarussischer Rubel", 2),
    "BZD": ("Belize-Dollar", 2),
    "CAD": ("Kanadischer Dollar", 2),
    "CDF": ("Kongo-Franc", 2),
    "CHF": ("Schweizer Franken", 2),
    "CLP": ("Chilenischer Peso", 0),
    "CNY": ("Chinesischer Yuan", 2),
    "COP": ("Kolumbianischer Peso", 2),
    "CRC": ("Costa-Rica-Colón", 2),
    "CUP": ("Kubanischer Peso", 2),
    "CVE": ("Cabo-Verde-Escudo", 2),
    "CZK": ("Tschechische Krone", 2),
    "DJF": ("Dschibuti-Franc", 0),
    "DKK": ("Dänische Krone", 2),
    "DOP": ("Dominikanischer Peso", 2),
    "DZD": ("Algerischer Dinar", 2),
    "EGP": ("Ägyptisches Pfund", 2),
    "ERN": ("Eritreischer Nakfa", 2),
    "ETB": ("Äthiopischer Birr", 2),
    "EUR": ("Euro", 2),
    "FJD": ("Fidschi-Dollar", 2),
    "FKP": ("Falkland-Pfund", 2),
    "GBP": ("Britisches Pfund", 2),
    "GEL": ("Georgischer Lari", 2),
    "GHS": ("Ghanaischer Cedi", 2),
    "GIP": ("Gibraltar-Pfund", 2),
    "GMD": ("Gambia-Dalasi", 2),
    "GNF": ("Guinea-Franc", 0),
    "GTQ": ("Guatemaltekischer Quetzal", 2),
    "GYD": ("Guyana-Dollar", 2),
    "HKD": ("Hongkong-Dollar", 2),
    "HNL": ("Honduras-Lempira", 2),
    "HRK": ("Kroatische Kuna", 2),
    "HTG": ("Haitianische Gourde", 2),
    "HUF": ("Ungarischer Forint", 2),
    "IDR": ("Indonesische Rupiah", 2),
    "ILS": ("Israelischer Schekel", 2),
    "INR": ("Indische Rupie", 2),
    "IQD": ("Irakischer Dinar", 3),
    "IRR": ("Iranischer Rial", 2),
    "ISK": ("Isländische Krone", 0),
    "JMD": ("Jamaika-Dollar", 2),
    "JOD": ("Jordanischer Dinar", 3),
    "JPY": ("Japanischer Yen", 0),
    "KES": ("Kenia-Schilling", 2),
    "KGS": ("Kirgisischer Som", 2),
    "KHR": ("Kambodschanischer Riel", 2),
    "KMF": ("Komoren-Franc", 0),
    "KPW": ("Nordkoreanischer Won", 2),
    "KRW": ("Südkoreanischer Won", 0),
    "KWD": ("Kuwait-Dinar", 3),
    "KYD": ("Kaiman-Dollar", 2),
    "KZT": ("Kasachischer Tenge", 2),
    "LAK": ("Laotischer Kip", 2),
    "LBP": ("Libanesisches Pfund", 2),
    "LKR": ("Sri-Lanka-Rupie", 2),
    "LRD": ("Liberianischer Dollar", 2),
    "LSL": ("Lesothischer Loti", 2),
    "LYD": ("Libyscher Dinar", 3),
    "MAD": ("Marokkanischer Dirham", 2),
    "MDL": ("Moldau-Leu", 2),
    "MGA": ("Madagaskar-Ariary", 2),
    "MKD": ("Mazedonischer Denar", 2),
    "MMK": ("Myanmarischer Kyat", 2),
    "MNT": ("Mongolischer Tögrög", 2),
    "MOP": ("Macao-Pataca", 2),
    "MRU": ("Mauretanischer Ouguiya", 2),
    "MUR": ("Mauritius-Rupie", 2),
    "MVR": ("Malediven-Rufiyaa", 2),
    "MWK": ("Malawi-Kwacha", 2),
    "MXN": ("Mexikanischer Peso", 2),
    "MYR": ("Malaysischer Ringgit", 2),
    "MZN": ("Mosambikanischer Metical", 2),
    "NAD": ("Namibia-Dollar", 2),
    "NGN": ("Nigerianischer Naira", 2),
    "NIO": ("Nicaragua-Córdoba", 2),
    "NOK": ("Norwegische Krone", 2),
    "NPR": ("Nepalesische Rupie", 2),
    "NZD": ("Neuseeland-Dollar", 2),
    "OMR": ("Omanischer Rial", 3),
    "PAB": ("Panamaischer Balboa", 2),
    "PEN": ("Peruanischer Sol", 2),
    "PGK": ("Papua-neuguineischer Kina", 2),
    "PHP": ("Philippinischer Peso", 2),
    "PKR": ("Pakistanische Rupie", 2),
    "PLN": ("Polnischer Zloty", 2),
    "PYG": ("Paraguayischer Guaraní", 0),
    "QAR": ("Katar-Riyal", 2),
    "RON": ("Rumänischer Leu", 2),
    "RSD": ("Serbischer Dinar", 2),
    "RUB": ("Russischer Rubel", 2),
    "RWF": ("Ruanda-Franc", 0),
    "SAR": ("Saudi-Rial", 2),
    "SBD": ("Salomonen-Dollar", 2),
    "SCR": ("Seychellen-Rupie", 2),
    "SDG": ("Sudanesisches Pfund", 2),
    "SEK": ("Schwedische Krone", 2),
    "SGD": ("Singapur-Dollar", 2),
    "SHP": ("St.-Helena-Pfund", 2),
    "SLE": ("Sierra-leonischer Leone", 2),
    "SOS": ("Somalia-Schilling", 2),
    "SRD": ("Suriname-Dollar", 2),
    "SSP": ("Südsudanesisches Pfund", 2),
    "STN": ("São-toméischer Dobra", 2),
    "SVC": ("El-Salvador-Colón", 2),
    "SYP": ("Syrisches Pfund", 2),
    "SZL": ("Lilangeni aus Eswatini", 2),
    "THB": ("Thailändischer Baht", 2),
    "TJS": ("Tadschikistan-Somoni", 2),
    "TMT": ("Turkmenistan-Manat", 2),
    "TND": ("Tunesischer Dinar", 3),
    "TOP": ("Tongaischer Pa’anga", 2),
    "TRY": ("Türkische Lira", 2),
    "TTD": ("Trinidad-und-Tobago-Dollar", 2),
    "TWD": ("Neuer Taiwan-Dollar", 2),
    "TZS": ("Tansania-Schilling", 2),
    "UAH": ("Ukrainische Hrywnja", 2),
    "UGX": ("Uganda-Schilling", 0),
    "USD": ("US-Dollar", 2),
    "UYU": ("Uruguayischer Peso", 2),
    "UZS": ("Usbekistan-Sum", 2),
    "VES": ("Venezolanischer Bolívar", 2),
    "VND": ("Vietnamesischer Dong", 0),
    "VUV": ("Vanuatu-Vatu", 0),
    "WST": ("Samoanischer Tala", 2),
    "XAF": ("CFA-Franc (BEAC)", 0),
    "XCD": ("Ostkaribischer Dollar", 2),
    "XCG": ("Karibischer Gulden", 2),
    "XOF": ("CFA-Franc (BCEAO)", 0),
    "XPF": ("CFP-Franc", 0),
    "YER": ("Jemen-Rial", 2),
    "ZAR": ("Südafrikanischer Rand", 2),
    "ZMW": ("Sambischer Kwacha", 2),
    "ZWG": ("Simbabwe-Gold", 2),
}
"""Kürzel, deutscher Name und Zahl der Nachkommastellen."""


def ist_waehrung(kuerzel: str) -> bool:
    return kuerzel in WAEHRUNGEN


def waehrungsname(kuerzel: str) -> str:
    """``US-Dollar (USD)``

    Raises:
        KeyError: bei einem unbekannten Kürzel.
    """
    return f"{WAEHRUNGEN[kuerzel][0]} ({kuerzel})"


def betrag_in(wert: object, waehrung: str) -> Decimal:
    """Betrag, der zu den Nachkommastellen seiner Währung passt; nichts wird gerundet.

    Raises:
        TypeError, ValueError: wie ``speicherbar()``, dazu ``ValueError`` bei zu vielen Stellen.
            Die Meldung nennt den Betrag nicht.
        KeyError: bei einem unbekannten Kürzel.
    """
    name, stellen = WAEHRUNGEN[waehrung]
    betrag = speicherbar(wert)
    if nachkommastellen(betrag) > stellen:
        zahl = {0: "keine", 2: "höchstens zwei", 3: "höchstens drei"}[stellen]
        msg = f"Ein Betrag in {waehrung} ({name}) hat {zahl} Nachkommastellen."
        raise ValueError(msg)
    return betrag
