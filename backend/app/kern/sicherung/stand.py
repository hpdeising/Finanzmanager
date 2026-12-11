# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand der Sicherung und Warnung in der Oberfläche (Fachkonzept 11.1, E-19).

Nach jedem Versuch, ob vom Dienst ``sicherung`` (täglich, auf Auftrag) oder mit ``sichern``,
vermerkt die Eigentümerrolle Zeitpunkt und Ergebnis in ``sicherungsstand``: eine Zeile je
Haushalt, ohne Inhalte, Pfade und Fehlertexte. Die Laufzeitrolle liest sie nur.

Die Oberfläche warnt

- sofort nach einem gescheiterten Versuch, mit dem Grund (``ziel_ohne_markierung`` oder
  ``fehlgeschlagen``),
- wenn die letzte Sicherung älter als 36 Stunden ist (``veraltet``; fest, nicht einstellbar),
- wenn es noch keine gibt (``keine``).

Wiederherstellung: Der Dump enthält die Zeilen nicht (``erstellen.py``). Nach dem Prüflauf
übernimmt die Wiederherstellung den Stand des laufenden Bestands für denselben Haushalt
(``uebernimm_stand``); die Sicherungen im Ziel sind ja dieselben geblieben. Kennt der laufende
Bestand keinen Stand für diesen Haushalt, bleibt die Tabelle leer, und die Oberfläche warnt,
dass es noch keine Sicherung gibt.
"""

import contextlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal, cast

from sqlalchemy import URL, Connection, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherung.erstellen import ZielOhneMarkierungError
from app.kern.sicherung.modelle import Ergebnis, SicherungsstandZeile

GRENZE: Final = timedelta(hours=36)
"""Älter darf die letzte Sicherung nicht sein (Fachkonzept 11.1; fest, nicht einstellbar)."""

Warnung = Literal["fehlgeschlagen", "ziel_ohne_markierung", "veraltet", "keine"]

__all__ = [
    "GRENZE",
    "Ergebnis",
    "Sicherungsstand",
    "Warnung",
    "ergebnis_von",
    "lies_sicherungsstand",
    "uebernimm_stand",
    "vermerke",
    "vermerke_still",
    "warnung",
]


_VERMERKEN: Final = text(
    "INSERT INTO public.sicherungsstand (haushalt_id, versuch_am, ergebnis, erfolg_am)"
    " SELECT id, :versuch_am, :ergebnis, :erfolg_am FROM public.haushalt"
    " ON CONFLICT (haushalt_id) DO UPDATE SET versuch_am = excluded.versuch_am,"
    " ergebnis = excluded.ergebnis,"
    " erfolg_am = COALESCE(excluded.erfolg_am, sicherungsstand.erfolg_am)"
)
"""Ein Fehlschlag lässt die letzte gelungene Sicherung stehen."""


@dataclass(frozen=True, slots=True)
class Sicherungsstand:
    versuch_am: datetime
    ergebnis: Ergebnis
    erfolg_am: datetime | None


def warnung(stand: Sicherungsstand | None, zeitpunkt: datetime) -> Warnung | None:
    """Grund der Warnung zum ``zeitpunkt``; ``None``, wenn die Sicherung aktuell ist."""
    if stand is not None and stand.ergebnis != "erfolg":
        return stand.ergebnis
    if stand is None or stand.erfolg_am is None:
        return "keine"
    if zeitpunkt - stand.erfolg_am > GRENZE:
        return "veraltet"
    return None


def lies_sicherungsstand(session: Session, *, haushalt_id: uuid.UUID) -> Sicherungsstand | None:
    zeile = session.execute(
        select(
            SicherungsstandZeile.versuch_am,
            SicherungsstandZeile.ergebnis,
            SicherungsstandZeile.erfolg_am,
        ).where(SicherungsstandZeile.haushalt_id == haushalt_id)
    ).one_or_none()
    if zeile is None:
        return None
    return Sicherungsstand(
        versuch_am=zeile.versuch_am,
        ergebnis=cast("Ergebnis", zeile.ergebnis),
        erfolg_am=zeile.erfolg_am,
    )


def vermerke(
    owner_url: str | URL, ergebnis: Ergebnis, *, zeitpunkt: datetime | None = None
) -> None:
    """Versuch für jeden Haushalt vermerken; nur mit der Eigentümerrolle (E-19).

    ``zeitpunkt`` ist bei einem Erfolg der Zeitpunkt der Sicherung (wie im Dateinamen), sonst
    jetzt. Vor der Einrichtung gibt es keinen Haushalt und also nichts zu vermerken.
    """
    versuch_am = zeitpunkt or jetzt()
    parameter = {
        "versuch_am": versuch_am,
        "ergebnis": ergebnis,
        "erfolg_am": versuch_am if ergebnis == "erfolg" else None,
    }
    engine = erzeuge_engine(owner_url)
    try:
        with engine.begin() as verbindung:
            verbindung.execute(_VERMERKEN, parameter)
    finally:
        engine.dispose()


def ergebnis_von(fehler: BaseException) -> Ergebnis:
    """Ergebnis eines gescheiterten Versuchs; der Fehlertext selbst wird nicht vermerkt."""
    if isinstance(fehler, ZielOhneMarkierungError):
        return "ziel_ohne_markierung"
    return "fehlgeschlagen"


def vermerke_still(owner_url: str | URL, fehler: BaseException) -> None:
    """Einen Fehlschlag vermerken, ohne dessen Meldung zu verdecken.

    Ist die Datenbank selbst nicht erreichbar, scheitert auch der Vermerk; dann zählt die
    Meldung des ursprünglichen Fehlers.
    """
    with contextlib.suppress(SQLAlchemyError):
        vermerke(owner_url, ergebnis_von(fehler))


def uebernimm_stand(von: Connection, nach: Connection) -> None:
    """Stand des laufenden Bestands in die wiederhergestellte Datenbank übernehmen.

    Nur für Haushalte, die es dort gibt. Fehlt die Tabelle im laufenden Bestand (älterer
    Stand der Migrationen), gibt es nichts zu übernehmen.
    """
    if von.execute(text("SELECT to_regclass('public.sicherungsstand')")).scalar() is None:
        return
    zeilen = von.execute(
        text("SELECT haushalt_id, versuch_am, ergebnis, erfolg_am FROM public.sicherungsstand")
    ).all()
    for zeile in zeilen:
        nach.execute(
            text(
                "INSERT INTO public.sicherungsstand (haushalt_id, versuch_am, ergebnis, erfolg_am)"
                " SELECT id, :versuch_am, :ergebnis, :erfolg_am FROM public.haushalt"
                " WHERE id = :haushalt_id"
                " ON CONFLICT (haushalt_id) DO UPDATE SET versuch_am = excluded.versuch_am,"
                " ergebnis = excluded.ergebnis, erfolg_am = excluded.erfolg_am"
            ),
            {
                "haushalt_id": zeile.haushalt_id,
                "versuch_am": zeile.versuch_am,
                "ergebnis": zeile.ergebnis,
                "erfolg_am": zeile.erfolg_am,
            },
        )
