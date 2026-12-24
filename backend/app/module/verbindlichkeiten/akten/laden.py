# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akten laden, als Eingaben für Berechnung, Fristen, Verjährung und Status (E-21).

Zinsen, Anrechnung, Fristen und Status werden nicht gespeichert, sondern aus diesen Eingaben
berechnet. Ein Ereignis ``zahlung``, dessen Buchung storniert ist, gilt als nie geschehen
(E-26): Es fehlt in ``zahlungen`` und ``ereignisse`` und steht nur in ``erfasst``. Ebenso fehlt
eine aufgeteilte Nebenforderung in ``bestandteile``; sie steht nur in ``aufgeteilt`` (E-65).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, aliased

from app.kern.haushalt import Haushalt
from app.kern.ledger import Buchung, Posting
from app.kern.sicherheit import Person
from app.kern.zeit import tag_von
from app.module.verbindlichkeiten.akten.aktenzeichen import (
    Aktenzeichen,
    aktenzeichen_der_akten,
    erstes_zeichen,
)
from app.module.verbindlichkeiten.akten.anlegen import (
    ereignis_aus,
    stornierte_bestandteile,
    zahlungskonto_id,
)
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError
from app.module.verbindlichkeiten.akten.rechte import sichtbar
from app.module.verbindlichkeiten.akten.titel import Titel, titel_der_akten
from app.module.verbindlichkeiten.db import (
    Akte,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisZeile,
    Glaeubiger,
    ZinsregelZeile,
)
from app.module.verbindlichkeiten.domain import (
    OHNE_WIRKUNG,
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Erlass,
    Gruppe,
    Stelle,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zahlung,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
    erlasse_aus,
)


@dataclass(frozen=True, slots=True)
class AktenKopf:
    """Was die Aktenliste von einer Akte zeigt."""

    id: uuid.UUID
    glaeubiger_id: uuid.UUID
    glaeubiger_name: str
    richtung: str
    verbraucherdarlehen: bool
    angelegt_am: datetime
    eroeffnet_am: date
    """Tag der Eröffnung (Kap. 4.3, E-63)."""
    irrtuemlich: bool = False
    """Als irrtümlich angelegt geschlossen (E-46)."""
    oeffentlich_rechtlich: bool = False
    """Öffentlich-rechtliche Forderung (E-59, P-26)."""
    sprachmodell_andere: bool = False
    """Andere dürfen die Akte mit einem Sprachmodell besprechen (E-66)."""
    aktenzeichen: tuple[Aktenzeichen, ...] = ()
    """Alle Aktenzeichen der Akte in der Reihenfolge der Erfassung (E-59)."""

    @property
    def aktenzeichen_glaeubiger(self) -> str | None:
        """Das zuerst erfasste Aktenzeichen des Gläubigers, für Listen und Übersichten."""
        return erstes_zeichen(self.aktenzeichen, Stelle.GLAEUBIGER)


@dataclass(frozen=True, slots=True)
class ErfasstesEreignis:
    """Ein gespeichertes Ereignis mit seiner ID; bei Zahlungen mit Betrag und Storno."""

    id: uuid.UUID
    ereignis: Ereignis
    erfasst_am: datetime
    betrag: Decimal | None = None
    storniert: bool = False


@dataclass(frozen=True, slots=True)
class Akteninhalt:
    """Eine Akte mit allen Eingaben ihrer Berechnung."""

    kopf: AktenKopf
    parameter: Aktenparameter
    verbraucherdarlehen: bool
    haushalt_land: str | None
    bestandteile: tuple[Bestandteil, ...]
    zahlungen: tuple[Zahlung, ...]
    ereignisse: tuple[Ereignis, ...]
    erfasst: tuple[ErfasstesEreignis, ...]
    titel: tuple[Titel, ...] = ()
    """Die Titel der Akte in der Reihenfolge der Erfassung (E-59)."""
    aufgeteilt: tuple[tuple[Bestandteil, date], ...] = ()
    """Aufgeteilte Nebenforderungen mit dem Tag der Aufteilung; die Berechnung lässt sie weg,
    die Akte zeigt sie (E-65)."""
    storniert: tuple[tuple[Bestandteil, date], ...] = ()
    """Stornierte Bestandteile mit dem Tag des Stornos; die Berechnung lässt sie weg, die Akte
    zeigt sie (Kap. 4.1)."""

    @property
    def erlasse(self) -> tuple[Erlass, ...]:
        """Die Erlasse unter den Ereignissen als Eingaben der Berechnung (Kap. 5.2, E-58)."""
        return erlasse_aus(self.ereignisse)


