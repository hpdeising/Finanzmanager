# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse in fremder Währung in Euro umrechnen (Fachkonzept Kap. 5.7; E-75).

Reine Rechnung ohne Netz und ohne Datenbank. Der Referenzkurs der EZB nennt Einheiten der Währung
je Euro; der Kurs in Euro ist deshalb der Kurs der Quelle geteilt durch ihn. Gerundet wird einmal
am Ende.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.kern.geld import WAEHRUNGEN, ist_waehrung, multipliziere, runde_stueck, teile
from app.kern.wechselkurse import FRIST, Kursbuch, Referenzkurse
from app.kern.zeit import datum_text
from app.module.depot.bestand import AbgerufenerKurs, Umrechnung
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError

# Untereinheiten: Währung des Referenzkurses und Teiler. Belegt ist nur „GBX“, Stand 27.12.2026:
# https://eodhd.com/financial-apis/api-splits-dividends („London tickers are quoted in pence […] the
# Fundamentals API reports their currency as GBX“).
UNTEREINHEITEN: Final[dict[str, tuple[str, Decimal]]] = {"GBX": ("GBP", Decimal(100))}
OHNE_EIGENE: Final = Kursbuch()
_NAMEN: Final = {"GBX": "Britische Pence"}


def gepruefte_waehrung(roh: str | None) -> str:
    """Kürzel in Großbuchstaben. Ein unbekanntes lehnt das Programm ab: Es könnte eine
    Untereinheit sein. Gemischte Schreibweisen gelten als unbekannt: ``GBp`` heißt
    mancherorts Pence und würde als ``GBP`` hundertmal zu hoch gerechnet.

    Raises:
        KursabrufError: bei jedem Kürzel, das das Programm nicht kennt.
    """
    kuerzel = roh or ""
    gross = kuerzel.upper()
    if not (gross in UNTEREINHEITEN or ist_waehrung(gross)) or kuerzel not in {
        gross,
        gross.lower(),
    }:
        raise KursabrufError(Abrufart.WAEHRUNG, waehrung=kuerzel)
    return gross


def waehrungsname(waehrung: str) -> str:
    """``US-Dollar (USD)``"""
    name = _NAMEN[waehrung] if waehrung in _NAMEN else WAEHRUNGEN[waehrung][0]
    return f"{name} ({waehrung})"


def referenzwaehrung(waehrung: str) -> str:
    """Die Währung, deren Referenzkurs gilt: für ``GBX`` das Pfund."""
    return UNTEREINHEITEN.get(waehrung, (waehrung, Decimal(1)))[0]


def rechne_um(
    kurs: Decimal,
    waehrung: str,
    tag: date,
    referenz: Referenzkurse,
    eigene: Kursbuch = OHNE_EIGENE,
) -> Umrechnung | None:
    """Referenzkurs für einen Kurs in fremder Währung; ``None``, solange Referenzkurse fehlen.

    Es gilt der des Kurstags, sonst der letzte davor, höchstens ``FRIST`` alt. Ist seit dem Kurstag
    noch keiner erschienen, ist die Umrechnung vorläufig; das gilt nur, wenn heute geladen wurde.

    Veröffentlicht die EZB für die Währung keinen, gilt der letzte eigene der Person bis zum
    Kurstag, gleich wie alt (E-81).

    Raises:
        KursabrufError: wenn es beides nicht gibt.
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
    eigener = eigene.eigener_kurs(gesucht, tag)
    if eigener is not None:
        return Umrechnung(kurs, waehrung, eigener.kurs, eigener.tag, eigener=True)
    raise KursabrufError(
        Abrufart.REFERENZKURS, waehrung=waehrungsname(gesucht), tag=datum_text(tag)
    )


def in_euro(umrechnung: Umrechnung, *, vorlaeufig: bool) -> AbgerufenerKurs:
    """Kurs in Euro auf acht Nachkommastellen. ``vorlaeufig`` gilt dem Kurs der Quelle selbst."""
    teiler = UNTEREINHEITEN.get(umrechnung.waehrung, ("", Decimal(1)))[1]
    euro = teile(umrechnung.kurs, multipliziere(umrechnung.referenzkurs, teiler))
    return AbgerufenerKurs(runde_stueck(euro), vorlaeufig=vorlaeufig, umrechnung=umrechnung)
