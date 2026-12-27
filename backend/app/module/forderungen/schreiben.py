# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zahlungserinnerung und Forderungsaufstellung (Fachkonzept Kap. 9, E-70).

Beide Schreiben nennen nur, was erfasst und berechnet ist: keine Norm, keine Drohung, keine
rechtliche Bewertung. Das Deckblatt „Vor Versand prüfen“ gehört nicht zum Schreiben (P-09).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import groupby
from typing import Final

from app.kern.dokumente import (
    REGISTER,
    AngabeUngueltigError,
    Postanschrift,
    Vorlage,
    fuelle_vorlage,
    pruefe_anschrift,
    pruefe_zeile,
)
from app.kern.geld import als_euro_text, ohne_nullen
from app.kern.zeit import datum_text
from app.module.forderungen.fehler import EingabeUngueltigError, NichtMoeglichError
from app.module.forderungen.inhalt import Inhalt
from app.rechenwerk import Gruppe
from app.rechenwerk.berechnung import Ergebnis

ERINNERUNG: Final = "F-01"
AUFSTELLUNG: Final = "F-02"
VORLAGEN: Final = {
    ERINNERUNG: Vorlage("forderungen.f01", "Zahlungserinnerung", "forderungen/F-01.docx"),
    AUFSTELLUNG: Vorlage("forderungen.f02", "Forderungsaufstellung", "forderungen/F-02.docx"),
}
GRUPPENNAME: Final = {
    Gruppe.KOSTEN: "Kosten",
    Gruppe.ZINSEN: "Zinsen",
    Gruppe.HAUPTFORDERUNG: "Hauptforderung",
}

for _vorlage in VORLAGEN.values():
    REGISTER.melde_an(_vorlage)


@dataclass(frozen=True, slots=True)
class Schreibenangaben:
    """Was der Nutzer je Schreiben angibt; ``zahlungsweg`` etwa Name und IBAN seines Kontos."""

    absender: Postanschrift = field(repr=False)
    empfaenger: Postanschrift = field(repr=False)
    zahlbar_bis: date | None = None
    zahlungsweg: str | None = field(default=None, repr=False)


def _prozent(satz: Decimal) -> str:
    return f"{ohne_nullen(satz):f}".replace(".", ",") + " %"


def _name(inhalt: Inhalt, kennung: str) -> str:
    """Bezeichnung des Nutzers, sonst die Kennung des Programms."""
    return next(
        (b.bezeichnung for b in inhalt.bestandteile if b.kennung == kennung and b.bezeichnung),
        kennung,
    )


def _bestandteile(inhalt: Inhalt, stichtag: date) -> list[str]:
    zeilen: list[str] = []
    for teil in inhalt.geltende_teile:
        if teil.entstanden_am is not None and teil.entstanden_am > stichtag:
            continue
        seit = "" if teil.entstanden_am is None else f" vom {datum_text(teil.entstanden_am)}"
        zeilen.append(f"{_name(inhalt, teil.kennung)}{seit}: {als_euro_text(teil.betrag)}")
    return zeilen


def _zinsen(inhalt: Inhalt, ergebnis: Ergebnis) -> list[str]:
    return [
        f"{_name(inhalt, a.bestandteil)}, {datum_text(a.von)} bis {datum_text(a.bis)}, "
        f"{_prozent(a.satz)} auf {als_euro_text(a.basis)}: {als_euro_text(a.zins)}"
        for a in ergebnis.abschnitte
    ]


def _zahlungen(ergebnis: Ergebnis) -> list[str]:
    zeilen: list[str] = []
    for _, gruppe in groupby(ergebnis.anrechnungen, key=lambda z: id(z.zahlung)):
        teile = list(gruppe)
        je_gruppe: dict[Gruppe, Decimal] = defaultdict(Decimal)
        for zeile in teile:
            if zeile.gruppe is not None:
                je_gruppe[zeile.gruppe] += zeile.angerechnet
        zahlung = teile[0].zahlung
        davon = ", ".join(
            f"{GRUPPENNAME[g]} {als_euro_text(je_gruppe[g])}"
            for g in GRUPPENNAME
            if je_gruppe.get(g)
        )
        text = f"{datum_text(zahlung.datum)}: {als_euro_text(zahlung.betrag)}"
        zeilen.append(f"{text}, angerechnet auf {davon}" if davon else text)
    return zeilen


def _verzichte(ergebnis: Ergebnis) -> list[str]:
    return [
        f"{datum_text(w.erlass.datum)}: {als_euro_text(w.erlassen)}"
        for w in ergebnis.erlasswirkungen
        if w.erlassen > 0
    ]


def kontext(
    nummer: str,
    *,
    inhalt: Inhalt,
    ergebnis: Ergebnis,
    stichtag: date,
    heute: date,
    angaben: Schreibenangaben,
) -> dict[str, object]:
    """Werte aller Platzhalter des Schreibens.

    Raises:
        EingabeUngueltigError: bei ungültigen Angaben.
        NichtMoeglichError: wenn für eine Zahlungserinnerung nichts offen ist oder die
            Bezeichnung der Forderung nicht lesbar ist.
    """
    try:
        absender = pruefe_anschrift(angaben.absender, "Absender")
        empfaenger = pruefe_anschrift(angaben.empfaenger, "Empfänger")
        zahlungsweg = pruefe_zeile(angaben.zahlungsweg or "", "Zahlung an")
    except AngabeUngueltigError as fehler:
        raise EingabeUngueltigError(str(fehler)) from None
    if not absender.ort:
        msg = "Absender: Ort fehlt; er steht vor dem Datum."
        raise EingabeUngueltigError(msg)
    if inhalt.bezeichnung is None or any(b.nicht_lesbar for b in inhalt.bestandteile):
        msg = (
            "Ein Text der Forderung ist nicht lesbar; deshalb entsteht kein Schreiben. Gib den "
            "Text in der Forderung neu ein."
        )
        raise NichtMoeglichError(msg)
    if nummer == ERINNERUNG and ergebnis.gesamt <= 0:
        msg = (
            "Zum Stichtag ist nichts offen; deshalb entsteht keine Zahlungserinnerung. Prüfe den "
            "Stichtag."
        )
        raise NichtMoeglichError(msg)
    return {
        "absender": absender.mehrzeilig(),
        "absender_name": absender.name,
        "empfaenger": empfaenger.mehrzeilig(),
        "ort": absender.ort,
        "datum": datum_text(heute),
        "stichtag": datum_text(stichtag),
        "bezeichnung": inhalt.bezeichnung,
        "rechtsgrund": inhalt.rechtsgrund or "",
        "zahlbar_bis": "" if angaben.zahlbar_bis is None else datum_text(angaben.zahlbar_bis),
        "zahlungsweg": zahlungsweg,
        "bestandteile": _bestandteile(inhalt, stichtag),
        "zinszeilen": _zinsen(inhalt, ergebnis),
        "zahlungen": _zahlungen(ergebnis),
        "verzichte": _verzichte(ergebnis),
        "hauptforderung": als_euro_text(ergebnis.hauptforderung),
        "zinsen": als_euro_text(ergebnis.zinsen),
        "kosten": als_euro_text(ergebnis.kosten),
        "offen": als_euro_text(ergebnis.gesamt),
        "ueberzahlung": als_euro_text(ergebnis.ueberzahlung) if ergebnis.ueberzahlung > 0 else "",
    }


def als_word(nummer: str, werte: dict[str, object]) -> bytes:
    """Das Schreiben als Word-Dokument; es entsteht nur im Speicher."""
    return fuelle_vorlage(VORLAGEN[nummer].pfad(), werte)
