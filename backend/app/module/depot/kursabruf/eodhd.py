# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursquelle EODHD (Fachkonzept 11.1, E-73).

Belegt aus der Dokumentation des Anbieters, Stand 27.12.2026:

- Kurse: https://eodhd.com/financial-apis/api-for-historical-data-and-volumes
  ``GET /api/eod/{KÜRZEL.BÖRSE}`` mit ``period=d``, ``from``, ``to``, ``order=a`` und
  ``fmt=json``. ``close`` ist der Schlusskurs wie gehandelt, nicht bereinigt; ``adjusted_close``
  ist um Teilungen und Ausschüttungen bereinigt und zählt hier nie. Eine Währung nennt die
  Antwort nicht.
- Suche: https://eodhd.com/financial-apis/search-api-for-stocks-etfs-mutual-funds
  ``GET /api/search/{ISIN, Kürzel oder Name}`` mit ``limit`` und ``exchange``; die Treffer nennen
  Kürzel, Börse, Name, Art, Währung und ISIN.
- Pence: https://eodhd.com/financial-apis/api-splits-dividends
  Kurse aus London stehen in Pence; das Kürzel dafür ist ``GBX`` (siehe ``umrechnung``).
- Grenzen: https://eodhd.com/financial-apis/api-limits
  Suche und Kurse kosten je einen Aufruf, auch bei 404.
- Fehler: 401 Schlüssel fehlt oder ist falsch, 402 Tagesgrenze erreicht, 403 Wertpapier nicht im
  Tarif, 404 Kennung unbekannt, 429 zu viele Anfragen je Minute.

Der Schlüssel steht als ``api_token`` in der URL, weil der Anbieter es so verlangt. Die URL
verlässt diese Datei nur in den Ausgang.
"""

from contextlib import suppress
from datetime import date
from typing import Any, Final, override
from urllib.parse import quote, urlencode

from app.kern.sprachmodell import Leitung
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError
from app.module.depot.kursabruf.quelle import (
    Kursantwort,
    Kursquelle,
    Papier,
    Quellenzugang,
    Tageskurs,
    Treffer,
    als_dezimalzahl,
    als_kurztext,
    als_liste,
    als_objekt,
    als_tag,
    hole_json,
)

ADRESSE: Final = "https://eodhd.com/api"
TREFFER_HOECHSTENS: Final = 50


def _url(zugang: Quellenzugang, pfad: str, wert: str, **parameter: str) -> str:
    angaben = {**parameter, "fmt": "json", "api_token": zugang.schluessel or ""}
    return f"{zugang.adresse}/{pfad}/{quote(wert, safe='')}?{urlencode(angaben)}"


def _treffer(eintrag: object) -> Treffer:
    daten: dict[str, Any] = als_objekt(eintrag)
    kuerzel, boerse = als_kurztext(daten.get("Code")), als_kurztext(daten.get("Exchange"))
    if kuerzel is None or boerse is None:
        raise KursabrufError(Abrufart.ANTWORT)
    return Treffer(
        kennung=f"{kuerzel}.{boerse}",
        name=als_kurztext(daten.get("Name")),
        boersenplatz=boerse,
        waehrung=als_kurztext(daten.get("Currency"), 10),
        isin=als_kurztext(daten.get("ISIN"), 20),
        art=als_kurztext(daten.get("Type"), 60),
        kuerzel=kuerzel,
    )


class Eodhd(Kursquelle):
    @staticmethod
    async def _hole(leitung: Leitung, url: str) -> Any:
        return await hole_json(leitung, url, verboten=Abrufart.TARIF)

    @property
    @override
    def kann_suchen(self) -> bool:
        return True

    @override
    def braucht_kennung(self, zugang: Quellenzugang) -> bool:
        return True

    @override
    async def suche(self, leitung: Leitung, zugang: Quellenzugang, begriff: str) -> list[Treffer]:
        url = _url(zugang, "search", begriff, limit=str(TREFFER_HOECHSTENS))
        return [_treffer(e) for e in als_liste(await self._hole(leitung, url))][:TREFFER_HOECHSTENS]

    @override
    async def beschreibe(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier
    ) -> Treffer | None:
        """Sucht das Kürzel an seiner Börse; nur dort nennt der Anbieter die Währung.

        Raises:
            KursabrufError: auch, wenn es genau diese Kennung nicht gibt.
        """
        kuerzel, punkt, boerse = (papier.kennung or "").rpartition(".")
        if punkt and kuerzel and boerse:
            url = _url(zugang, "search", kuerzel, exchange=boerse, limit=str(TREFFER_HOECHSTENS))
            for eintrag in als_liste(await self._hole(leitung, url)):
                treffer = _treffer(eintrag)
                if treffer.kennung == papier.kennung:
                    return treffer
        raise KursabrufError(Abrufart.KENNUNG)

    @override
    async def kurse(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier, von: date, bis: date
    ) -> Kursantwort:
        url = _url(
            zugang,
            "eod",
            papier.kennung or "",
            period="d",
            order="a",
            **{"from": von.isoformat(), "to": bis.isoformat()},
        )
        return deute(als_liste(await self._hole(leitung, url)))


def deute(eintraege: list[Any]) -> Kursantwort:
    """Tageskurse; ein Eintrag ohne lesbares Datum oder Kurs wird gezählt.

    Ob der Anbieter Hinweise als eigenen Eintrag mitschickt, etwa zur Grenze des Tarifs, sagt
    seine Dokumentation nicht. Ein solcher Eintrag darf die Kurse daneben nicht verwerfen.

    Raises:
        KursabrufError: wenn kein einziger Eintrag lesbar ist, obwohl es welche gibt.
    """
    kurse: list[Tageskurs] = []
    for eintrag in eintraege:
        with suppress(KursabrufError):
            zeile = als_objekt(eintrag)
            kurse.append(Tageskurs(als_tag(zeile.get("date")), als_dezimalzahl(zeile.get("close"))))
    if eintraege and not kurse:
        raise KursabrufError(Abrufart.ANTWORT)
    return Kursantwort(kurse, len(eintraege) - len(kurse))
