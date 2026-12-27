# SPDX-License-Identifier: AGPL-3.0-or-later
"""CSV-Import mit Profilen je Bank (Fachkonzept Kap. 8).

Ein Profil beschreibt Trennzeichen, Kodierung, Datumsformat, Schreibweise der Beträge und
welche Spalte was enthält. Negative Beträge sind Belastungen, positive Gutschriften.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.kern.geld import betrag as kanonischer_betrag
from app.kern.geld import ist_waehrung
from app.kern.import_.konto import Kontokennung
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


def lies_tabelle(
    daten: bytes, *, kodierung: str, trennzeichen: str, kopfzeilen_ueberspringen: int = 0
) -> tuple[tuple[str, ...], list[tuple[int, dict[str, str | None]]]]:
    """Überschriften und Zeilen mit ihrer Nummer in der Datei; leere Zeilen fallen weg.

    Raises:
        ImportUngueltigError: bei falscher Kodierung.
    """
    try:
        text = daten.decode(kodierung)
    except (UnicodeDecodeError, LookupError) as fehler:
        msg = f"Die Datei passt nicht zur Kodierung des Profils ({kodierung})."
        raise ImportUngueltigError(msg) from fehler
    zeilen = text.removeprefix("\ufeff").splitlines()[kopfzeilen_ueberspringen:]
    leser = csv.DictReader(io.StringIO("\n".join(zeilen)), delimiter=trennzeichen)
    spalten = tuple(leser.fieldnames or ())
    return spalten, [
        (nummer, zeile)
        for nummer, zeile in enumerate(leser, start=kopfzeilen_ueberspringen + 2)
        if any((wert or "").strip() for wert in zeile.values() if isinstance(wert, str))
    ]


def lies_csv(daten: bytes, profil: CsvProfil) -> list[Umsatz]:
    """Umsätze einer CSV-Datei nach ``profil``; leere Zeilen werden übersprungen.

    Raises:
        ImportUngueltigError: bei falscher Kodierung, fehlenden Spalten oder ungültigen Werten.
            Die Meldung nennt Zeile und Spalte, nie den Wert.
    """
    spalten, zeilen = lies_tabelle(
        daten,
        kodierung=profil.kodierung,
        trennzeichen=profil.trennzeichen,
        kopfzeilen_ueberspringen=profil.kopfzeilen_ueberspringen,
    )
    for spalte in profil.spalten:
        if spalte not in spalten:
            msg = f"Spalte fehlt: {spalte}"
            raise ImportUngueltigError(msg)
    return [_umsatz(zeile, profil, nummer) for nummer, zeile in zeilen]


def _umsatz(zeile: dict[str, str | None], profil: CsvProfil, nummer: int) -> Umsatz:
    def wert(spalte: str | None) -> str:
        return (zeile.get(spalte) or "").strip() if spalte else ""

    buchungstag = _datum(wert(profil.spalte_buchungstag), profil, nummer, "Buchungstag")
    valuta_text = wert(profil.spalte_valuta)
    valuta = _datum(valuta_text, profil, nummer, "Valuta") if valuta_text else None
    betrag = _betrag(wert(profil.spalte_betrag), profil, nummer)
    zweck = " ".join(teil for teil in (wert(s) for s in profil.spalten_verwendungszweck) if teil)
    waehrung = (
        _waehrung(wert(profil.spalte_waehrung), profil.spalte_waehrung, nummer)
        if profil.spalte_waehrung
        else None
    )
    return Umsatz(
        buchungstag=buchungstag,
        valuta=valuta,
        betrag=abs(betrag),
        richtung=Richtung.BELASTUNG if betrag < 0 else Richtung.GUTSCHRIFT,
        gegen_name=wert(profil.spalte_gegen_name) or None,
        gegen_iban=iban_normiert(wert(profil.spalte_gegen_iban)),
        verwendungszweck=zweck,
        saldo=_saldo(wert(profil.spalte_saldo), profil, nummer),
        waehrung=waehrung,
        konto=(
            _konto(wert(profil.spalte_konto), profil.spalte_konto, nummer, waehrung)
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
