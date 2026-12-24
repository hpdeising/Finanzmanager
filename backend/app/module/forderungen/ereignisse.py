# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ereignisse einer Forderung zwischen Datenbank und Rechenwerk übersetzen (Kap. 4.5, E-70)."""

from typing import Any

from app.kern.geld import als_text, betrag
from app.module.forderungen.db import ZURUECKGEGEBEN, ForderungEreignis
from app.rechenwerk import Ereignis, Ereignistyp, Erlassumfang


def typ_text(ereignis: Ereignis) -> str:
    """Typ in der Datenbank; eine zurückgegebene Zahlung hat einen eigenen (P-17)."""
    return ZURUECKGEGEBEN if ereignis.zurueckgegeben else ereignis.typ.value


def details(ereignis: Ereignis) -> dict[str, Any]:
    """Angaben neben Typ, Tag und Titel; Beträge als Text (CLAUDE.md, Geld)."""
    werte: dict[str, Any] = {}
    if ereignis.rate is not None:
        werte["rate"] = als_text(ereignis.rate)
    if ereignis.umfang is not None:
        werte["umfang"] = ereignis.umfang.value
    if ereignis.betrag is not None:
        werte["betrag"] = als_text(ereignis.betrag)
    if ereignis.bestandteile:
        werte["bestandteile"] = list(ereignis.bestandteile)
    if ereignis.versaeumnisurteil:
        werte["versaeumnisurteil"] = True
    if ereignis.gericht_land is not None:
        werte["gericht_land"] = ereignis.gericht_land
    return werte


def aus_zeile(zeile: ForderungEreignis) -> Ereignis:
    """Ereignis für die Berechnung."""
    werte = zeile.details
    zurueck = zeile.typ == ZURUECKGEGEBEN
    umfang = werte.get("umfang")
    return Ereignis(
        Ereignistyp.ZAHLUNG if zurueck else Ereignistyp(zeile.typ),
        zeile.datum,
        zurueckgegeben=zurueck,
        rate=betrag(werte["rate"]) if "rate" in werte else None,
        umfang=Erlassumfang(umfang) if umfang else None,
        betrag=betrag(werte["betrag"]) if "betrag" in werte else None,
        bestandteile=tuple(str(k) for k in werte.get("bestandteile", ())),
        versaeumnisurteil=bool(werte.get("versaeumnisurteil", False)),
        gericht_land=werte.get("gericht_land"),
        titel_id=zeile.titel_id,
    )
