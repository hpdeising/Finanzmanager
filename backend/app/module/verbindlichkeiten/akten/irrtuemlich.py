# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte als irrtümlich angelegt schließen (Fachkonzept Kap. 6, E-46, Entscheidung vom 08.12.2026).

Für eine Akte mit Buchungen, die es nie hätte geben sollen. In einer Transaktion werden alle
noch nicht stornierten Buchungen der Akte storniert (Kap. 4.1, E-18), dann wird das Ereignis
``akte_irrtuemlich`` erfasst. Danach ist die Akte ``geschlossen``, ohne Nachwirkungs-Aufgaben,
Fristen und Warnungen, und nimmt keine Ereignisse, Zahlungen, Bestandteile und
Import-Zuordnungen mehr an. Das Ereignis lässt sich nicht löschen. Die Buchungen bleiben
unverändert sichtbar, Dokumente les- und löschbar (P-10, E-45).

Nicht möglich ist das

- mit einer Festschreibung: Deren Buchungen werden nie storniert (E-28);
- ohne Buchungen: Eine solche Akte wird endgültig gelöscht (E-45).

Die Datenbank erzwingt die Sperre selbst (Migration 0013); die Prüfungen hier liefern nur die
verständliche Meldung vorher.
"""

import uuid
from dataclasses import dataclass
from datetime import date

import psycopg
from sqlalchemy import Select, exists, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, aliased

from app.kern.ledger import Buchung, KontoSperre, Posting, storniere
from app.module.verbindlichkeiten.akten.fehler import (
    AkteGesperrtError,
    AkteUnbekanntError,
    IrrtuemlichNichtMoeglichError,
)
from app.module.verbindlichkeiten.db import Akte, AkteKonto, EreignisZeile
from app.module.verbindlichkeiten.domain import Ereignistyp

GESPERRT = "Die Akte ist als irrtümlich angelegt geschlossen; sie nimmt nichts mehr an."
SCHON_GESCHLOSSEN = "Die Akte ist schon als irrtümlich angelegt geschlossen."
OHNE_BUCHUNGEN = "Die Akte hat keine Buchungen; sie lässt sich endgültig löschen (E-45)."
FESTGESCHRIEBEN = "Die Akte hat eine Festschreibung; deren Buchungen werden nie storniert (E-28)."


@dataclass(frozen=True, slots=True)
class Irrtuemlich:
    """Ob die Akte als irrtümlich angelegt geschlossen ist oder werden kann.

    ``stornos`` nennt die Rückfrage: so viele Buchungen würden storniert.
    """

    geschlossen: bool
    moeglich: bool
    stornos: int
    grund: str | None


def ist_irrtuemlich(session: Session, akte_id: uuid.UUID) -> bool:
    """Ist die Akte als irrtümlich angelegt geschlossen (E-46)?"""
    return bool(
        session.scalar(
            select(
                exists().where(
                    EreignisZeile.akte_id == akte_id,
                    EreignisZeile.typ == Ereignistyp.AKTE_IRRTUEMLICH.value,
                )
            )
        )
    )


def pruefe_offen(session: Session, akte_id: uuid.UUID) -> None:
    """Weist jede Änderung an einer als irrtümlich angelegt geschlossenen Akte ab (E-46).

    Raises:
        AkteGesperrtError: wenn die Akte so geschlossen ist.
    """
    if ist_irrtuemlich(session, akte_id):
        raise AkteGesperrtError(GESPERRT)


def von_der_datenbank_gesperrt(fehler: DBAPIError) -> bool:
    """Hat die Sperre aus Migration 0013 abgelehnt? Etwa bei einer gleichzeitigen Zahlung."""
    ursprung = fehler.orig
    return isinstance(ursprung, psycopg.Error) and ursprung.diag.constraint_name in {
        "akte_irrtuemlich_gesperrt",
        "akte_irrtuemlich_offene_buchungen",
    }


def irrtuemlich(session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> Irrtuemlich:
    """Stand für die Oberfläche: geschlossen, möglich, Zahl der Stornos, Grund dagegen.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    _akte(session, haushalt_id, akte_id, sperren=False)
    return _stand(session, akte_id)


