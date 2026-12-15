# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle angemeldeten Texte eines Haushalts: neu verschlüsseln und Stichprobe (E-52, E-44, E-62).

Beide gehen das Register durch (``register.REGISTER``), nicht einzelne Tabellen.

- ``verschluessele_neu``: ein Abschnitt des Schlüsselwechsels. Bis zu ``anzahl`` Zeilen je
  Tabelle mit der alten Schlüsselversion bekommen den neuen DEK. Ein Text, der sich mit dem
  alten DEK nicht öffnen lässt, war schon vorher nicht lesbar; er bleibt, wie er ist, und die
  Zeile bekommt trotzdem die neue Version, damit der Wechsel enden kann. Er bleibt beim Lesen
  „nicht lesbar“, wie ein beschädigtes Dokument. Altbestand im alten Format (vor E-62) wird
  dabei ins neue Format geschrieben.
- ``stichprobe``: Bis zu ``STICHPROBE`` zufällig gewählte Texte der Prüfdatenbank einer
  Wiederherstellung müssen sich öffnen lassen.
- ``trage_nach``: die Nachträge der angemeldeten Tabellen beim Zugang mit dem DEK, für
  Altbestand, den eine Migration nicht verschlüsseln konnte.

Befunde und Protokolle nennen nur Tabelle, Spalte und Zeile, nie Texte (CLAUDE.md, Logs).
Alle Funktionen committen nicht.
"""

import logging
import secrets
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from sqlalchemy import ColumnElement, Connection, func, or_, select, update
from sqlalchemy.orm import Session

from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.texte.register import REGISTER, Texttabelle
from app.kern.texte.verschluesselung import oeffne_text, verschluessele_text

STICHPROBE: Final = 5
"""Texte je Wiederherstellung, zusätzlich zu den Dokumenten (Fachkonzept 11.1, E-62)."""

ABSCHNITT: Final = 200
"""Zeilen je Tabelle und Abschnitt des Schlüsselwechsels; keine Rechtsregel."""

_log = logging.getLogger(__name__)


def _hat_text(eintrag: Texttabelle) -> ColumnElement[bool]:
    return or_(*(eintrag.tabelle.c[s].is_not(None) for s in eintrag.spalten))


def offene_texte(
    session: Session,
    haushalt_id: uuid.UUID,
    alte_version: int,
    tabellen: Sequence[Texttabelle] | None = None,
) -> int:
    """Zeilen des Haushalts, die noch die alte Schlüsselversion tragen."""
    summe = 0
    for eintrag in REGISTER.tabellen() if tabellen is None else tabellen:
        tabelle = eintrag.tabelle
        summe += (
            session.scalar(
                select(func.count())
                .select_from(tabelle)
                .where(
                    eintrag.haushalt(haushalt_id),
                    tabelle.c[eintrag.schluesselversion] == alte_version,
                )
            )
            or 0
        )
    return summe


def verschluessele_neu(
    session: Session,
    haushalt_id: uuid.UUID,
    bund: Schluesselbund,
    *,
    anzahl: int = ABSCHNITT,
    tabellen: Sequence[Texttabelle] | None = None,
) -> None:
    """Ein Abschnitt des Schlüsselwechsels für die Texte (E-52); wiederholbar.

    Die Zeilen werden gesperrt; eine Zeile, die eine andere Anfrage inzwischen mit der neuen
    Version geschrieben hat, fällt dabei aus der Auswahl.
    """
    if bund.alte_version is None or bund.alter_dek is None:
        return
    for eintrag in REGISTER.tabellen() if tabellen is None else tabellen:
        tabelle = eintrag.tabelle
        schluessel = tabelle.c[eintrag.zeile]
        version = tabelle.c[eintrag.schluesselversion]
        zeilen = session.execute(
            select(schluessel, *(tabelle.c[s] for s in eintrag.spalten))
            .where(eintrag.haushalt(haushalt_id), version == bund.alte_version)
            .order_by(schluessel)
            .limit(anzahl)
            .with_for_update(of=tabelle)
        ).all()
        for zeile in zeilen:
            zeile_id: object = zeile[0]
            werte: dict[str, object] = {eintrag.schluesselversion: bund.version}
            for nummer, spalte in enumerate(eintrag.spalten, start=1):
                inhalt: bytes | None = zeile[nummer]
                if inhalt is None:
                    continue
                text = oeffne_text(
                    bund.alter_dek, eintrag, spalte, zeile_id, bund.alte_version, inhalt
                )
                if text is None:
                    _log.warning(
                        "Text %s.%s der Zeile %s ließ sich beim Schlüsselwechsel nicht öffnen.",
                        eintrag.name,
                        spalte,
                        zeile_id,
                    )
                    continue
                werte[spalte] = verschluessele_text(
                    bund.dek, eintrag, spalte, zeile_id, bund.version, text
                )
            session.execute(update(tabelle).where(schluessel == zeile_id).values(werte))
    session.flush()


@dataclass(frozen=True, slots=True)
class _Kandidat:
    eintrag: Texttabelle
    spalte: str
    zeile: object


def _kandidaten(
    verbindung: Connection, haushalt_id: uuid.UUID, tabellen: Sequence[Texttabelle]
) -> list[_Kandidat]:
    kandidaten: list[_Kandidat] = []
    for eintrag in tabellen:
        tabelle = eintrag.tabelle
        abfrage = select(
            tabelle.c[eintrag.zeile], *(tabelle.c[s].is_not(None) for s in eintrag.spalten)
        ).where(eintrag.haushalt(haushalt_id), _hat_text(eintrag))
        for zeile in verbindung.execute(abfrage):
            kandidaten.extend(
                _Kandidat(eintrag, spalte, zeile[0])
                for nummer, spalte in enumerate(eintrag.spalten, start=1)
                if zeile[nummer]
            )
    return kandidaten


def stichprobe(
    verbindung: Connection,
    haushalt_id: uuid.UUID,
    dek_fuer: Callable[[int], bytes],
    *,
    tabellen: Sequence[Texttabelle] | None = None,
) -> list[str]:
    """Befunde der Stichprobe; leer heißt: Jeder gezogene Text öffnet sich (E-44, E-62).

    ``dek_fuer`` liefert den DEK einer Schlüsselversion; entstand die Sicherung während eines
    Schlüsselwechsels, gibt es zwei.
    """
    kandidaten = _kandidaten(
        verbindung, haushalt_id, REGISTER.tabellen() if tabellen is None else tabellen
    )
    if len(kandidaten) > STICHPROBE:
        kandidaten = secrets.SystemRandom().sample(kandidaten, STICHPROBE)
    befunde: list[str] = []
    for kandidat in kandidaten:
        eintrag = kandidat.eintrag
        tabelle = eintrag.tabelle
        zeile = verbindung.execute(
            select(tabelle.c[kandidat.spalte], tabelle.c[eintrag.schluesselversion]).where(
                tabelle.c[eintrag.zeile] == kandidat.zeile
            )
        ).one()
        inhalt: bytes = zeile[0]
        version: int = zeile[1]
        text = oeffne_text(
            dek_fuer(version), eintrag, kandidat.spalte, kandidat.zeile, version, inhalt
        )
        if text is None:
            befunde.append(
                f"Der Text {eintrag.name}.{kandidat.spalte} der Zeile {kandidat.zeile}"
                " lässt sich nicht entschlüsseln."
            )
    return befunde


def trage_nach(session: Session, haushalt_id: uuid.UUID, bund: Schluesselbund) -> None:
    """Nachträge aller angemeldeten Tabellen für den Haushalt (E-62), ohne Commit."""
    for tabelle in REGISTER.tabellen():
        if tabelle.nachtrag is not None:
            tabelle.nachtrag(session, haushalt_id, bund)
