# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zustimmung und eigene Kurse einer Person (Fachkonzept Kap. 5.9, 11.1; E-75, E-77).

Niemand sieht oder nutzt die der anderen. Keine Funktion hier committet.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.geld import EURO, ist_waehrung, stueck_speicherbar, waehrungsname
from app.kern.sicherheit.entfernen import REGISTER as ENTFERNREGISTER
from app.kern.wechselkurse.fehler import EigenerKursError
from app.kern.wechselkurse.kursbuch import lade_kursbuch
from app.kern.wechselkurse.modelle import EigenerWechselkurs, WechselkursZustimmung


def hat_zugestimmt(session: Session, benutzer_id: uuid.UUID) -> bool:
    return session.get(WechselkursZustimmung, benutzer_id) is not None


def stimme_zu(session: Session, benutzer_id: uuid.UUID, zeitpunkt: datetime) -> None:
    """Festhalten, dass das Programm für die Person Wechselkurse bei der EZB laden darf."""
    session.execute(
        insert(WechselkursZustimmung)
        .values(benutzer_id=benutzer_id, seit=zeitpunkt)
        .on_conflict_do_nothing()
    )


def nimm_zurueck(session: Session, benutzer_id: uuid.UUID) -> None:
    """Die Zustimmung löschen. Schon geladene Kurse bleiben und gelten weiter."""
    zeile = session.get(WechselkursZustimmung, benutzer_id)
    if zeile is not None:
        session.delete(zeile)
        session.flush()


def eigene_kurse(session: Session, benutzer_id: uuid.UUID) -> list[EigenerWechselkurs]:
    """Nach Währung, der neueste zuerst."""
    return list(
        session.scalars(
            select(EigenerWechselkurs)
            .where(EigenerWechselkurs.benutzer_id == benutzer_id)
            .order_by(EigenerWechselkurs.waehrung, EigenerWechselkurs.tag.desc())
        )
    )


def trage_kurs_ein(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    waehrung: str,
    tag: date,
    kurs: Decimal,
    heute: date,
) -> None:
    """Einheiten der Währung je Euro für einen Tag; ein Kurs vom selben Tag wird ersetzt.

    Raises:
        EigenerKursError: bei einer unbekannten Währung und bei Euro, einem Tag in der Zukunft,
            einem Kurs, der nicht größer als null ist oder nicht passt, und wenn es für den Tag
            einen Kurs der EZB gibt.
    """
    if waehrung == EURO or not ist_waehrung(waehrung):
        msg = "Bitte eine fremde Währung wählen."
        raise EigenerKursError(msg)
    if tag > heute:
        msg = "Der Tag darf nicht in der Zukunft liegen."
        raise EigenerKursError(msg)
    try:
        stueck_speicherbar(kurs)
    except ValueError:
        msg = "Der Kurs hat höchstens elf Stellen vor und acht nach dem Komma."
        raise EigenerKursError(msg) from None
    if kurs <= 0:
        msg = "Der Kurs muss größer als null sein."
        raise EigenerKursError(msg)
    if lade_kursbuch(session, benutzer_id, {waehrung: tag}).referenzkurs(waehrung, tag):
        msg = (
            f"Für {waehrungsname(waehrung)} gibt es an diesem Tag einen Kurs der Europäischen"
            " Zentralbank. Er geht vor."
        )
        raise EigenerKursError(msg)
    eintrag = insert(EigenerWechselkurs).values(
        id=uuid.uuid4(), benutzer_id=benutzer_id, waehrung=waehrung, tag=tag, kurs=kurs
    )
    session.execute(
        eintrag.on_conflict_do_update(
            index_elements=["benutzer_id", "waehrung", "tag"],
            set_={"kurs": eintrag.excluded.kurs},
        )
    )


def loesche_kurs(session: Session, benutzer_id: uuid.UUID, kurs_id: uuid.UUID) -> bool:
    """``False``, wenn die Person keinen solchen Kurs hat."""
    geloescht = session.scalar(
        delete(EigenerWechselkurs)
        .where(EigenerWechselkurs.id == kurs_id, EigenerWechselkurs.benutzer_id == benutzer_id)
        .returning(EigenerWechselkurs.id)
    )
    return geloescht is not None


def _loesche_alles(session: Session, benutzer_id: uuid.UUID) -> None:
    for tabelle in (WechselkursZustimmung, EigenerWechselkurs):
        session.execute(delete(tabelle).where(tabelle.benutzer_id == benutzer_id))


ENTFERNREGISTER.melde_an("kern.wechselkurse", _loesche_alles)
