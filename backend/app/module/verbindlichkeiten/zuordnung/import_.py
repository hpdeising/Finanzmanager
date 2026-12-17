# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnung und Bestätigung importierter Zahlungen (Fachkonzept Kap. 8, Schritte 4 bis 6).

Der Kern speichert die Zahlungskandidaten eines Importlaufs (``app.kern.import_``). Das
Modul schlägt je offener Zeile eine Akte vor und bucht erst nach der Bestätigung des Nutzers
je Akte eine Zahlung: Buchung ``verbindlichkeiten.zahlung`` und Ereignis ``zahlung`` mit der
Wertstellung der Zeile (Kap. 4.3, E-39). Danach meldet es die Buchungen dem Kern, der die
Zeile als gebucht markiert. Ohne Bestätigung wird nichts gebucht.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.kern.import_ import (
    ImportZeile,
    Zeilenstatus,
    ZeileUnbekanntError,
    kandidaten,
    lauf,
    markiere_gebucht,
)
from app.kern.stammdaten import Basiszinsreihe, StammdatenFehlenError
from app.module.verbindlichkeiten.akten import aktenzeichen_der_akten, erfasse_zahlung, lade_akte
from app.module.verbindlichkeiten.akten.anlegen import ereignis_aus
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Akte, EreignisZeile, Glaeubiger
from app.module.verbindlichkeiten.domain import (
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Zahlung,
)
from app.module.verbindlichkeiten.status import tilgende_erlasse
from app.module.verbindlichkeiten.zuordnung.vorschlag import AktenMerkmal, Vorschlag, schlage_vor

VERGLEICHSEREIGNISSE = frozenset(
    {Ereignistyp.VERGLEICH_VEREINBART, Ereignistyp.VERGLEICH_GESCHEITERT, Ereignistyp.ERLASS}
)


@dataclass(frozen=True, slots=True)
class ZeilenVorschlag:
    zeile_id: uuid.UUID
    vorschlag: Vorschlag


@dataclass(frozen=True, slots=True)
class Zuordnung:
    """Teil einer Zeile, der einer Akte zugeordnet wird."""

    akte_id: uuid.UUID
    betrag: Decimal


def vorschlaege(
    session: Session,
    haushalt_id: uuid.UUID,
    lauf_id: uuid.UUID,
    *,
    basiszinsreihe: Basiszinsreihe,
    nur_akten: Collection[uuid.UUID] | None = None,
) -> list[ZeilenVorschlag]:
    """Vorschläge für die offenen Zeilen eines Laufs, in der Reihenfolge der Datei.

    Mit ``nur_akten`` kommen nur diese Akten in Frage, etwa die, die eine Person bearbeiten
    darf (Kap. 11.1, Rechte). ``basiszinsreihe`` braucht die Berechnung, die entscheidet, ob ein
    Erlass einen vereinbarten Vergleich beendet (Kap. 6, E-58).

    Raises:
        LaufUnbekanntError: wenn es den Lauf im Haushalt nicht gibt.
    """
    gefunden = lauf(session, haushalt_id, lauf_id)
    akten = _merkmale(session, haushalt_id, nur_akten, basiszinsreihe)
    return [
        ZeilenVorschlag(
            k.zeile.id,
            schlage_vor(
                k.zeile.gegen_iban,
                k.zeile.verwendungszweck,
                akten,
                betrag=k.zeile.betrag,
                datum=k.zeile.datum,
            ),
        )
        for k in kandidaten(session, gefunden)
        if k.zeile.status == Zeilenstatus.OFFEN.value
    ]


def _merkmale(
    session: Session,
    haushalt_id: uuid.UUID,
    nur_akten: Collection[uuid.UUID] | None,
    basiszinsreihe: Basiszinsreihe,
) -> list[AktenMerkmal]:
    """Merkmale der Akten für Vorschläge; als irrtümlich angelegt geschlossene fehlen (E-46)."""
    irrtuemlich = exists().where(
        EreignisZeile.akte_id == Akte.id,
        EreignisZeile.typ == Ereignistyp.AKTE_IRRTUEMLICH.value,
    )
    zeilen = session.execute(
        select(Akte.id, Glaeubiger.iban)
        .join(Glaeubiger, Glaeubiger.id == Akte.glaeubiger_id)
        .where(Akte.haushalt_id == haushalt_id, ~irrtuemlich)
        .order_by(Akte.angelegt_am, Akte.id)
    ).all()
    if nur_akten is not None:
        zeilen = [(akte_id, iban) for akte_id, iban in zeilen if akte_id in nur_akten]
    plaene: dict[uuid.UUID, list[Ereignis]] = defaultdict(list)
    for zeile in session.scalars(
        select(EreignisZeile)
        .join(Akte, Akte.id == EreignisZeile.akte_id)
        .where(
            Akte.haushalt_id == haushalt_id,
            EreignisZeile.typ.in_(
                [Ereignistyp.RATENPLAN_VEREINBART.value, Ereignistyp.RATENPLAN_BEENDET.value]
            ),
        )
        .order_by(
            EreignisZeile.datum.asc().nulls_last(), EreignisZeile.erfasst_am, EreignisZeile.id
        )
    ):
        if zeile.akte_id is None:  # durch den Join ausgeschlossen; Einträge am Gläubiger (E-57)
            continue
        plaene[zeile.akte_id].append(
            ereignis_aus(zeile.typ, zeile.datum, zeile.details, zeile.titel_id)
        )
    zeichen = aktenzeichen_der_akten(session, (akte_id for akte_id, _ in zeilen))
    vergleiche = _vergleiche(
        session, haushalt_id, [akte_id for akte_id, _ in zeilen], basiszinsreihe
    )
    return [
        AktenMerkmal(
            akte_id,
            iban,
            tuple(z.aktenzeichen for z in zeichen.get(akte_id, ())),
            tuple(plaene[akte_id]),
            *vergleiche.get(akte_id, ((), frozenset[date]())),
        )
        for akte_id, iban in zeilen
    ]