def akten(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    auch_irrtuemliche: bool = False,
    person: Person | None = None,
) -> list[AktenKopf]:
    """Akten des Haushalts, die zuletzt angelegte zuerst.

    Als irrtümlich angelegt geschlossene Akten fehlen, außer mit ``auch_irrtuemliche``
    (E-46). Normal geschlossene Akten sind dabei (Kap. 6). Mit ``person`` nur die Akten, die
    sie sieht (Kap. 11.1, Rechte).
    """
    irrtuemlich = (
        exists()
        .where(
            EreignisZeile.akte_id == Akte.id,
            EreignisZeile.typ == Ereignistyp.AKTE_IRRTUEMLICH.value,
        )
        .label("irrtuemlich")
    )
    abfrage = (
        select(Akte, Glaeubiger.name, irrtuemlich)
        .join(Glaeubiger, Glaeubiger.id == Akte.glaeubiger_id)
        .where(Akte.haushalt_id == haushalt_id)
        .order_by(Akte.angelegt_am.desc(), Akte.id)
    )
    if person is not None:
        abfrage = abfrage.where(sichtbar(person))
    zeilen = [
        (akte, name, markiert)
        for akte, name, markiert in session.execute(abfrage).all()
        if auch_irrtuemliche or not markiert
    ]
    zeichen = aktenzeichen_der_akten(session, (akte.id for akte, _, _ in zeilen))
    return [
        _kopf(akte, name, irrtuemlich=markiert, aktenzeichen=zeichen.get(akte.id, ()))
        for akte, name, markiert in zeilen
    ]


def lade_akte(session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> Akteninhalt:
    """Akte mit allen Eingaben laden.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        ValueError: wenn ein gespeicherter Wert keinem Fachbegriff entspricht.
    """
    zeile = session.execute(
        select(Akte, Glaeubiger.name, Haushalt.bundesland)
        .join(Glaeubiger, Glaeubiger.id == Akte.glaeubiger_id)
        .join(Haushalt, Haushalt.id == Akte.haushalt_id)
        .where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id)
    ).one_or_none()
    if zeile is None:
        raise AkteUnbekanntError(str(akte_id))
    akte, name, land = zeile
    erfasst = _erfasst(session, akte_id)
    gueltig = [e for e in erfasst if not e.storniert]
    irrtuemlich = any(e.ereignis.typ is Ereignistyp.AKTE_IRRTUEMLICH for e in erfasst)
    aufteilung = {
        kennung: e.ereignis.datum
        for e in gueltig
        if e.ereignis.typ is Ereignistyp.NEBENFORDERUNG_AUFGETEILT and e.ereignis.datum
        for kennung in e.ereignis.bestandteile
    }
    # In einer irrtümlich angelegten Akte ist jede Buchung storniert; sie zeigt sie als Ganzes.
    storniert = {
        kennung: tag_von(zeitpunkt)
        for kennung, zeitpunkt in stornierte_bestandteile(session, akte_id).items()
        if not irrtuemlich and kennung not in aufteilung
    }
    alle = _bestandteile(session, akte_id)
    return Akteninhalt(
        kopf=_kopf(
            akte,
            name,
            irrtuemlich=irrtuemlich,
            aktenzeichen=aktenzeichen_der_akten(session, [akte_id]).get(akte_id, ()),
        ),
        parameter=_parameter(session, akte),
        verbraucherdarlehen=akte.verbraucherdarlehen,
        haushalt_land=land,
        bestandteile=tuple(
            b for b in alle if b.kennung not in aufteilung and b.kennung not in storniert
        ),
        zahlungen=tuple(
            Zahlung(e.ereignis.datum, e.betrag)
            for e in sorted(gueltig, key=_reihenfolge)
            if e.betrag is not None and e.ereignis.datum is not None
        ),
        # Schriftverkehr wirkt auf nichts, was das Programm berechnet (E-57).
        ereignisse=tuple(e.ereignis for e in gueltig if e.ereignis.typ not in OHNE_WIRKUNG),
        erfasst=erfasst,
        titel=titel_der_akten(session, [akte_id]).get(akte_id, ()),
        aufgeteilt=tuple((b, aufteilung[b.kennung]) for b in alle if b.kennung in aufteilung),
        storniert=tuple((b, storniert[b.kennung]) for b in alle if b.kennung in storniert),
    )


