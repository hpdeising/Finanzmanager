# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer nach einer Wiederherstellung (Fachkonzept 11.1, E-56).

Die Benutzer kommen im Stand der Sicherung zurück. War einer davon im laufenden Bestand
inzwischen entfernt, öffnet sein altes Passwort danach wieder den Finanzmanager. Deshalb:

1. Vor dem Umschalten vergleicht die Wiederherstellung die aktiven Benutzer der Prüfdatenbank
   mit den entfernten des laufenden Bestands (``zurueckkehrende``). ``wiederherstellen.sh``
   nennt ihre Anmeldenamen und fragt nach; ohne Zustimmung wird nicht umgeschaltet.
2. Die Wiederherstellung trägt sich als Eigentümerrolle ins Audit-Log der Prüfdatenbank ein:
   einmal für den Haushalt und je zurückkehrenden Benutzer (``vermerke``). Handelnder ist der
   Benutzer, dessen Passwort oder Wiederherstellungsschlüssel die Sicherung geöffnet hat.
3. Die Oberfläche zeigt dem Verwalter einen Hinweis, solange ein so zurückgekehrter Benutzer
   aktiv ist (``zurueckgekehrte``); das erneute Entfernen löst wieder den Schlüsselwechsel aus
   (E-52).
4. Der Verwalter kann die Person stattdessen bewusst behalten (``behalte``, Entscheidung vom
   15.12.2026). Dann gilt sie nicht mehr als zurückgekehrt, bis eine spätere Wiederherstellung
   sie erneut zurückbringt: Zurückgekehrt ist, wessen jüngster Eintrag ``wiederherstellen``
   jünger ist als ``benutzer.behalten_am``. Weil eine Wiederherstellung ``benutzer`` im Stand
   der Sicherung zurückbringt, entscheidet allein dieser Vergleich, nicht ein Schalter, der mit
   der Sicherung zurückkäme.

Das Audit-Log nennt nur IDs, keine Namen (E-55).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, insert, or_, select, text
from sqlalchemy.orm import Session

from app.kern.audit import WIEDERHERSTELLEN, AuditEintrag
from app.kern.sicherheit.modelle import Benutzer

ZUGANG = "wiederherstellung"


@dataclass(frozen=True, slots=True)
class Rueckkehr:
    """Ein Benutzer, der im laufenden Bestand entfernt ist und mit der Sicherung zurückkäme."""

    benutzer_id: uuid.UUID
    anmeldename: str


def zurueckkehrende(laufend: Connection, pruef: Connection) -> list[Rueckkehr]:
    """Aktive Benutzer der Prüfdatenbank, die im laufenden Bestand entfernt sind.

    Kennt der laufende Bestand noch keine entfernten Benutzer (älterer Stand der Migrationen,
    Neuinstallation), kehrt niemand zurück.
    """
    spalte = laufend.execute(
        text(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
            " AND table_name = 'benutzer' AND column_name = 'deaktiviert_am'"
        )
    ).first()
    if spalte is None:
        return []
    entfernt = set(
        laufend.execute(
            text("SELECT id FROM public.benutzer WHERE deaktiviert_am IS NOT NULL")
        ).scalars()
    )
    if not entfernt:
        return []
    zeilen = pruef.execute(
        select(Benutzer.id, Benutzer.anmeldename)
        .where(Benutzer.id.in_(entfernt), Benutzer.deaktiviert_am.is_(None))
        .order_by(Benutzer.anmeldename, Benutzer.id)
    )
    return [Rueckkehr(benutzer_id=z.id, anmeldename=z.anmeldename) for z in zeilen]


def vermerke(
    pruef: Connection,
    *,
    haushalt_id: uuid.UUID,
    handelnder: uuid.UUID,
    zurueck: list[Rueckkehr],
) -> None:
    """Die Wiederherstellung ins Audit-Log der Prüfdatenbank eintragen (E-55, E-56)."""
    entitaeten = [("haushalt", haushalt_id)] + [("benutzer", r.benutzer_id) for r in zurueck]
    pruef.execute(
        insert(AuditEintrag),
        [
            {
                "haushalt_id": haushalt_id,
                "benutzer_id": handelnder,
                "zugang": ZUGANG,
                "entitaet_typ": typ,
                "entitaet_id": entitaet_id,
                "aktion": WIEDERHERSTELLEN,
            }
            for typ, entitaet_id in entitaeten
        ],
    )


def zurueckgekehrte(session: Session, haushalt_id: uuid.UUID) -> set[uuid.UUID]:
    """Aktive Benutzer, die eine Wiederherstellung nach ihrem Entfernen zurückgebracht hat."""
    return set(
        session.scalars(
            select(Benutzer.id)
            .where(Benutzer.haushalt_id == haushalt_id, Benutzer.deaktiviert_am.is_(None))
            .where(
                select(AuditEintrag.id)
                .where(
                    AuditEintrag.haushalt_id == haushalt_id,
                    AuditEintrag.entitaet_typ == "benutzer",
                    AuditEintrag.entitaet_id == Benutzer.id,
                    AuditEintrag.aktion == WIEDERHERSTELLEN,
                    or_(
                        Benutzer.behalten_am.is_(None),
                        AuditEintrag.zeitpunkt > Benutzer.behalten_am,
                    ),
                )
                .exists()
            )
        )
    )


class BehaltenNichtErlaubtError(PermissionError):
    """Nur ein aktiver Verwalter behält eine zurückgekehrte Person."""


class NichtZurueckgekehrtError(ValueError):
    """Die Person ist aktiv, aber keine Wiederherstellung hat sie zurückgebracht, oder sie ist
    schon behalten."""


class PersonUnbekanntError(LookupError):
    """Im Haushalt gibt es keinen Benutzer mit dieser ID."""


def behalte(
    session: Session,
    *,
    handelnder: Benutzer,
    benutzer_id: uuid.UUID,
    zeitpunkt: datetime,
) -> None:
    """Eine zurückgekehrte Person bewusst behalten (Fachkonzept 11.1, E-56; Entscheidung vom
    15.12.2026).

    Setzt ``benutzer.behalten_am``; der Trigger des Audit-Logs hält die Änderung fest (E-55).
    Danach gilt die Person nicht mehr als zurückgekehrt, bis eine spätere Wiederherstellung sie
    erneut zurückbringt.

    Raises:
        BehaltenNichtErlaubtError: wenn der Handelnde kein aktiver Verwalter ist.
        PersonUnbekanntError: wenn es die Person im Haushalt nicht gibt.
        NichtZurueckgekehrtError: wenn die Person nicht als zurückgekehrt gilt, auch wenn sie
            entfernt ist.
    """
    if not handelnder.verwalter or handelnder.deaktiviert_am is not None:
        raise BehaltenNichtErlaubtError
    person = session.scalar(
        select(Benutzer)
        .where(Benutzer.id == benutzer_id, Benutzer.haushalt_id == handelnder.haushalt_id)
        .with_for_update()
    )
    if person is None:
        raise PersonUnbekanntError
    if person.id not in zurueckgekehrte(session, handelnder.haushalt_id):
        raise NichtZurueckgekehrtError
    person.behalten_am = zeitpunkt
    session.flush()