def schliesse_irrtuemlich(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, heute: date
) -> int:
    """Alle offenen Buchungen der Akte stornieren und ``akte_irrtuemlich`` erfassen (ohne Commit).

    Gibt die Zahl der Stornos zurück. Die Akte bleibt bis zum Ende der Transaktion gesperrt;
    eine gleichzeitige Zahlung wartet und scheitert danach an der Sperre (Migration 0013).

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        IrrtuemlichNichtMoeglichError: schon so geschlossen, mit Festschreibung oder ohne
            Buchungen.
        KontoBelegtError: wenn eine andere Transaktion eines der Konten gerade hält.
    """
    _akte(session, haushalt_id, akte_id, sperren=True)
    stand = _stand(session, akte_id)
    if not stand.moeglich:
        raise IrrtuemlichNichtMoeglichError(stand.grund or SCHON_GESCHLOSSEN)
    offen = _offene_buchungen(session, akte_id)
    for buchung_id in offen:
        storniere(session, buchung_id=buchung_id)
    session.add(EreignisZeile(akte_id=akte_id, typ=Ereignistyp.AKTE_IRRTUEMLICH.value, datum=heute))
    session.flush()
    return len(offen)


# --- Hilfen -------------------------------------------------------------------------------------


def _akte(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, *, sperren: bool) -> Akte:
    abfrage = select(Akte).where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id)
    akte = session.scalar(abfrage.with_for_update(key_share=True) if sperren else abfrage)
    if akte is None:
        raise AkteUnbekanntError(str(akte_id))
    return akte


def _stand(session: Session, akte_id: uuid.UUID) -> Irrtuemlich:
    if ist_irrtuemlich(session, akte_id):
        return Irrtuemlich(geschlossen=True, moeglich=False, stornos=0, grund=SCHON_GESCHLOSSEN)
    if not _gebucht(session, akte_id):
        return Irrtuemlich(geschlossen=False, moeglich=False, stornos=0, grund=OHNE_BUCHUNGEN)
    if _festgeschrieben(session, akte_id):
        return Irrtuemlich(geschlossen=False, moeglich=False, stornos=0, grund=FESTGESCHRIEBEN)
    stornos = len(_offene_buchungen(session, akte_id))
    return Irrtuemlich(geschlossen=False, moeglich=True, stornos=stornos, grund=None)


def _konten_der_akte(akte_id: uuid.UUID) -> Select[uuid.UUID]:
    return select(AkteKonto.konto_id).where(AkteKonto.akte_id == akte_id)


def _gebucht(session: Session, akte_id: uuid.UUID) -> bool:
    return bool(
        session.scalar(select(exists().where(Posting.konto_id.in_(_konten_der_akte(akte_id)))))
    )


def _festgeschrieben(session: Session, akte_id: uuid.UUID) -> bool:
    """Sperre auf einem Konto der Akte oder eine nicht stornierbare Buchung darauf (E-27, E-28)."""
    konten = _konten_der_akte(akte_id)
    gesperrt = exists().where(KontoSperre.konto_id.in_(konten))
    fest = exists().where(
        Posting.konto_id.in_(konten),
        Posting.buchung_id == Buchung.id,
        Buchung.stornierbar.is_(False),
    )
    return bool(session.scalar(select(gesperrt | fest)))


def _offene_buchungen(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    """Buchungen auf Konten der Akte, die kein Storno sind und kein Storno haben."""
    storno = aliased(Buchung)
    abfrage = (
        select(Buchung.id, Buchung.buchungsdatum, Buchung.erfasst_am)
        .distinct()
        .join(Posting, Posting.buchung_id == Buchung.id)
        .where(
            Posting.konto_id.in_(_konten_der_akte(akte_id)),
            Buchung.storno_von.is_(None),
            ~exists().where(storno.storno_von == Buchung.id),
        )
        .order_by(Buchung.buchungsdatum, Buchung.erfasst_am, Buchung.id)
    )
    return [zeile.id for zeile in session.execute(abfrage)]