def _kopf(
    akte: Akte, name: str, *, irrtuemlich: bool, aktenzeichen: tuple[Aktenzeichen, ...]
) -> AktenKopf:
    return AktenKopf(
        id=akte.id,
        glaeubiger_id=akte.glaeubiger_id,
        glaeubiger_name=name,
        richtung=akte.richtung,
        verbraucherdarlehen=akte.verbraucherdarlehen,
        angelegt_am=akte.angelegt_am,
        eroeffnet_am=akte.eroeffnet_am,
        irrtuemlich=irrtuemlich,
        oeffentlich_rechtlich=akte.oeffentlich_rechtlich,
        sprachmodell_andere=akte.sprachmodell_andere,
        aktenzeichen=aktenzeichen,
    )


def _parameter(session: Session, akte: Akte) -> Aktenparameter:
    tage = session.scalars(select(AkteTeilungstag.tag).where(AkteTeilungstag.akte_id == akte.id))
    return Aktenparameter(
        anrechnung=Anrechnungsregel(akte.anrechnung),
        tageszaehlung=Tageszaehlung(akte.tageszaehlung),
        zinsbeginn=Zinsbeginn(akte.zinsbeginn),
        zahltag=Zahltag(akte.zahltag),
        teilung=Teilung(akte.teilung),
        teilungstage=frozenset(tage),
        reihenfolge=tuple(Gruppe(g) for g in akte.reihenfolge) if akte.reihenfolge else None,
    )


def _bestandteile(session: Session, akte_id: uuid.UUID) -> tuple[Bestandteil, ...]:
    zeilen = session.scalars(
        select(BestandteilZeile)
        .where(BestandteilZeile.akte_id == akte_id)
        .order_by(BestandteilZeile.entstanden_am.asc().nulls_first(), BestandteilZeile.laufnummer)
    ).all()
    regeln: dict[uuid.UUID, list[Zinsregel]] = {z.id: [] for z in zeilen}
    for regel in session.scalars(
        select(ZinsregelZeile)
        .where(ZinsregelZeile.bestandteil_id.in_(regeln))
        # Reihenfolge des Bestandteils (Beginn aufsteigend, ohne Beginn zuerst); auf ihren Index
        # beziehen sich die Zinskonten einer Festschreibung (Kap. 4.2).
        .order_by(ZinsregelZeile.ab.asc().nulls_first())
    ):
        regeln[regel.bestandteil_id].append(
            Zinsregel(
                Zinsregeltyp(regel.typ),
                ab=regel.ab,
                bis=regel.bis,
                aufschlag=regel.aufschlag,
                satz=regel.satz,
            )
        )
    return tuple(
        Bestandteil(
            z.kennung,
            Bestandteilart(z.art),
            z.ursprungsbetrag,
            regeln[z.id],
            z.entstanden_am,
            faellig_am=z.faellig_am,
            kenntnis_am=z.kenntnis_am,
        )
        for z in zeilen
    )


def _erfasst(session: Session, akte_id: uuid.UUID) -> tuple[ErfasstesEreignis, ...]:
    """Alle Ereignisse der Akte in der Reihenfolge von ``_reihenfolge``."""
    konto_id = zahlungskonto_id(session, akte_id)
    storno = aliased(Buchung)
    zeilen = session.execute(
        select(EreignisZeile, Posting.betrag, storno.id.is_not(None))
        .outerjoin(
            Posting,
            (Posting.buchung_id == EreignisZeile.buchung_id) & (Posting.konto_id == konto_id),
        )
        .outerjoin(storno, storno.storno_von == EreignisZeile.buchung_id)
        .where(EreignisZeile.akte_id == akte_id)
    ).all()
    erfasst = [
        ErfasstesEreignis(
            id=zeile.id,
            ereignis=ereignis_aus(
                zeile.typ, zeile.datum, zeile.details, zeile.titel_id, zeile.uhrzeit
            ),
            erfasst_am=zeile.erfasst_am,
            betrag=betrag,
            storniert=bool(storniert),
        )
        for zeile, betrag, storniert in zeilen
    ]
    return tuple(sorted(erfasst, key=_reihenfolge))


def _reihenfolge(e: ErfasstesEreignis) -> tuple[bool, date, time, datetime, str]:
    """Nach Datum (ohne Datum zuletzt), an einem Tag nach Uhrzeit (ohne Uhrzeit zuerst), dann
    nach Erfassung (Chronik, E-57)."""
    datum = e.ereignis.datum
    return (
        datum is None,
        datum or date.min,
        e.ereignis.uhrzeit or time.min,
        e.erfasst_am,
        str(e.id),
    )
