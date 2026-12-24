# SPDX-License-Identifier: AGPL-3.0-or-later
"""Posten aus Regelzahlungen vorschlagen (Fachkonzept Kap. 4.6, 5.6; E-69, E-72).

Vorgeschlagen wird nur, was nicht schon als Posten eingetragen ist und nicht schon aus dem
Zahlungsplan eines Moduls kommt. Gespeichert wird nichts, auch kein abgelehnter Vorschlag.
"""

from dataclasses import dataclass

from app.kern.austausch import REGELZAHLUNGEN, ZAHLUNGSPLAENE, Blick, Regelzahlung
from app.kern.zeit import heute
from app.module.liquiditaet.posten import Postendaten, posten
from app.module.liquiditaet.rechnung import RICHTUNG
from app.module.liquiditaet.vorschau import zeitraum


@dataclass(frozen=True, slots=True)
class Postenvorschlag:
    quelle_name: str
    zahlung: Regelzahlung


def postenvorschlaege(blick: Blick) -> list[Postenvorschlag]:
    """Regelzahlungen aller Quellen, die in der Vorschau der Person noch fehlen."""
    stichtag = heute()
    gefunden = [
        Postenvorschlag(quelle.name, zahlung)
        for quelle in REGELZAHLUNGEN.alle()
        for zahlung in quelle.lies(blick, stichtag)
    ]
    if not gefunden:
        return []
    eigene = posten(blick.session, person=blick.person, bund=blick.bund)
    geplant = {
        (z.richtung, z.betrag)
        for plan in ZAHLUNGSPLAENE.alle()
        for z in plan.lies(blick, *zeitraum(stichtag))
    }
    return [
        v
        for v in gefunden
        if (v.zahlung.richtung, v.zahlung.betrag) not in geplant
        and not any(_ist_eingetragen(v.zahlung, p) for p in eigene)
    ]


def _ist_eingetragen(zahlung: Regelzahlung, p: Postendaten) -> bool:
    """Gleiche Richtung und gleicher Rhythmus, dazu derselbe Betrag oder dieselbe Bezeichnung."""
    return (
        p.richtung is RICHTUNG[zahlung.richtung]
        and p.rhythmus is zahlung.rhythmus
        and (
            p.betrag == zahlung.betrag
            or (p.bezeichnung or "").casefold() == zahlung.bezeichnung.casefold()
        )
    )
