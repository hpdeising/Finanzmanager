# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederkehrende Umsätze erkennen (Fachkonzept Kap. 8; E-68).

Maßgeblich sind Gegenüber, Richtung, Abstand und Betrag. Gespeichert wird nichts; was erkannt ist,
geht über den Kern als Vorschlag an die Liquidität (Kap. 4.6), Beträge dann in Euro (E-77).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Final

from sqlalchemy import select

from app.kern.austausch import REGELZAHLUNGEN, Blick, Regelquelle, Regelzahlung, Zahlungsrichtung
from app.kern.geld import EURO
from app.kern.rhythmus import Rhythmus
from app.kern.texte import NICHT_LESBAR, lies_texte
from app.kern.wechselkurse import lade_kursbuch
from app.kern.zeit import monate_spaeter
from app.module.konten.db import Bankkonto, Kontotyp, Umsatzstand, UmsatzZeile
from app.module.konten.db.texte import UMSATZ
from app.module.konten.kategorien import zugeordnet

ZEITRAUM_MONATE: Final = 26
"""So weit zurück wird gelesen: genug für zwei jährliche Zahlungen mit etwas Verzug."""
NACHFRIST: Final = timedelta(days=7)
"""So lange nach dem spätesten nächsten Tag gilt eine Reihe noch als laufend."""


@dataclass(frozen=True, slots=True)
class _Takt:
    """Tage zwischen zwei Zahlungen, mit Spielraum für Wochenenden und Feiertage."""

    mindestens: int
    hoechstens: int
    male: int


# Kürzester und längster Abstand im Kalender, je drei Tage Spielraum.
TAKTE: Final = {
    Rhythmus.MONATLICH: _Takt(25, 34, 3),
    Rhythmus.VIERTELJAEHRLICH: _Takt(86, 95, 3),
    Rhythmus.HALBJAEHRLICH: _Takt(178, 187, 2),
    Rhythmus.JAEHRLICH: _Takt(362, 369, 2),
}


@dataclass(frozen=True, slots=True)
class Eintrag:
    """Ein Umsatz; Eingänge positiv, Ausgänge negativ."""

    tag: date
    betrag: Decimal
    gegenueber: str


def erkenne(umsaetze: Iterable[Eintrag], stichtag: date) -> tuple[Regelzahlung, ...]:
    """Reihen mit gleichem Gegenüber, gleicher Richtung und gleichmäßigem Abstand.

    Passt die ganze Reihe eines Gegenübers, gilt sie, auch mit schwankendem Betrag. Sonst zählt
    jeder Betrag für sich; so bleiben zwei Verträge beim selben Anbieter getrennt. Größte Beträge
    zuerst.
    """
    gruppen: dict[tuple[str, bool], list[Eintrag]] = defaultdict(list)
    for u in sorted(umsaetze, key=lambda u: u.tag):
        name = " ".join(u.gegenueber.split())
        if name:
            gruppen[name.casefold(), u.betrag > 0].append(Eintrag(u.tag, u.betrag, name))
    gefunden: list[Regelzahlung] = []
    for gruppe in gruppen.values():
        ganz = _reihe(gruppe, stichtag)
        if ganz is not None:
            gefunden.append(ganz)
            continue
        for betrag in {u.betrag for u in gruppe}:
            gleiche = _reihe([u for u in gruppe if u.betrag == betrag], stichtag)
            if gleiche is not None:
                gefunden.append(gleiche)
    return tuple(sorted(gefunden, key=_groesste_zuerst))


def _groesste_zuerst(zahlung: Regelzahlung) -> tuple[Decimal, str]:
    return -zahlung.betrag, zahlung.bezeichnung


def _reihe(umsaetze: Sequence[Eintrag], stichtag: date) -> Regelzahlung | None:
    """Die letzten Umsätze als Regelzahlung, wenn ihr Abstand zu einem Rhythmus passt."""
    for rhythmus, takt in TAKTE.items():
        letzte = umsaetze[-takt.male :]
        if len(letzte) < takt.male:
            continue
        zuletzt = letzte[-1]
        schwankt = len({u.betrag for u in letzte}) > 1
        if (
            all(takt.mindestens <= (b.tag - a.tag).days <= takt.hoechstens
                for a, b in pairwise(letzte))
            and stichtag <= zuletzt.tag + timedelta(days=takt.hoechstens) + NACHFRIST
            and not (schwankt and takt.male < 3)
            and all(abs(u.betrag - zuletzt.betrag) * 4 <= abs(zuletzt.betrag) for u in letzte)
        ):  # fmt: skip
            return Regelzahlung(
                bezeichnung=zuletzt.gegenueber,
                richtung=(
                    Zahlungsrichtung.EINGANG if zuletzt.betrag > 0 else Zahlungsrichtung.AUSGANG
                ),
                betrag=abs(zuletzt.betrag),
                rhythmus=rhythmus,
                zuletzt=zuletzt.tag,
                schwankt=schwankt,
            )
    return None


def regelzahlungen(blick: Blick, stichtag: date) -> tuple[Regelzahlung, ...]:
    """Aus den eigenen Konten; ohne Umbuchungen und ohne, was zu einem anderen Modul gehört.

    Ein Geldmarktfonds zahlt täglich Zinsen; daraus wird keine Regelzahlung (Kap. 5.11, E-84).

    Verglichen wird je Währung. In Euro schwankt ein Betrag in fremder Währung immer.
    """
    zeilen = blick.session.execute(
        select(UmsatzZeile, Bankkonto.waehrung)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(
            Bankkonto.eigentuemer_id == blick.person.benutzer_id,
            Bankkonto.art != Kontotyp.GELDMARKTFONDS.value,
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            UmsatzZeile.buchungstag.between(monate_spaeter(stichtag, -ZEITRAUM_MONATE), stichtag),
            UmsatzZeile.gegenueber.is_not(None),
            ~zugeordnet(),
        )
    )
    eintraege: dict[str, list[Eintrag]] = defaultdict(list)
    for zeile, waehrung in zeilen:
        name = lies_texte(blick.bund, UMSATZ, zeile)["gegenueber"]
        if name is not None and name is not NICHT_LESBAR:
            eintraege[waehrung].append(Eintrag(zeile.buchungstag, zeile.betrag, name))
    kursbuch = lade_kursbuch(
        blick.session, blick.person.benutzer_id, dict.fromkeys(eintraege, stichtag)
    )
    gefunden: list[Regelzahlung] = []
    for waehrung, umsaetze in eintraege.items():
        for zahlung in erkenne(umsaetze, stichtag):
            if waehrung == EURO:
                gefunden.append(zahlung)
            elif euro := kursbuch.in_euro(zahlung.betrag, waehrung, stichtag):
                gefunden.append(replace(zahlung, betrag=euro, schwankt=True))
    return tuple(sorted(gefunden, key=_groesste_zuerst))


REGELZAHLUNGEN.melde_an(Regelquelle("konten.umsaetze", "Konten", 10, regelzahlungen))
