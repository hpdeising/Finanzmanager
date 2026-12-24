# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Modul Konten anderen Modulen über den Kern mitteilt (Fachkonzept Kap. 4.6, 10; E-68,
E-72): Vermögenslage und Geldbestände der Konten, die die Person sieht.
"""

from datetime import date
from decimal import Decimal

from app.kern.austausch import (
    GELDBESTAENDE,
    LAGEN,
    Blick,
    Geldbestand,
    Geldquelle,
    Lage,
    Lagequelle,
)
from app.module.konten.konten import Kontodaten, kontenliste

OHNE_NAMEN = "Konto, Name nicht lesbar"


def _konten(blick: Blick, stichtag: date) -> list[Kontodaten]:
    return kontenliste(blick.session, person=blick.person, bund=blick.bund, stichtag=stichtag)


def lage(blick: Blick, stichtag: date) -> Lage | None:
    """Summe aller Stände; ohne Konto ``None``. Ein offener Betrag einer Karte ist negativ."""
    konten = _konten(blick, stichtag)
    if not konten:
        return None
    dubletten = sum(k.moegliche_dubletten for k in konten)
    hinweis = None
    if dubletten:
        hinweis = (
            "1 mögliche Dublette zählt nicht mit"
            if dubletten == 1
            else f"{dubletten} mögliche Dubletten zählen nicht mit"
        )
    return Lage(sum((k.stand for k in konten), Decimal(0)), hinweis)


def geldbestaende(blick: Blick, stichtag: date) -> tuple[Geldbestand, ...]:
    """Je offenem Konto ein Bestand, aus dem die Liquidität ihren Startbestand wählt (E-69)."""
    return tuple(
        Geldbestand(str(k.id), k.name or OHNE_NAMEN, k.stand)
        for k in _konten(blick, stichtag)
        if k.geschlossen_am is None
    )


LAGEN.melde_an(Lagequelle("konten.guthaben", "Konten", 10, lage))
GELDBESTAENDE.melde_an(Geldquelle("konten.konto", "Konten", 10, geldbestaende))
