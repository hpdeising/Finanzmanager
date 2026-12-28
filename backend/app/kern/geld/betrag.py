# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beträge einlesen, kaufmännisch runden und als Text ausgeben.

Grundlage: CLAUDE.md (Abschnitt Geld) und Fachkonzept Kapitel 5.1.

- Beträge sind ausschließlich ``decimal.Decimal``. Fließkommazahlen werden abgelehnt,
  weil sie Dezimalbeträge wie 0,10 € nicht exakt darstellen können.
- Gerundet wird nur hier, kaufmännisch auf Cent; Stückzahlen auf acht Nachkommastellen.
- In JSON stehen Beträge als Text in Festkommaschreibweise.
- Gespeichert wird als ``NUMERIC(19,4)``. Was diese Spalte nicht exakt aufnimmt, lehnt
  ``speicherbar()`` ab, statt es der Datenbank zum stillen Runden zu überlassen.
"""

import re
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext

CENT = Decimal("0.01")

# Stellen für Zwischenergebnisse, die nicht endlich sind (etwa ein Zins mit Teiler 365).
# Weit mehr, als eine Rundung auf Cent oder ein auf sechs Stellen abgeschnittener Zins
# braucht: Liegt der exakte Wert eines Bruchs aus Cent-Beträgen, Sätzen mit zwei
# Nachkommastellen und Tagen nicht genau auf einer Rundungsgrenze, ist er mindestens etwa
# 10^-11 von ihr entfernt. Ein Fehler in der 50. Stelle kann die Rundung daher nie kippen.
RECHENGENAUIGKEIT = 50

# NUMERIC(19,4): vier Nachkommastellen, also höchstens 15 Stellen vor dem Komma.
SPEICHER_NACHKOMMASTELLEN = 4
SPEICHER_GRENZE = Decimal("1E15")
# NUMERIC(19,8) für Stückzahlen und Kurse von Wertpapieren (Fachkonzept 4.5, E-71).
STUECK_NACHKOMMASTELLEN = 8
STUECK_EINHEIT = Decimal("1E-8")
STUECK_GRENZE = Decimal("1E11")
# So viele geltende Stellen trägt eine Gleitkommazahl mit 64 Bit sicher; mehr speichert auch
# Excel nicht (Fachkonzept Kap. 8, E-79).
GLEITKOMMA_STELLEN = 15
_AB_HIER_GANZ = Decimal(10)
# Größter relativer Abstand, den das Speichern als Gleitkommazahl erzeugt.
_GLEITKOMMA_ABSTAND = Decimal(2) ** -52
# PostgreSQL liest für numeric höchstens 16383 Stellen nach dem Komma, auch wenn es nur Nullen
# sind (PostgreSQL-Doku, Kapitel 8.1, Tabelle 8.2); darüber hinaus 22003.
NUMERIC_STELLEN_NACH_KOMMA = 16383

# Kanonische Textform: optionales Minus, Ziffern, optional Punkt und Ziffern. Nur ASCII-Ziffern;
# \d passte auch auf andere Schriften, und Decimal() läse sie.
_KANONISCH = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_ROHWERT = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,30})?(?:[eE][+-]?[0-9]{1,3})?")


def betrag(wert: object) -> Decimal:
    """Betrag aus Text, ganzer Zahl oder ``Decimal`` erzeugen.

    Text muss kanonisch sein (``"125.30"``, ``"-0.01"``). Deutsche Schreibweise mit
    Komma übersetzt die Oberfläche, nicht der Kern.

    Raises:
        TypeError: bei jedem anderen Typ, insbesondere Fließkommazahlen und ``bool``.
        ValueError: bei nicht kanonischem Text oder nicht endlichen Werten.
    """
    if isinstance(wert, Decimal):
        ergebnis = wert
    elif isinstance(wert, int) and not isinstance(wert, bool):
        ergebnis = Decimal(wert)
    elif isinstance(wert, str):
        if not _KANONISCH.fullmatch(wert):
            msg = f"Betrag muss die Form '-123.45' haben, nicht {wert!r}."
            raise ValueError(msg)
        ergebnis = Decimal(wert)
    else:
        msg = f"Betrag nur aus str, int oder Decimal, nicht aus {type(wert).__name__}."
        raise TypeError(msg)
    _pruefe_endlich(ergebnis)
    return ergebnis


def runde_auf_cent(wert: Decimal) -> Decimal:
    """Kaufmännisch auf Cent runden (Fachkonzept 5.1).

    Ab einem halben Cent wird betragsmäßig aufgerundet, symmetrisch um null:
    ``0.005`` → ``0.01``, ``-0.005`` → ``-0.01``. Ein gerundetes ``-0.00``
    wird als ``0.00`` zurückgegeben.
    """
    _pruefe_endlich(wert)
    gerundet = wert.quantize(CENT, rounding=ROUND_HALF_UP)
    return gerundet.copy_abs() if gerundet.is_zero() else gerundet


def aus_gleitkomma(rohwert: str, stellen: int) -> Decimal:
    """Zahl, die ein anderes Programm als Gleitkommazahl gespeichert und als Text geschrieben hat
    (Fachkonzept Kap. 8, E-79); gelesen wird der Text.

    Auf die geltenden Stellen gerundet, fällt nur weg, was die binäre Speicherung hinzugefügt hat:
    ``0.30000000000000004`` war ``0.3``. ``stellen`` nennt die möglichen Nachkommastellen.

    Raises:
        ValueError: wenn der ursprüngliche Wert nicht eindeutig ist, weil die geltenden Stellen
            nicht bis zur letzten möglichen Nachkommastelle reichen oder dahinter noch etwas steht.
    """
    if _ROHWERT.fullmatch(rohwert):
        with localcontext(prec=GLEITKOMMA_STELLEN, rounding=ROUND_HALF_EVEN) as kontext:
            wert = kontext.create_decimal(rohwert)
        if wert.is_zero():
            return Decimal(0)
        with localcontext(prec=RECHENGENAUIGKEIT):
            nur_gespeichert = abs(Decimal(rohwert) / wert - 1) <= _GLEITKOMMA_ABSTAND
        if (
            nur_gespeichert
            and wert.adjusted() + 1 + stellen <= GLEITKOMMA_STELLEN
            and nachkommastellen(wert) <= stellen
        ):
            return ohne_nullen(wert)
    msg = "Der ursprüngliche Wert der Zahl ist nicht eindeutig."
    raise ValueError(msg)


def teile(zaehler: Decimal, nenner: Decimal) -> Decimal:
    """Genau teilen, ohne Rundung auf Cent (Fachkonzept 5.1: ohne Zwischenrundung).

    Gerechnet wird mit ``RECHENGENAUIGKEIT`` Stellen, unabhängig vom Decimal-Kontext des
    Aufrufers. Ist das Ergebnis endlich darstellbar, ist es exakt.

    Raises:
        ZeroDivisionError: bei ``nenner == 0``.
    """
    _pruefe_endlich(zaehler)
    _pruefe_endlich(nenner)
    if nenner.is_zero():
        msg = "Division durch null."
        raise ZeroDivisionError(msg)
    with localcontext(prec=RECHENGENAUIGKEIT, rounding=ROUND_HALF_EVEN):
        return zaehler / nenner


def multipliziere(*faktoren: Decimal) -> Decimal:
    """Genau malnehmen, ohne Rundung auf Cent, mit ``RECHENGENAUIGKEIT`` Stellen."""
    ergebnis = Decimal(1)
    with localcontext(prec=RECHENGENAUIGKEIT, rounding=ROUND_HALF_EVEN):
        for faktor in faktoren:
            _pruefe_endlich(faktor)
            ergebnis *= faktor
    return ergebnis


def runde_stueck(wert: Decimal) -> Decimal:
    """Stückzahl eines Wertpapiers kaufmännisch auf acht Nachkommastellen runden (Fachkonzept
    5.7)."""
    _pruefe_endlich(wert)
    with localcontext(prec=RECHENGENAUIGKEIT):
        return wert.quantize(STUECK_EINHEIT, rounding=ROUND_HALF_UP)


def runde_ungefaehr(wert: Decimal) -> Decimal:
    """Zahl für eine Anzeige, die „etwa“ sagt (Fachkonzept 5.7, E-81): ab zehn kaufmännisch auf eine
    ganze Zahl gerundet, darunter auf eine Nachkommastelle. Nie für eine weitere Rechnung."""
    _pruefe_endlich(wert)
    with localcontext(prec=RECHENGENAUIGKEIT):
        einheit = Decimal(1) if wert.copy_abs() >= _AB_HIER_GANZ else Decimal("0.1")
        return wert.quantize(einheit, rounding=ROUND_HALF_UP)


def runde(wert: Decimal, stellen: int) -> Decimal:
    """Kaufmännisch auf ``stellen`` Nachkommastellen runden, symmetrisch um null; ``-2`` rundet auf
    volle Hundert (Fachkonzept 5.7, E-82).

    Für Verhältnisse und Überschläge. Beträge rundet ``runde_auf_cent``. Aus ``-0.0`` wird ``0.0``.
    """
    _pruefe_endlich(wert)
    with localcontext(prec=RECHENGENAUIGKEIT):
        gerundet = wert.quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)
        if stellen < 0:
            gerundet = gerundet.quantize(Decimal(1))  # 1.2E+3 -> 1200, nur Nullen, rundet nie
    return gerundet.copy_abs() if gerundet.is_zero() else gerundet


def stueck_speicherbar(wert: Decimal) -> Decimal:
    """Zahl, die eine Spalte ``NUMERIC(19,8)`` exakt aufnimmt: Stückzahl, Kurs oder Verhältnis
    (Fachkonzept 4.5, E-71). Nichts wird gerundet.

    Raises:
        ValueError: bei nicht endlichen Werten, ab 10^11 und bei mehr als acht Nachkommastellen.
    """
    _pruefe_endlich(wert)
    if wert.copy_abs() >= STUECK_GRENZE:
        msg = "Die Zahl ist zu groß (höchstens elf Stellen vor dem Komma)."
        raise ValueError(msg)
    if nachkommastellen(wert) > STUECK_NACHKOMMASTELLEN:
        msg = "Die Zahl hat mehr als acht Nachkommastellen."
        raise ValueError(msg)
    return wert


def schneide_ab(wert: Decimal, stellen: int) -> Decimal:
    """Auf ``stellen`` Nachkommastellen abschneiden, Richtung null, nicht runden.

    Für den ungerundeten Zins im Rechenweg der Golden Files (Fachkonzept Kap. 12): Nur
    abgeschnitten zeigt der Wert, ob kaufmännisch auf- oder abgerundet wird.

    Raises:
        ValueError: bei negativer Stellenzahl.
    """
    _pruefe_endlich(wert)
    if stellen < 0:
        msg = "Stellen müssen mindestens null sein."
        raise ValueError(msg)
    with localcontext(prec=RECHENGENAUIGKEIT):
        return wert.quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_DOWN)


def als_text(wert: Decimal) -> str:
    """Betrag als Text für JSON: Festkomma, mindestens zwei Nachkommastellen.

    Es wird nicht gerundet; mehr als zwei Nachkommastellen bleiben erhalten.
    """
    _pruefe_endlich(wert)
    exponent = wert.as_tuple().exponent
    if isinstance(exponent, int) and exponent > -2:
        # Nur Nullen anhängen; Quantisieren auf mehr Stellen rundet nie.
        wert = wert.quantize(CENT)
    return format(wert, "f")


def als_euro_text(wert: Decimal) -> str:
    """Betrag in deutscher Schreibweise für Schreiben, z. B. ``1.234,56 €``.

    Zwischen Betrag und Währung steht ein geschütztes Leerzeichen (U+00A0), damit der Umbruch
    einer Zeile sie nicht trennt.

    Es wird nicht gerundet: Ein Betrag mit mehr als zwei Nachkommastellen (ohne abschließende
    Nullen) ist ein Fehler, damit ein Schreiben keinen anderen Betrag nennt als erfasst.
    """
    _pruefe_endlich(wert)
    if nachkommastellen(wert) > 2:
        msg = "Betrag hat mehr als zwei Nachkommastellen."
        raise ValueError(msg)
    text = als_text(ohne_nullen(wert))
    vorzeichen, text = ("-", text[1:]) if text.startswith("-") else ("", text)
    ganz, nachkomma = text.split(".")
    gruppen: list[str] = []
    while len(ganz) > 3:
        gruppen.insert(0, ganz[-3:])
        ganz = ganz[:-3]
    gruppen.insert(0, ganz)
    return f"{vorzeichen}{'.'.join(gruppen)},{nachkomma}\u00a0€"


def ohne_nullen(wert: Decimal) -> Decimal:
    """Abschließende Nullen nach dem Komma entfernen; der Wert bleibt exakt gleich.

    ``1000.0000`` aus einer Spalte ``NUMERIC(19,4)`` wird ``1000``, ``35.6600`` wird ``35.66``.
    Zusammen mit ``als_text`` ergibt das ``"1000.00"`` und ``"35.66"``.

    Raises:
        ValueError: bei NaN oder Unendlich.
    """
    _pruefe_endlich(wert)
    with localcontext(prec=RECHENGENAUIGKEIT):
        gekuerzt = wert.normalize()
    if gekuerzt != wert:  # nur bei mehr Stellen als RECHENGENAUIGKEIT
        msg = "Der Betrag hat mehr Stellen als die Rechengenauigkeit."
        raise ValueError(msg)
    exponent = gekuerzt.as_tuple().exponent
    if isinstance(exponent, int) and exponent > 0:
        gekuerzt = gekuerzt.quantize(Decimal(1))  # 1E+3 -> 1000, nur Nullen, rundet nie
    return gekuerzt


def speicherbar(wert: object) -> Decimal:
    """Betrag, den eine Spalte ``NUMERIC(19,4)`` exakt aufnimmt; nichts wird gerundet.

    PostgreSQL rundet zusätzliche Nachkommastellen beim Speichern still, und kein Trigger
    sieht den ursprünglichen Wert. Deshalb prüft die Anwendung vorher. Geprüft wird
    wertbezogen: ``1.00000`` ist zulässig, ``1.00005`` nicht.

    Geprüft wird ohne Decimal-Kontext: ``copy_abs()``, Vergleiche und ``as_tuple()`` sind
    exakt, ``abs()`` und ``%`` dagegen runden auf die Genauigkeit des Kontexts und laufen bei
    extremen Exponenten über oder unter.

    Die Meldungen nennen den Betrag nicht, auch nicht in einer verketteten Ausnahme, weil
    sie in Logs landen können.

    Raises:
        TypeError: wie ``betrag()``.
        ValueError: bei ungültigem Text oder nicht endlichen Werten, bei Beträgen ab 10^15,
            bei mehr als vier Nachkommastellen und bei mehr als 16383 Stellen nach dem Komma,
            auch wenn es Nullen sind.
    """
    try:
        ergebnis = betrag(wert)
    except ValueError:
        msg = "Betrag muss eine endliche Zahl in der Form '-123.45' sein."
        raise ValueError(msg) from None
    if ergebnis.copy_abs() >= SPEICHER_GRENZE:
        msg = "Betrag ist für NUMERIC(19,4) zu groß (höchstens 15 Stellen vor dem Komma)."
        raise ValueError(msg)
    # Danach hat der Wert höchstens 15 + 16383 Ziffern; das begrenzt auch die Prüfung unten.
    exponent = ergebnis.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -NUMERIC_STELLEN_NACH_KOMMA:
        msg = "Betrag hat mehr Nachkommastellen, als PostgreSQL liest (16383, auch Nullen)."
        raise ValueError(msg)
    if nachkommastellen(ergebnis) > SPEICHER_NACHKOMMASTELLEN:
        msg = "Betrag hat mehr als vier Nachkommastellen; NUMERIC(19,4) würde ihn runden."
        raise ValueError(msg)
    return ergebnis


def nachkommastellen(wert: Decimal) -> int:
    """Zahl der Nachkommastellen ohne abschließende Nullen: ``1.2300`` hat zwei, ``0E-9`` keine."""
    _, ziffern, exponent = wert.as_tuple()
    if not isinstance(exponent, int):  # nur bei nicht endlichen Werten, die betrag() ablehnt
        msg = "Betrag muss endlich sein."
        raise ValueError(msg)
    signifikant = len(ziffern)
    while signifikant and ziffern[signifikant - 1] == 0:
        signifikant -= 1
    if not signifikant:
        return 0
    return max(0, -(exponent + len(ziffern) - signifikant))


def _pruefe_endlich(wert: Decimal) -> None:
    if not wert.is_finite():
        msg = f"Betrag muss endlich sein, nicht {wert}."
        raise ValueError(msg)
