# SPDX-License-Identifier: AGPL-3.0-or-later
"""Festschreibung speichern, buchen und die Konten der Akte sperren (Fachkonzept Kap. 4.5, 5.2
Schritt 7; E-25 bis E-29).

Gerechnet wird nur in ``festschreibung.festschreiben()``; hier entstehen daraus die Zeile in
``festschreibung``, die Buchungen im Ledger mit ihren Zeilen in ``festschreibung_buchung`` und
die Sperre der Konten der Akte, alles in der Transaktion des Aufrufers. Scheitert ein Schritt,
rollt der Aufrufer zurück; dann steht nichts davon.

Der Grundsatz ist selbst gesetzt, in Anlehnung an die Grundsätze ordnungsmäßiger Buchführung:
Was festgeschrieben ist, bleibt stehen, Fehler werden im offenen Zeitraum berichtigt. Er ist keine
Rechtsregel (Kap. 5.2 Schritt 7, Begründung).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.kern.ledger import (
    Buchung,
    Konto,
    Posting,
    PostingEingabe,
    buche,
    halte_konten,
    sperre_konten,
)
from app.kern.stammdaten import Basiszinsreihe
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.akten.anlegen import ERLASS as KONTO_ERLASS
from app.module.verbindlichkeiten.akten.anlegen import (
    ROLLE_ZAHLUNGEN,
    ZINSAUFWAND,
    erlasskonto,
    finde_konto,
)
from app.module.verbindlichkeiten.akten.fehler import (
    AkteUnbekanntError,
    FestschreibungNichtMoeglichError,
)
from app.module.verbindlichkeiten.akten.irrtuemlich import pruefe_offen
from app.module.verbindlichkeiten.akten.laden import Akteninhalt, lade_akte
from app.module.verbindlichkeiten.db import (
    Akte,
    AkteKonto,
    BestandteilZeile,
    Festschreibung,
    FestschreibungBuchung,
    ZinsregelZeile,
)
from app.module.verbindlichkeiten.domain import Bestandteilart, EingabeUngueltigError
from app.module.verbindlichkeiten.festschreibung import (
    Bestandteilkonto,
    Buchungsart,
    Festschreibungsposten,
    Gegenkonto,
    festschreiben,
    sortiere,
)
from app.module.verbindlichkeiten.festschreibung import Konto as Festschreibungskonto
from app.module.verbindlichkeiten.status import stand_uebernommen
from app.rechenwerk.berechnung import berechne

PRAEFIX: Final = "verbindlichkeiten."

# Buchungstexte (Kap. 5.2 Schritt 7: Der Text nennt den Zeitraum).
_GEGENSTAND: Final = {
    Buchungsart.ZINSLAUF: "der Zinsen",
    Buchungsart.ANRECHNUNG: "der Anrechnung",
    Buchungsart.ERLASS: "des Erlasses",
}


@dataclass(frozen=True, slots=True)
class Festschreibungsbetrag:
    """Betrag einer Buchung der Festschreibung auf einem Konto; Soll positiv (Kap. 4.1)."""

    konto: str
    betrag: Decimal


@dataclass(frozen=True, slots=True)
class Festschreibungsbuchung:
    """Buchung einer Festschreibung; ``korrigiert`` ist bei einer Korrekturbuchung der Stichtag
    des korrigierten Zeitraums, sonst ``None`` (Kap. 5.2 Schritt 7)."""

    buchung_id: uuid.UUID
    art: Buchungsart
    korrigiert: date | None
    text: str | None
    posten: tuple[Festschreibungsbetrag, ...]


@dataclass(frozen=True, slots=True)
class Festschreibungseintrag:
    """Festschreibung einer Akte mit ihrem Zeitraum und ihren Buchungen (Kap. 4.5).

    Der Zeitraum reicht vom Tag nach ``vorige`` bis einschließlich ``stichtag``; ohne ``vorige``
    umfasst er alles bis zum Stichtag.
    """

    id: uuid.UUID
    stichtag: date
    vorige: date | None
    erfasst_am: datetime
    buchungen: tuple[Festschreibungsbuchung, ...]


@dataclass(frozen=True, slots=True)
class _Konten:
    """Konten der Akte und des Haushalts, wie ``festschreiben()`` sie benennt (Kap. 4.2)."""

    nach_id: dict[uuid.UUID, Festschreibungskonto]
    kennungen: tuple[str, ...]

    def id_von(self, konto: Festschreibungskonto) -> uuid.UUID | None:
        for konto_id, name in self.nach_id.items():
            if name == konto:
                return konto_id
        return None


def festschreibe(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    stichtag: date,
    heute: date,
    reihe: Basiszinsreihe,
) -> uuid.UUID:
    """Akte zum ``stichtag`` festschreiben (Kap. 5.2 Schritt 7, E-25 bis E-28); ohne Commit.

    - Der Stichtag liegt nach dem der vorigen Festschreibung und höchstens auf dem Vortag von
      ``heute``, dem Tag der Erfassung in der Zeitzone der Installation (E-25).
    - Die Konten der Akte werden gehalten, bevor gerechnet wird (Kap. 4.4).
    - Solange die Akte das Merkmal ``stand_uebernommen`` trägt oder eine nicht aufgeteilte
      Nebenforderung hat, wird nicht festgeschrieben (E-65).
    - Gebucht wird, was ``festschreiben()`` aus der Berechnung ergibt, je Art und Zeitraum eine
      Buchung mit Buchungsdatum und Wertstellung am Stichtag, ``stornierbar = false`` (E-28).
      Korrekturbuchungen verweisen auf die Festschreibung, deren Zeitraum sie korrigieren.
    - Danach werden die Konten der Akte bis zum Stichtag gesperrt (E-27); die Konten je Haushalt
      nicht. Die Festschreibung wird auch gespeichert, wenn nichts zu buchen ist.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        FestschreibungNichtMoeglichError: wenn die Akte mit Stand übernommen und noch nicht als
            vollständig markiert ist oder eine nicht aufgeteilte Nebenforderung hat (E-65).
        EingabeUngueltigError: wenn der Stichtag nicht nach dem vorigen oder nach dem Vortag
            liegt.
        KontoBelegtError: wenn gerade eine andere Transaktion auf einem Konto der Akte bucht.
        StammdatenError: wenn für die Berechnung Stammdaten fehlen.
    """
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))
    pruefe_offen(session, akte_id)
    vortag = heute - timedelta(days=1)
    if stichtag > vortag:
        msg = f"Der Stichtag liegt höchstens auf dem Vortag ({datum_text(vortag)})."
        raise EingabeUngueltigError(msg)
    vorige = _festschreibungen(session, akte_id)
    if vorige and stichtag <= vorige[-1].stichtag:
        msg = (
            "Der Stichtag liegt nach dem der vorigen Festschreibung"
            f" ({datum_text(vorige[-1].stichtag)})."
        )
        raise EingabeUngueltigError(msg)

    konten_der_akte = _konten_der_akte(session, akte_id)
    halte_konten(session, konto_ids=konten_der_akte)
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    _pruefe_vollstaendig(inhalt)
    konten = _konten(session, haushalt_id, akte_id)
    posten = festschreiben(
        stichtag,
        [f.stichtag for f in vorige],
        lambda tag: berechne(
            inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, tag, reihe, inhalt.erlasse
        ),
        _gebucht(session, akte_id, konten),
        # Auch stornierte: Was für sie gebucht ist, nimmt eine Korrekturbuchung zurück (E-25).
        konten.kennungen,
    )

    festschreibung = Festschreibung(akte_id=akte_id, stichtag=stichtag)
    session.add(festschreibung)
    session.flush()
    nach_stichtag = {f.stichtag: f for f in vorige}
    gruppen: dict[tuple[Buchungsart, date | None], list[Festschreibungsposten]] = {}
    for p in posten:
        gruppen.setdefault((p.art, p.korrigiert), []).append(p)
    for (art, korrigiert), gruppe in gruppen.items():
        postings = [
            PostingEingabe(_konto_id(session, haushalt_id, konten, p.konto), p.betrag)
            for p in gruppe
        ]
        if korrigiert is None:
            text = f"Festschreibung {_GEGENSTAND[art]} {_zeitraum(vorige, stichtag)}"
            bezug = None
        else:
            text = f"Korrektur {_GEGENSTAND[art]} {_zeitraum(vorige, korrigiert)}"
            bezug = nach_stichtag[korrigiert].id
        buchung = buche(
            session,
            haushalt_id=haushalt_id,
            art=f"{PRAEFIX}{art.value}",
            wertstellung=stichtag,
            postings=postings,
            text=text,
            buchungsdatum=stichtag,
            stornierbar=False,
        )
        session.add(
            FestschreibungBuchung(
                festschreibung_id=festschreibung.id, buchung_id=buchung.id, korrigiert=bezug
            )
        )
    session.flush()
    sperre_konten(session, konto_ids=konten_der_akte, bis=stichtag)
    return festschreibung.id


def _pruefe_vollstaendig(inhalt: Akteninhalt) -> None:
    """Eine mit Stand übernommene Akte wird erst festgeschrieben, wenn sie als vollständig
    markiert und ihre Nebenforderung aufgeteilt ist (E-65)."""
    if stand_uebernommen(inhalt.ereignisse):
        msg = (
            "Die Akte wurde mit ihrem Stand übernommen. Festschreiben lässt sie sich erst, wenn"
            " sie als vollständig markiert ist."
        )
        raise FestschreibungNichtMoeglichError(msg)
    if any(b.art is Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT for b in inhalt.bestandteile):
        msg = (
            "Die Akte hat eine Nebenforderung, die noch nicht aufgeteilt ist. Festschreiben lässt"
            " sie sich erst nach der Aufteilung."
        )
        raise FestschreibungNichtMoeglichError(msg)


def gebuchte_posten(session: Session, *, akte_id: uuid.UUID) -> tuple[Festschreibungsposten, ...]:
    """Posten aller Festschreibungen der Akte aus dem Ledger, je Festschreibung in der
    Reihenfolge aus Kap. 12, die Festschreibungen nach ihrem Stichtag."""
    akte = session.get(Akte, akte_id)
    if akte is None:
        raise AkteUnbekanntError(str(akte_id))
    konten = _konten(session, akte.haushalt_id, akte_id)
    posten = _gebucht(session, akte_id, konten)
    ergebnis: list[Festschreibungsposten] = []
    for festschreibung in _festschreibungen(session, akte_id):
        ergebnis.extend(
            sortiere((p for p in posten if p.stichtag == festschreibung.stichtag), konten.kennungen)
        )
    return tuple(ergebnis)


def festschreibungen(session: Session, *, akte_id: uuid.UUID) -> tuple[Festschreibungseintrag, ...]:
    """Festschreibungen der Akte nach Stichtag, mit ihren Buchungen und deren Beträgen je Konto
    (Kap. 4.5). Ohne Prüfung des Haushalts; die übernimmt der Aufrufer."""
    zeilen = _festschreibungen(session, akte_id)
    stichtag_von = {f.id: f.stichtag for f in zeilen}
    buchungen: dict[uuid.UUID, list[Festschreibungsbuchung]] = {f.id: [] for f in zeilen}
    abfrage = (
        select(FestschreibungBuchung, Buchung)
        .join(Buchung, Buchung.id == FestschreibungBuchung.buchung_id)
        .where(FestschreibungBuchung.festschreibung_id.in_(stichtag_von))
    )
    for verweis, buchung in session.execute(abfrage):
        betraege = session.execute(
            select(Konto.bezeichnung, Posting.betrag)
            .join(Konto, Konto.id == Posting.konto_id)
            .where(Posting.buchung_id == buchung.id)
            .order_by(Posting.betrag.desc(), Konto.bezeichnung)
        )
        buchungen[verweis.festschreibung_id].append(
            Festschreibungsbuchung(
                buchung_id=buchung.id,
                art=Buchungsart(buchung.art.removeprefix(PRAEFIX)),
                korrigiert=stichtag_von[verweis.korrigiert] if verweis.korrigiert else None,
                text=buchung.text,
                posten=tuple(Festschreibungsbetrag(k, b) for k, b in betraege),
            )
        )
    return tuple(
        Festschreibungseintrag(
            id=f.id,
            stichtag=f.stichtag,
            vorige=zeilen[nummer - 1].stichtag if nummer else None,
            erfasst_am=f.erfasst_am,
            buchungen=tuple(sorted(buchungen[f.id], key=_reihenfolge)),
        )
        for nummer, f in enumerate(zeilen)
    )


def _reihenfolge(buchung: Festschreibungsbuchung) -> tuple[int, bool, date]:
    """Nach Art wie in Kap. 12, darin die Buchung des eigenen Zeitraums vor den Korrekturen."""
    korrigiert = buchung.korrigiert or date.min
    return (list(Buchungsart).index(buchung.art), buchung.korrigiert is not None, korrigiert)


def _festschreibungen(session: Session, akte_id: uuid.UUID) -> list[Festschreibung]:
    return list(
        session.scalars(
            select(Festschreibung)
            .where(Festschreibung.akte_id == akte_id)
            .order_by(Festschreibung.stichtag)
        )
    )


def _zeitraum(vorige: Sequence[Festschreibung], stichtag: date) -> str:
    """Zeitraum der Festschreibung mit diesem Stichtag als Text (Kap. 4.5)."""
    frueher = [f.stichtag for f in vorige if f.stichtag < stichtag]
    if not frueher:
        return f"bis {datum_text(stichtag)}"
    return f"vom {datum_text(frueher[-1] + timedelta(days=1))} bis {datum_text(stichtag)}"


def _konten_der_akte(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(session.scalars(select(AkteKonto.konto_id).where(AkteKonto.akte_id == akte_id)))


def _konten(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> _Konten:
    """Konten mit ihren Namen aus ``festschreiben()``; Zinskonten nach dem Index ihrer Zinsregel
    in der Reihenfolge, in der ``lade_akte`` sie liefert (Kap. 4.2)."""
    nach_id: dict[uuid.UUID, Festschreibungskonto] = {}
    zeilen = session.scalars(
        select(BestandteilZeile)
        .where(BestandteilZeile.akte_id == akte_id)
        .order_by(BestandteilZeile.entstanden_am.asc().nulls_first(), BestandteilZeile.laufnummer)
    ).all()
    for zeile in zeilen:
        nach_id[zeile.konto_id] = Bestandteilkonto(zeile.kennung, None)
        regeln = session.scalars(
            select(ZinsregelZeile)
            .where(ZinsregelZeile.bestandteil_id == zeile.id)
            .order_by(ZinsregelZeile.ab.asc().nulls_first())
        )
        for index, regel in enumerate(regeln):
            if regel.konto_id is not None:
                nach_id[regel.konto_id] = Bestandteilkonto(zeile.kennung, index)
    zahlungskonto = session.scalars(
        select(Konto.id)
        .join(AkteKonto, AkteKonto.konto_id == Konto.id)
        .where(AkteKonto.akte_id == akte_id, Konto.rolle == ROLLE_ZAHLUNGEN)
    ).one()
    nach_id[zahlungskonto] = Gegenkonto.ZAHLUNGEN
    for (rolle, _, _), gegenkonto in (
        (ZINSAUFWAND, Gegenkonto.ZINSAUFWAND),
        (KONTO_ERLASS, Gegenkonto.ERLASS),
    ):
        if (konto := finde_konto(session, haushalt_id, rolle)) is not None:
            nach_id[konto.id] = gegenkonto
    return _Konten(nach_id, tuple(z.kennung for z in zeilen))


def _konto_id(
    session: Session, haushalt_id: uuid.UUID, konten: _Konten, konto: Festschreibungskonto
) -> uuid.UUID:
    """ID des Kontos; das Konto „Erlass“ entsteht bei der ersten Festschreibung mit Erlass."""
    konto_id = konten.id_von(konto)
    if konto_id is not None:
        return konto_id
    if konto == Gegenkonto.ERLASS:
        konto_id = erlasskonto(session, haushalt_id).id
        konten.nach_id[konto_id] = Gegenkonto.ERLASS
        return konto_id
    msg = f"Konto {konto} fehlt in der Akte."
    raise LookupError(msg)


def _gebucht(
    session: Session, akte_id: uuid.UUID, konten: _Konten
) -> tuple[Festschreibungsposten, ...]:
    """Posten der früheren Festschreibungen der Akte, aus Ledger und ``festschreibung_buchung``
    zurückgelesen (Kap. 5.2 Schritt 7: als gebucht zählen nur diese Buchungen)."""
    eigene = aliased(Festschreibung)
    korrigierte = aliased(Festschreibung)
    abfrage = (
        select(
            eigene.stichtag,
            korrigierte.stichtag,
            Buchung.art,
            Posting.konto_id,
            Posting.betrag,
        )
        .select_from(FestschreibungBuchung)
        .join(eigene, eigene.id == FestschreibungBuchung.festschreibung_id)
        .outerjoin(korrigierte, korrigierte.id == FestschreibungBuchung.korrigiert)
        .join(Buchung, Buchung.id == FestschreibungBuchung.buchung_id)
        .join(Posting, Posting.buchung_id == Buchung.id)
        .where(eigene.akte_id == akte_id)
    )
    return tuple(
        Festschreibungsposten(
            stichtag,
            Buchungsart(art.removeprefix(PRAEFIX)),
            korrigiert,
            konten.nach_id[konto_id],
            betrag,
        )
        for stichtag, korrigiert, art, konto_id, betrag in session.execute(abfrage)
    )
