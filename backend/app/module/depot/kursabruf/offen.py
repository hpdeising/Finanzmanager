# SPDX-License-Identifier: AGPL-3.0-or-later
"""Geholte Kurse in fremder Währung bis zu ihrer Umrechnung (Fachkonzept Kap. 4.5, 5.7; E-75).

Jeder Kurs in fremder Währung liegt zuerst hier. So geht er nicht verloren, wenn die EZB nicht
erreichbar ist, und die Quelle wird für die Umrechnung nie ein zweites Mal gefragt.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person
from app.module.depot.bestand import AbgerufenerKurs
from app.module.depot.db import KursOffenZeile, KursZeile
from app.module.depot.depots import KURSE_JE_BEFEHL, eigenes_wertpapier, speichere_abgerufene


@dataclass(frozen=True, slots=True)
class OffenerKurs:
    """Kurs der Quelle, der umzurechnen ist. ``gespeichert``: Er zählt schon, aber mit einer
    vorläufigen Umrechnung oder einem eigenen Kurs der Person (``eigener_kurs``, E-81)."""

    wertpapier_id: uuid.UUID
    tag: date
    kurs: Decimal = field(repr=False)
    waehrung: str
    vorlaeufig: bool
    gespeichert: bool
    eigener_kurs: bool = False


def lege_ab(
    session: Session,
    *,
    person: Person,
    wertpapier_id: uuid.UUID,
    waehrung: str,
    kurse: Mapping[date, Decimal],
    heute: date,
) -> None:
    """Geprüfte Kurse der Quelle ablegen. Der für ``heute`` ist vorläufig.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    zeilen = [
        {
            "wertpapier_id": papier.id,
            "tag": tag,
            "kurs": kurs,
            "waehrung": waehrung,
            "vorlaeufig": tag == heute,
        }
        for tag, kurs in sorted(kurse.items())
    ]
    for ab in range(0, len(zeilen), KURSE_JE_BEFEHL):
        eintrag = insert(KursOffenZeile).values(zeilen[ab : ab + KURSE_JE_BEFEHL])
        session.execute(
            eintrag.on_conflict_do_update(
                index_elements=["wertpapier_id", "tag"],
                set_={s: eintrag.excluded[s] for s in ("kurs", "waehrung", "vorlaeufig")},
            )
        )


def wartende(session: Session, wertpapier_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Wertpapiere mit Kursen, die noch gar nicht umgerechnet sind."""
    ids = list(wertpapier_ids)
    return set(
        session.scalars(
            select(KursOffenZeile.wertpapier_id).where(KursOffenZeile.wertpapier_id.in_(ids))
        )
    )


def umzurechnen(session: Session, wertpapier_ids: Iterable[uuid.UUID]) -> list[OffenerKurs]:
    """Offene Kurse dieser Wertpapiere, vorläufig und zu einem eigenen Kurs umgerechnete, nach
    Tag. Liegt für einen Tag beides vor, zählt der offene; er ist der neuere."""
    ids = list(wertpapier_ids)
    gefunden: dict[tuple[uuid.UUID, date], OffenerKurs] = {}
    for zeile in session.scalars(
        select(KursZeile).where(
            KursZeile.wertpapier_id.in_(ids),
            or_(KursZeile.umrechnung_vorlaeufig, KursZeile.eigener_kurs),
        )
    ):
        if zeile.quelle_kurs is not None and zeile.quelle_waehrung is not None:
            gefunden[zeile.wertpapier_id, zeile.tag] = OffenerKurs(
                zeile.wertpapier_id,
                zeile.tag,
                zeile.quelle_kurs,
                zeile.quelle_waehrung,
                zeile.vorlaeufig,
                gespeichert=True,
                eigener_kurs=zeile.eigener_kurs,
            )
    for offen in session.scalars(
        select(KursOffenZeile).where(KursOffenZeile.wertpapier_id.in_(ids))
    ):
        gefunden[offen.wertpapier_id, offen.tag] = OffenerKurs(
            offen.wertpapier_id,
            offen.tag,
            offen.kurs,
            offen.waehrung,
            offen.vorlaeufig,
            gespeichert=False,
        )
    return sorted(gefunden.values(), key=lambda k: (k.tag, k.wertpapier_id))


def uebernimm(
    session: Session,
    *,
    person: Person,
    wertpapier_id: uuid.UUID,
    kurse: Mapping[date, AbgerufenerKurs],
    entfallen: Iterable[date] = (),
) -> int:
    """Umgerechnete Kurse speichern und nicht mehr offen führen, ebenso die entfallenen; liefert,
    wie viele neu oder anders sind.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    neu = speichere_abgerufene(session, person=person, wertpapier_id=wertpapier_id, kurse=kurse)
    session.execute(
        delete(KursOffenZeile).where(
            KursOffenZeile.wertpapier_id == wertpapier_id,
            KursOffenZeile.tag.in_([*kurse, *entfallen]),
        )
    )
    return neu


def verwirf(session: Session, wertpapier_id: uuid.UUID) -> None:
    """Offene Kurse einer Zuordnung löschen, die es so nicht mehr gibt."""
    session.execute(delete(KursOffenZeile).where(KursOffenZeile.wertpapier_id == wertpapier_id))
