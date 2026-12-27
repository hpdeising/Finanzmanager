# SPDX-License-Identifier: AGPL-3.0-or-later
"""Import mit CSV-Profilen je Bank, auch aus Excel (Fachkonzept Kap. 8, E-79).

Ein Profil beschreibt Trennzeichen, Kodierung, Datumsformat, Schreibweise der Beträge und
welche Spalte was enthält. Negative Beträge sind Belastungen, positive Gutschriften.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.kern.geld import SPEICHER_NACHKOMMASTELLEN, ist_waehrung
from app.kern.geld import betrag as kanonischer_betrag
from app.kern.import_.konto import Kontokennung
from app.kern.import_.tabelle import (
    Dateiinhalt,
    Tabellenzeile,
    lies_tabelle,
    pruefe_schreibweise,
)
from app.kern.import_.umsatz import ImportUngueltigError, Richtung, Umsatz, iban_normiert


@dataclass(frozen=True, slots=True)
class CsvProfil:
    """Spalten werden über ihre Überschrift angesprochen. Mehrere Spalten für den
    Verwendungszweck werden mit Leerzeichen verbunden."""

    name: str
    spalte_buchungstag: str
    spalte_betrag: str
    spalten_verwendungszweck: tuple[str, ...]
    spalte_valuta: str | None = None
    spalte_gegen_name: str | None = None
    spalte_gegen_iban: str | None = None
    spalte_saldo: str | None = None
    """Stand des Kontos nach jedem Umsatz (E-76)."""
    spalte_waehrung: str | None = None
    """Kürzel der Währung nach ISO 4217 in jeder Zeile (E-77)."""
    spalte_konto: str | None = None
    """IBAN oder Nummer des eigenen Kontos in jeder Zeile (E-78)."""
    trennzeichen: str = ";"
    kodierung: str = "utf-8"
    datumsformat: str = "%d.%m.%Y"
    dezimaltrennzeichen: str = ","
    tausendertrennzeichen: str | None = "."
    kopfzeilen_ueberspringen: int = 0

    def __post_init__(self) -> None:
        if not self.spalten_verwendungszweck:
            msg = "Ein Profil braucht mindestens eine Spalte für den Verwendungszweck."
            raise ValueError(msg)
        if self.dezimaltrennzeichen == self.tausendertrennzeichen:
            msg = "Dezimal- und Tausendertrennzeichen müssen sich unterscheiden."
            raise ValueError(msg)

    @property
    def spalten(self) -> tuple[str, ...]:
        """Alle Spalten, die das Profil nennt; jede muss in der Datei vorkommen."""
        pflicht = (self.spalte_buchungstag, self.spalte_betrag, *self.spalten_verwendungszweck)
        optional = (
            self.spalte_valuta,
            self.spalte_gegen_name,
            self.spalte_gegen_iban,
            self.spalte_saldo,
            self.spalte_waehrung,
            self.spalte_konto,
        )
        return pflicht + tuple(s for s in optional if s)


def lies_csv(daten: Dateiinhalt, profil: CsvProfil) -> list[Umsatz]:
    """Umsätze einer CSV- oder Excel-Datei nach ``profil``; leere Zeilen werden übersprungen.

    Raises:
        ImportUngueltigError: bei falscher Kodierung, fehlenden Spalten oder ungültigen Werten.
            Die Meldung nennt Zeile und Spalte, nie den Wert.
    """
    spalten, zeilen = lies_tabelle(
        daten,
        kodierung=profil.kodierung,
        trennzeichen=profil.trennzeichen,
        kopfzeilen_ueberspringen=profil.kopfzeilen_ueberspringen,
        erwartet=profil.spalten,
    )
    for spalte in profil.spalten:
        if spalte not in spalten:
            msg = f"Spalte fehlt: {spalte}"
            raise ImportUngueltigError(msg)
    zeilen = pruefe_schreibweise(
        zeilen, (profil.spalte_betrag, profil.spalte_saldo), profil.dezimaltrennzeichen
    )
    return [_umsatz(zeile, profil) for zeile in zeilen]


@dataclass(frozen=True, slots=True)
class _Felder:
    """Texte der Zeile, wie sie das Profil erwartet; ohne Spalte leer."""

    buchungstag: str
    valuta: str
    betrag: str
    zweck: tuple[str, ...]
    gegen_name: str
    gegen_iban: str
    saldo: str
    waehrung: str
    konto: str


def _felder(zeile: Tabellenzeile, profil: CsvProfil) -> _Felder:
    def text(spalte: str | None) -> str:
        return zeile.text(spalte) if spalte else ""

    def datum(spalte: str | None) -> str:
        return zeile.datum(spalte, profil.datumsformat) if spalte else ""

    def zahl(spalte: str | None) -> str:
        if not spalte:
            return ""
        return zeile.zahl(
            spalte,
            stellen=SPEICHER_NACHKOMMASTELLEN,
            dezimaltrennzeichen=profil.dezimaltrennzeichen,
        )

    return _Felder(
        buchungstag=datum(profil.spalte_buchungstag),
        valuta=datum(profil.spalte_valuta),
        betrag=zahl(profil.spalte_betrag),
        zweck=tuple(text(s) for s in profil.spalten_verwendungszweck),
        gegen_name=text(profil.spalte_gegen_name),
        gegen_iban=text(profil.spalte_gegen_iban),
        saldo=zahl(profil.spalte_saldo),
        waehrung=text(profil.spalte_waehrung),
        konto=text(profil.spalte_konto),
    )


def _umsatz(zeile: Tabellenzeile, profil: CsvProfil) -> Umsatz:
    nummer = zeile.nummer
    try:
        felder = _felder(zeile, profil)
    except ImportUngueltigError as fehler:
        msg = f"Zeile {nummer}: {fehler}"
        raise ImportUngueltigError(msg) from None
    buchungstag = _datum(felder.buchungstag, profil, nummer, "Buchungstag")
    valuta = _datum(felder.valuta, profil, nummer, "Valuta") if felder.valuta else None
    betrag = _betrag(felder.betrag, profil, nummer)
    waehrung = (
        _waehrung(felder.waehrung, profil.spalte_waehrung, nummer)
        if profil.spalte_waehrung
        else None
    )
    return Umsatz(
        buchungstag=buchungstag,
        valuta=valuta,
        betrag=abs(betrag),
        richtung=Richtung.BELASTUNG if betrag < 0 else Richtung.GUTSCHRIFT,
        gegen_name=felder.gegen_name or None,
        gegen_iban=iban_normiert(felder.gegen_iban),
        verwendungszweck=" ".join(teil for teil in felder.zweck if teil),
        saldo=_saldo(felder.saldo, profil, nummer),
        waehrung=waehrung,
        konto=(
            _konto(felder.konto, profil.spalte_konto, nummer, waehrung)
            if profil.spalte_konto
            else Kontokennung(waehrung)
        ),
    )


def _konto(text: str, spalte: str, nummer: int, waehrung: str | None) -> Kontokennung:
    """Mit Buchstaben am Anfang ist es eine IBAN, sonst eine Kontonummer."""
    kennung = iban_normiert(text)
    if kennung is None:
        msg = f"Zeile {nummer}: In der Spalte „{spalte}“ fehlt das Konto."
        raise ImportUngueltigError(msg)
    if kennung[:2].isalpha():
        return Kontokennung(waehrung, iban=kennung)
    return Kontokennung(waehrung, nummer=kennung)


def _waehrung(text: str, spalte: str, nummer: int) -> str:
    """Kürzel aus der Zelle, auch klein geschrieben."""
    kuerzel = text.upper()
    if not text:
        msg = f"Zeile {nummer}: In der Spalte „{spalte}“ fehlt die Währung."
        raise ImportUngueltigError(msg)
    if not ist_waehrung(kuerzel):
        msg = (
            f"Zeile {nummer}: In der Spalte „{spalte}“ steht kein Kürzel einer Währung wie EUR"
            " oder USD."
        )
        raise ImportUngueltigError(msg)
    return kuerzel


def _datum(text: str, profil: CsvProfil, nummer: int, feld: str) -> date:
    try:
        return datetime.strptime(text, profil.datumsformat).date()  # noqa: DTZ007
    except ValueError as fehler:
        msg = f"Zeile {nummer}: {feld} passt nicht zum Datumsformat des Profils."
        raise ImportUngueltigError(msg) from fehler


def _zahl(text: str, profil: CsvProfil) -> Decimal | None:
    try:
        return lies_zahl(
            text,
            dezimaltrennzeichen=profil.dezimaltrennzeichen,
            tausendertrennzeichen=profil.tausendertrennzeichen,
        )
    except ValueError:
        return None


def _saldo(text: str, profil: CsvProfil, nummer: int) -> Decimal | None:
    """Stand nach dem Umsatz; ohne Angabe keiner."""
    if not text:
        return None
    ergebnis = _zahl(text, profil)
    if ergebnis is None:
        msg = f"Zeile {nummer}: Der Saldo passt nicht zur Schreibweise der Zahlen im Profil."
        raise ImportUngueltigError(msg)
    return ergebnis


def _betrag(text: str, profil: CsvProfil, nummer: int) -> Decimal:
    """Betrag in der Schreibweise des Profils, nie null."""
    ergebnis = _zahl(text, profil)
    if not ergebnis:
        msg = f"Zeile {nummer}: Betrag ungültig oder null."
        raise ImportUngueltigError(msg)
    return ergebnis


def lies_zahl(text: str, *, dezimaltrennzeichen: str, tausendertrennzeichen: str | None) -> Decimal:
    """Zahl in den kanonischen Text und dann in Decimal.

    Leerzeichen fallen weg, auch geschützte (U+00A0, U+202F), die manche Banken als
    Tausenderzeichen schreiben.

    Raises:
        ValueError: wenn der Text nicht zu dieser Schreibweise passt; die Meldung nennt ihn nicht.
    """
    msg = "Die Zahl passt nicht zur Schreibweise."
    roh = re.sub("[ \u00a0\u202f]", "", text)
    if tausendertrennzeichen:
        teile = roh.split(dezimaltrennzeichen)
        ganz = teile[0]
        if tausendertrennzeichen in ganz:
            muster = rf"[+-]?\d{{1,3}}({re.escape(tausendertrennzeichen)}\d{{3}})+"
            if not re.fullmatch(muster, ganz):
                raise ValueError(msg)
            teile[0] = ganz.replace(tausendertrennzeichen, "")
        roh = dezimaltrennzeichen.join(teile)
    if roh.count(dezimaltrennzeichen) > 1:
        raise ValueError(msg)
    try:
        return kanonischer_betrag(roh.replace(dezimaltrennzeichen, ".").removeprefix("+"))
    except (TypeError, ValueError):
        raise ValueError(msg) from None
