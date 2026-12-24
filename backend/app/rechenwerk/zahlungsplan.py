# SPDX-License-Identifier: AGPL-3.0-or-later
"""Künftige Raten und Vergleichszahlungen (Fachkonzept Kap. 4.6, 5.6; E-69, E-72).

Reine Rechnung für den Zahlungsplan. Ein Ratenplan und ein Vergleich nennen keinen Rhythmus und
keinen Zahltag. Annahme: Eine Rate ist monatlich am Kalendertag der Vereinbarung fällig, zuerst
einen Monat danach.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import count

from app.kern.zeit import monate_spaeter
from app.rechenwerk.begriffe import Ereignistyp
from app.rechenwerk.eingaben import Ereignis, Zahlung


@dataclass(frozen=True, slots=True)
class Planzahlung:
    tag: date
    betrag: Decimal


def laufende_rate(ratenplan: Sequence[Ereignis], tag: date) -> Decimal | None:
    """Rate des Ratenplans, der am ``tag`` läuft (Entscheidung vom 29.11.2026).

    Ist das maßgebliche Ereignis eine Vereinbarung, gilt ihre Rate; sonst läuft kein Plan.
    """
    vereinbart = laufender_ratenplan(ratenplan, tag)
    return None if vereinbart is None else vereinbart.rate


def laufender_ratenplan(ereignisse: Sequence[Ereignis], tag: date) -> Ereignis | None:
    """Das ``ratenplan_vereinbart``, das am ``tag`` gilt; sonst ``None``.

    Maßgeblich ist das letzte Ereignis ``ratenplan_vereinbart`` oder ``ratenplan_beendet`` bis
    einschließlich ``tag``. Ereignisse anderer Typen und ohne Datum zählen nicht.
    """
    letztes = None
    for ereignis in ereignisse:
        if (
            ereignis.typ in (Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.RATENPLAN_BEENDET)
            and ereignis.datum is not None
            and ereignis.datum <= tag
        ):
            letztes = ereignis
    if letztes is None or letztes.typ is not Ereignistyp.RATENPLAN_VEREINBART:
        return None
    return letztes


def _faelligkeiten(vereinbart_am: date, von: date, bis: date) -> Iterator[date]:
    for monat in count(1):
        tag = monate_spaeter(vereinbart_am, monat)
        if tag > bis:
            return
        if tag >= von:
            yield tag


def _im_monat_gezahlt(zahlungen: Sequence[Zahlung], tag: date) -> Decimal:
    return sum(
        (z.betrag for z in zahlungen if (z.datum.year, z.datum.month) == (tag.year, tag.month)),
        Decimal(0),
    )


def _raten(
    rate: Decimal,
    offen: Decimal | None,
    tage: Iterator[date],
    zahlungen: Sequence[Zahlung],
) -> Iterator[Planzahlung]:
    """Raten an ``tage``, bis ``offen`` erreicht ist; die letzte kann kleiner sein.

    Eine Rate entfällt, wenn in ihrem Monat schon mindestens so viel gezahlt ist.
    """
    for tag in tage:
        if offen is not None and offen <= 0:
            return
        if _im_monat_gezahlt(zahlungen, tag) >= rate:
            continue
        betrag = rate if offen is None else min(rate, offen)
        yield Planzahlung(tag, betrag)
        if offen is not None:
            offen -= betrag


def plan_der_raten(
    *,
    vereinbart_am: date,
    rate: Decimal,
    restschuld: Decimal | None,
    zahlungen: Sequence[Zahlung],
    von: date,
    bis: date,
) -> tuple[Planzahlung, ...]:
    """Raten eines laufenden Ratenplans, höchstens bis zur heutigen Restschuld.

    Künftige Zinsen zählen nicht mit; ohne berechnete Restschuld laufen die Raten bis ``bis``.
    """
    return tuple(_raten(rate, restschuld, _faelligkeiten(vereinbart_am, von, bis), zahlungen))


def plan_des_vergleichs(
    vergleich: Ereignis, zahlungen: Sequence[Zahlung], *, von: date, bis: date
) -> tuple[Planzahlung, ...]:
    """Was vom Vergleichsbetrag noch zu zahlen ist (E-58).

    Mit Rate monatlich, der Rest an ``zahlbar_bis``; ohne Rate alles an diesem Tag. Ist er schon
    vorbei, ist der Rest am ersten Tag des Zeitraums fällig.
    """
    if vergleich.datum is None or vergleich.betrag is None or vergleich.zahlbar_bis is None:
        return ()
    seither = [z for z in zahlungen if z.datum >= vergleich.datum]
    offen = vergleich.betrag - sum((z.betrag for z in seither), Decimal(0))
    ende = max(vergleich.zahlbar_bis, von)
    plan: list[Planzahlung] = []
    if vergleich.rate is not None:
        tage = (tag for tag in _faelligkeiten(vergleich.datum, von, min(ende, bis)) if tag < ende)
        plan.extend(_raten(vergleich.rate, offen, tage, seither))
        offen -= sum((p.betrag for p in plan), Decimal(0))
    if offen > 0 and ende <= bis:
        plan.append(Planzahlung(ende, offen))
    return tuple(plan)
