# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Modul Konten anderen Modulen über den Kern mitteilt (Fachkonzept Kap. 4.6, 10; E-68,
E-72): Vermögenslage und Geldbestände der Konten, die die Person sieht.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.austausch import (
    GELDBESTAENDE,
    LAGEN,
    Blick,
    Geldbestand,
    Geldquelle,
    Lage,
    Lagequelle,
)
from app.kern.geld import EURO
from app.kern.zeit import datum_text
from app.module.konten.konten import Kontodaten, kontenliste

OHNE_NAMEN = "Konto, Name nicht lesbar"
NICHT_ZUGEORDNET: Final = "Noch nicht zugeordnet"
REST: Final = "rest"
"""Endung der Kennung von „noch nicht zugeordnet“; gespeicherte Auswahlen und Migration 0064 nennen
sie."""


def _konten(blick: Blick, stichtag: date) -> list[Kontodaten]:
    return kontenliste(blick.session, person=blick.person, bund=blick.bund, stichtag=stichtag)


def lage(blick: Blick, stichtag: date) -> Lage | None:
    """Summe aller Stände in Euro; ohne Konto ``None``. Ein offener Betrag einer Karte ist
    negativ."""
    konten = _konten(blick, stichtag)
    if not konten:
        return None
    hinweise: list[str] = []
    if dubletten := sum(k.moegliche_dubletten for k in konten):
        hinweise.append(
            "1 mögliche Dublette zählt nicht mit"
            if dubletten == 1
            else f"{dubletten} mögliche Dubletten zählen nicht mit"
        )
    if ohne := sum(k.bekannt_am is None and not k.topf for k in konten):
        hinweise.append(
            "bei 1 Konto fehlt der Kontostand"
            if ohne == 1
            else f"bei {ohne} Konten fehlt der Kontostand"
        )
    betraege = [k.stand_in_euro for k in konten]
    if ohne_kurs := betraege.count(None):
        hinweise.append(
            "bei 1 Konto fehlt der Wechselkurs"
            if ohne_kurs == 1
            else f"bei {ohne_kurs} Konten fehlt der Wechselkurs"
        )
    if tage := {k.umrechnung.tag for k in konten if k.umrechnung is not None and k.stand}:
        von, bis = datum_text(min(tage)), datum_text(max(tage))
        hinweise.append(
            f"umgerechnet zum Kurs vom {von}"
            if von == bis
            else f"umgerechnet zu Kursen vom {von} bis {bis}"
        )
    return Lage(
        sum((b for b in betraege if b is not None), Decimal(0)), ", ".join(hinweise) or None
    )


def _bezeichnung(konto: Kontodaten, darueber: Kontodaten | None) -> str:
    """Ohne angegebenen Stand steht das dabei: Der Startbestand stimmt sonst unbemerkt nicht. Ein
    Topf nennt sein Konto, dessen Stand auch für ihn gilt."""
    name = konto.name or OHNE_NAMEN
    if darueber is not None:
        name = f"{darueber.name or OHNE_NAMEN}: {name}"
        konto = replace(konto, bekannt_am=darueber.bekannt_am)
    if konto.waehrung != EURO:
        name = f"{name} ({konto.waehrung})"
    return name if konto.bekannt_am is not None else f"{name} (Kontostand nicht angegeben)"


def geldbestaende(
    blick: Blick, stichtag: date, gewaehlt: Collection[str]
) -> tuple[Geldbestand, ...]:
    """Je offenem Konto ein Bestand mit dem ganzen Kontostand, aus dem die Liquidität ihren
    Startbestand wählt (E-69, E-78). Töpfe und „noch nicht zugeordnet“ sind Teile davon."""
    konten = _konten(blick, stichtag)
    toepfe: dict[uuid.UUID, list[Kontodaten]] = defaultdict(list)
    for k in konten:
        if k.topf and k.hauptkonto_id is not None and k.geschlossen_am is None:
            toepfe[k.hauptkonto_id].append(k)
    return tuple(
        bestand
        for k in konten
        if not k.topf and k.geschlossen_am is None
        for bestand in _bestaende(k, toepfe[k.id], gewaehlt)
    )


def _bestaende(
    konto: Kontodaten, toepfe: Sequence[Kontodaten], gewaehlt: Collection[str]
) -> list[Geldbestand]:
    """Das Konto und seine Teile. „Noch nicht zugeordnet“ steht nur dabei, wenn dort Geld liegt
    oder die Person es schon gewählt hat."""
    kennung = str(konto.id)
    teile = [
        Geldbestand(
            str(t.id), _bezeichnung(t, konto), t.stand_in_euro, t.stand_unklar, teil_von=kennung
        )
        for t in toepfe
    ]
    teile.sort(key=lambda t: t.bezeichnung.casefold())
    rest = f"{kennung}:{REST}"
    if rest in gewaehlt or (toepfe and konto.stand > 0):
        teile.append(
            Geldbestand(
                rest,
                _bezeichnung(replace(konto, name=NICHT_ZUGEORDNET), konto),
                konto.stand_in_euro,
                unklar=any(t.stand_unklar for t in toepfe),
                teil_von=kennung,
            )
        )
    name = _bezeichnung(konto, None)
    ganzes = Geldbestand(
        kennung, f"{name}, mit allen Töpfen" if teile else name, konto.kontostand_in_euro
    )
    return [ganzes, *teile]


LAGEN.melde_an(Lagequelle("konten.guthaben", "Konten", 10, lage))
GELDBESTAENDE.melde_an(Geldquelle("konten.konto", "Konten", 10, geldbestaende))
