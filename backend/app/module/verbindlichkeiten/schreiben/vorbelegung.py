# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschläge für Empfänger und Felder eines Schreibens (Fachkonzept Kap. 9).

Alles hier ist ein Vorschlag, den der Nutzer ändern kann. Empfänger kommen aus der Akte
(Gläubiger, ab M9b auch der Vertreter, E-59) oder aus den Stammdaten (Kap. 7): das zentrale
Vollstreckungsgericht des Landes des Haushalts ist vorausgewählt (Entscheidung vom
06.12.2026). Ein freier Empfänger ist immer möglich.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.geld import als_text
from app.kern.stammdaten import Anschrift, Auskunfteien, Vollstreckungsgerichte
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.domain import Ereignis, Ereignistyp
from app.module.verbindlichkeiten.schreiben.katalog import Empfaengerart, Schreibenart
from app.module.verbindlichkeiten.schreiben.kontext import Postanschrift

_ORTSZEILE: Final = re.compile(r"(\d{4,5})\s+(.+)")

_TITEL: Final = {
    Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID: "Vollstreckungsbescheid, zugestellt am",
    Ereignistyp.ZUSTELLUNG_URTEIL: "Urteil, zugestellt am",
    Ereignistyp.ERRICHTUNG_TITEL: "Vollstreckungstitel, errichtet am",
    Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS: (
        "Kostenfestsetzungsbeschluss, zugestellt am"
    ),
}


@dataclass(frozen=True, slots=True)
class Empfaengervorschlag:
    """Ein Empfänger zur Auswahl; ``zeichen`` ist das Aktenzeichen dieses Empfängers (E-59)."""

    kennung: str
    anschrift: Postanschrift
    vorausgewaehlt: bool = False
    zeichen: str | None = None


@dataclass(frozen=True, slots=True)
class Vorbelegung:
    empfaenger: tuple[Empfaengervorschlag, ...]
    felder: dict[str, str | bool]


def aus_stammdaten(anschrift: Anschrift) -> Postanschrift:
    return Postanschrift(anschrift.name, anschrift.zeilen, anschrift.plz, anschrift.ort)


def aus_freitext(name: str, anschrift: str | None) -> Postanschrift:
    """Anschrift des Gläubigers aus dem Freitext der Akte; die letzte Zeile wird, wenn sie wie
    ``PLZ Ort`` aussieht, als solche gelesen."""
    zeilen = [z.strip() for z in (anschrift or "").splitlines() if z.strip()]
    if zeilen and (treffer := _ORTSZEILE.fullmatch(zeilen[-1])):
        return Postanschrift(name, tuple(zeilen[:-1]), treffer.group(1), treffer.group(2))
    return Postanschrift(name, tuple(zeilen))


def _letztes(ereignisse: Sequence[Ereignis], typ: Ereignistyp) -> Ereignis | None:
    """Das Ereignis ``typ`` mit dem spätesten Datum; Ereignisse ohne Datum zählen nicht."""
    datiert = [e for e in ereignisse if e.typ is typ and e.datum is not None]
    return max(datiert, key=lambda e: e.datum or date.min) if datiert else None


def _titel(ereignisse: Sequence[Ereignis]) -> str:
    teile = [
        f"{_TITEL[e.typ]} {datum_text(e.datum)}"
        for e in sorted(
            (e for e in ereignisse if e.typ in _TITEL and e.datum is not None),
            key=lambda e: e.datum or date.min,
        )
        if e.datum is not None
    ]
    return "; ".join(teile)


def vorbelegung(
    art: Schreibenart,
    *,
    glaeubiger: Postanschrift,
    glaeubiger_zeichen: str | None = None,
    vertreter: Postanschrift | None = None,
    vertreter_zeichen: str | None = None,
    ereignisse: Sequence[Ereignis],
    ausgeglichen_am: date | None,
    laufende_rate: Decimal | None,
    haushalt_land: str | None,
    gerichte: Vollstreckungsgerichte,
    auskunfteien: Auskunfteien,
) -> Vorbelegung:
    """Empfänger zur Auswahl und vorbelegte Felder des Schreibens ``art``.

    Ein Schreiben an den Gläubiger schlägt den ``vertreter`` der Akte am Tag des Schreibens
    vor, wenn es einen gibt, sonst den Gläubiger; jeden mit seinem eigenen Aktenzeichen
    (Kap. 9, E-59). Der Gläubiger bleibt zur Auswahl.
    """
    if art.empfaenger is Empfaengerart.GLAEUBIGER:
        an_glaeubiger = Empfaengervorschlag(
            "glaeubiger", glaeubiger, vorausgewaehlt=vertreter is None, zeichen=glaeubiger_zeichen
        )
        empfaenger = (
            (an_glaeubiger,)
            if vertreter is None
            else (
                Empfaengervorschlag(
                    "vertreter", vertreter, vorausgewaehlt=True, zeichen=vertreter_zeichen
                ),
                an_glaeubiger,
            )
        )
    elif art.empfaenger is Empfaengerart.VOLLSTRECKUNGSGERICHT:
        empfaenger = tuple(
            Empfaengervorschlag(
                f"vollstreckungsgericht.{g.land}",
                aus_stammdaten(g.anschrift),
                vorausgewaehlt=g.land == haushalt_land,
            )
            for g in gerichte.alle()
        )
    else:
        empfaenger = tuple(
            Empfaengervorschlag(f"auskunftei.{a.kennung}", aus_stammdaten(a.anschrift))
            for a in auskunfteien.auskunfteien
        )
    felder: dict[str, str | bool] = {}
    namen = {f.name for f in art.felder}
    if "rate" in namen and laufende_rate is not None:
        felder["rate"] = als_text(laufende_rate)
    if "ausgleich_am" in namen and ausgeglichen_am is not None:
        felder["ausgleich_am"] = ausgeglichen_am.isoformat()
    if "titel" in namen:
        felder["titel"] = _titel(ereignisse)
    if "eintragungsanordnung_am" in namen and (
        anordnung := _letztes(ereignisse, Ereignistyp.EINTRAGUNGSANORDNUNG)
    ):
        # Datum, DR-Aktenzeichen und Gerichtsvollzieher immer aus derselben Anordnung
        # (Entscheidung vom 08.12.2026).
        if anordnung.datum is not None:
            felder["eintragungsanordnung_am"] = anordnung.datum.isoformat()
        if "dr_aktenzeichen" in namen and anordnung.dr_aktenzeichen is not None:
            felder["dr_aktenzeichen"] = anordnung.dr_aktenzeichen
        if "gerichtsvollzieher" in namen and anordnung.gerichtsvollzieher is not None:
            felder["gerichtsvollzieher"] = anordnung.gerichtsvollzieher
    if "glaeubiger" in namen:
        felder["glaeubiger"] = glaeubiger.name
    return Vorbelegung(empfaenger, felder)