def _vergleiche(
    session: Session,
    haushalt_id: uuid.UUID,
    akten_ids: Sequence[uuid.UUID],
    basiszinsreihe: Basiszinsreihe,
) -> dict[uuid.UUID, tuple[tuple[Ereignis, ...], frozenset[date]]]:
    """Vergleichsereignisse und Tage der tilgenden Erlasse je Akte mit einer Vereinbarung.

    Ob ein Erlass die Restschuld auf 0,00 € bringt, sagt nur die Berechnung (Kap. 6, E-58). Sie
    läuft bis zum letzten Erlass; spätere Zahlungen ändern daran nichts. Fehlt dafür ein
    Basiszinssatz, gilt jeder Erlass als tilgend: Dann schlägt die Vergleichsrate nichts vor,
    statt eine beendete Vereinbarung als laufend zu nehmen.
    """
    mit_vereinbarung = set(
        session.scalars(
            select(EreignisZeile.akte_id).where(
                EreignisZeile.akte_id.in_(akten_ids),
                EreignisZeile.typ == Ereignistyp.VERGLEICH_VEREINBART.value,
            )
        )
    )
    ergebnis: dict[uuid.UUID, tuple[tuple[Ereignis, ...], frozenset[date]]] = {}
    for akte_id in akten_ids:
        if akte_id not in mit_vereinbarung:
            continue
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        vergleich = tuple(e for e in inhalt.ereignisse if e.typ in VERGLEICHSEREIGNISSE)
        erlasse = inhalt.erlasse
        tilgend = frozenset[date]()
        if erlasse:
            try:
                berechnet = berechne(
                    inhalt.parameter,
                    inhalt.bestandteile,
                    inhalt.zahlungen,
                    max(e.datum for e in erlasse),
                    basiszinsreihe,
                    erlasse,
                )
            except StammdatenFehlenError:
                tilgend = frozenset(e.datum for e in erlasse)
            else:
                tilgend = tilgende_erlasse(berechnet)
        ergebnis[akte_id] = (vergleich, tilgend)
    return ergebnis


def bestaetige(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    zeile_id: uuid.UUID,
    zuordnungen: Sequence[Zuordnung],
    duplikat_bestaetigt: bool = False,
) -> list[uuid.UUID]:
    """Bestätigte Zuordnung buchen (Kap. 8, Schritte 5 und 6); liefert die IDs der Ereignisse.

    Je Akte entstehen eine Buchung und ein Ereignis ``zahlung`` mit der Wertstellung der
    Zeile; die Teilbeträge ergeben zusammen den Betrag der Zeile. Ein Duplikat wird nur mit
    ``duplikat_bestaetigt`` gebucht (Entscheidung vom 26.11.2026). Schlägt ein Schritt fehl,
    bleibt nichts gebucht.

    Raises:
        ZeileUnbekanntError: wenn es die Zeile im Haushalt nicht gibt.
        AkteUnbekanntError: wenn eine Akte nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn die Aufteilung nicht aufgeht oder eine Akte doppelt steht.
        AkteGesperrtError: wenn eine Akte als irrtümlich angelegt geschlossen ist (E-46).
        LaufAbgeschlossenError, ZeileNichtBuchbarError: aus dem Kern (``markiere_gebucht``).
    """
    zeile = session.get(ImportZeile, zeile_id)
    if zeile is None or zeile.haushalt_id != haushalt_id:
        raise ZeileUnbekanntError(str(zeile_id))
    _pruefe_aufteilung(zeile.betrag, zuordnungen)
    for zuordnung in zuordnungen:
        lade_akte(session, haushalt_id=haushalt_id, akte_id=zuordnung.akte_id)
    with session.begin_nested():
        ereignisse = [
            erfasse_zahlung(session, akte_id=z.akte_id, zahlung=Zahlung(zeile.datum, z.betrag))
            for z in zuordnungen
        ]
        buchungen = list(
            session.scalars(
                select(EreignisZeile.buchung_id).where(EreignisZeile.id.in_(ereignisse))
            )
        )
        markiere_gebucht(
            session,
            haushalt_id=haushalt_id,
            zeile_id=zeile_id,
            buchung_ids=[b for b in buchungen if b is not None],
            duplikat_bestaetigt=duplikat_bestaetigt,
        )
    return ereignisse


def _pruefe_aufteilung(betrag: Decimal, zuordnungen: Sequence[Zuordnung]) -> None:
    if not zuordnungen:
        msg = "Eine Zahlung wird mindestens einer Akte zugeordnet."
        raise EingabeUngueltigError(msg)
    if len({z.akte_id for z in zuordnungen}) != len(zuordnungen):
        msg = "Jede Akte steht höchstens einmal in der Zuordnung."
        raise EingabeUngueltigError(msg)
    if any(z.betrag <= 0 for z in zuordnungen):
        msg = "Jeder Teilbetrag ist positiv."
        raise EingabeUngueltigError(msg)
    if sum((z.betrag for z in zuordnungen), Decimal(0)) != betrag:
        msg = "Die Teilbeträge ergeben nicht den Betrag der Zeile."
        raise EingabeUngueltigError(msg)
