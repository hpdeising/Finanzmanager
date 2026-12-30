# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze und unbekannte Anfangsstände auf Töpfe verteilen (Fachkonzept Kap. 5.10; E-78).

Der Kontostand der Bank ändert sich dabei nie: Was ein Topf bekommt, fehlt danach unter „noch nicht
zugeordnet“. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import lies_texte
from app.module.konten.auszug.topfwahl import Bewegung, waehle_toepfe
from app.module.konten.auszug.vorlagen import topfname
from app.module.konten.db import (
    BANKKONTO,
    UMSATZ,
    Bankkonto,
    Kontotyp,
    Umbuchung,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import sperre_eigene_konten
from app.module.konten.konten import (
    OHNE_KONTOSTAND,
    OHNE_TOEPFE,
    Kontoangaben,
    eigenes_konto,
    geprueft_betrag,
    lege_bankkonto_an,
)
from app.module.konten.stand import Fixpunkt, Gruppe, gruppe_von, setze_fixpunkt, ziehe_anfang_nach
from app.module.konten.umsaetze import pruefe_offen
from app.module.konten.zeilen import Umzug, ziehe_um

NULL: Final = Decimal(0)


def _gruppe(session: Session, person: Person, konto_id: uuid.UUID) -> Gruppe:
    """Eigenes Konto mit seinen Töpfen zum Ändern; alle Konten der Person sind gesperrt."""
    sperre_eigene_konten(session, person)
    konto = eigenes_konto(session, person, konto_id)
    gruppe = gruppe_von(session, konto)
    pruefe_offen(gruppe.konto)
    return gruppe


# --- Verschieben --------------------------------------------------------------------------------


def verschiebe(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    umsatz_ids: Sequence[uuid.UUID],
    nach_id: uuid.UUID,
) -> dict[uuid.UUID, uuid.UUID]:
    """Gebuchte Umsätze in einen Topf legen oder herausnehmen, alle oder keinen (Nummer 10).
    Liefert je alter die neue ID; wer schon dort steht, fehlt darin.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person Konto oder Umsatz nicht ändern darf.
        NichtMoeglichError: wenn einer nicht gebucht ist, zu einem anderen Konto gehört oder dort
            die andere Seite seiner Umbuchung steht.
    """
    gruppe = _gruppe(session, person, nach_id)
    nach = session.get_one(Bankkonto, nach_id)
    pruefe_offen(nach)
    ids = list(dict.fromkeys(umsatz_ids))
    zeilen = {
        z.id: z
        for z in session.scalars(
            select(UmsatzZeile)
            .where(UmsatzZeile.id.in_(ids), UmsatzZeile.haushalt_id == person.haushalt_id)
            .execution_options(populate_existing=True)
        )
    }
    for umsatz_id in ids:
        if umsatz_id not in zeilen:
            raise UnbekanntError(str(umsatz_id))
        zeile = zeilen[umsatz_id]
        if zeile.bankkonto_id not in gruppe.ids:
            eigenes_konto(session, person, zeile.bankkonto_id)
            msg = "Verschieben lassen sich Umsätze nur zwischen einem Konto und seinen Töpfen."
            raise NichtMoeglichError(msg)
        if zeile.stand != Umsatzstand.GEBUCHT.value:
            msg = "Nicht jeder dieser Umsätze ist gebucht. Lade die Seite neu."
            raise NichtMoeglichError(msg)
    umzuege = [Umzug(zeilen[i], nach) for i in ids if zeilen[i].bankkonto_id != nach.id]
    _pruefe_gegenseiten(session, [u.zeile for u in umzuege], nach)
    neu = ziehe_um(session, bund, umzuege)
    if neu:
        ziehe_anfang_nach(session, gruppe.konto)
    return {alt: zeile.id for alt, zeile in neu.items()}


def _pruefe_gegenseiten(session: Session, zeilen: Sequence[UmsatzZeile], nach: Bankkonto) -> None:
    ids = [z.id for z in zeilen]
    ab, zu = aliased(UmsatzZeile), aliased(UmsatzZeile)
    paare = session.execute(
        select(ab.id, ab.bankkonto_id, zu.id, zu.bankkonto_id)
        .select_from(Umbuchung)
        .join(ab, ab.id == Umbuchung.abgang_id)
        .join(zu, zu.id == Umbuchung.zugang_id)
        .where(or_(ab.id.in_(ids), zu.id.in_(ids)))
    ).all()
    for abgang, von_konto, zugang, nach_konto in paare:
        danach = (
            nach.id if abgang in ids else von_konto,
            nach.id if zugang in ids else nach_konto,
        )
        if danach[0] == danach[1]:
            msg = (
                "Dort steht schon die andere Seite einer Umbuchung. Löse zuerst die Zuordnung"
                " dieser Umsätze."
            )
            raise NichtMoeglichError(msg)


# --- Verteilen ----------------------------------------------------------------------------------


def letzter_umsatztag(session: Session, gruppe: Gruppe) -> date | None:
    """Tag, für den ein Stand der Töpfe gemeint ist: der des letzten zählenden Umsatzes, sonst der
    des bekannten Stands (Nummer 9)."""
    return (
        session.scalar(
            select(UmsatzZeile.buchungstag)
            .where(
                UmsatzZeile.bankkonto_id.in_(gruppe.ids),
                UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            )
            .order_by(UmsatzZeile.buchungstag.desc())
            .limit(1)
        )
        or gruppe.konto.bekannt_am
    )


def verteile(
    session: Session,
    *,
    person: Person,
    konto_id: uuid.UUID,
    staende: Mapping[uuid.UUID, Decimal | None],
) -> None:
    """Bekannte Stände von Töpfen eintragen; ``None`` vergisst einen wieder. Der Rest bleibt „noch
    nicht zugeordnet“ (Nummer 9).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf oder ein Topf
            nicht dazugehört.
        NichtMoeglichError: wenn der Stand des Kontos nicht bekannt oder das Konto geschlossen ist.
        EingabeUngueltigError: wenn ein Betrag nicht zur Währung passt.
    """
    gruppe = _gruppe(session, person, konto_id)
    trage_staende_ein(session, gruppe, staende)
    ziehe_anfang_nach(session, gruppe.konto)


def trage_staende_ein(
    session: Session, gruppe: Gruppe, staende: Mapping[uuid.UUID, Decimal | None]
) -> None:
    """Wie ``verteile`` für ein schon geprüftes Konto; danach ist ``ziehe_anfang_nach`` nötig."""
    tag = letzter_umsatztag(session, gruppe)
    if gruppe.konto.bekannt_am is None or tag is None:
        raise NichtMoeglichError(OHNE_KONTOSTAND)
    toepfe = {t.id: t for t in gruppe.toepfe}
    am_tag: dict[uuid.UUID, Decimal] = defaultdict(lambda: NULL)
    for topf_id, betrag in session.execute(
        select(UmsatzZeile.bankkonto_id, UmsatzZeile.betrag).where(
            UmsatzZeile.bankkonto_id.in_(toepfe.keys()),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            UmsatzZeile.buchungstag >= tag,
        )
    ):
        am_tag[topf_id] += betrag
    for topf_id, stand in staende.items():
        if topf_id not in toepfe:
            raise UnbekanntError(str(topf_id))
        topf = toepfe[topf_id]
        pruefe_offen(topf)
        fixpunkt = None
        if stand is not None:
            geprueft_betrag(stand, topf.waehrung)
            fixpunkt = Fixpunkt(tag - timedelta(days=1), stand - am_tag[topf_id])
        setze_fixpunkt(session, topf, fixpunkt)


# --- Aufteilen ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Topfvorschlag:
    """Ein Topf, den die Umsätze eines Kontos nennen."""

    name: str = field(repr=False)
    topf_id: uuid.UUID | None
    """Ein offener Topf des Kontos mit diesem Namen."""
    umsaetze: int
    """So viele lassen sich ihm eindeutig zuordnen, Eingänge und Auszahlungen."""
    betrag: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class Aufteilung:
    toepfe: tuple[Topfvorschlag, ...]
    offen: int
    """Weitere Umsätze, die „noch nicht zugeordnet“ bleiben."""
    betrag_offen: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class _Zuordnung:
    zeilen: Sequence[UmsatzZeile]
    """Umsätze, die noch in keinem Topf stehen."""
    namen: Mapping[str, str]
    """Name eines Topfs nach seinem Schlüssel, in der Reihenfolge des Auftretens."""
    je_topf: Mapping[str, Sequence[UmsatzZeile]]
    vorhanden: Mapping[str, uuid.UUID]


def _schluessel(name: str) -> str:
    return " ".join(name.split()).casefold()


def _ordne_zu(
    session: Session, bund: Schluesselbund, gruppe: Gruppe, ohne: Sequence[str] = ()
) -> _Zuordnung:
    """Eingänge nach dem Namen in ihren Texten, danach Auszahlungen, soweit eindeutig (Nummern 12
    und 14)."""
    konto = gruppe.konto
    vorhanden = {
        _schluessel(name): t.id
        for t in gruppe.toepfe
        if t.geschlossen_am is None
        and isinstance(name := lies_texte(bund, BANKKONTO, t)["name"], str)
    }
    ausgelassen = {_schluessel(n) for n in ohne}
    zeilen = session.scalars(
        select(UmsatzZeile)
        .where(
            UmsatzZeile.bankkonto_id.in_(gruppe.ids),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        )
        # Vorlagen zählen am selben Tag vom jüngsten zum ältesten.
        .order_by(UmsatzZeile.buchungstag, UmsatzZeile.position.desc(), UmsatzZeile.id)
    ).all()
    namen: dict[str, str] = {}
    genannt: dict[uuid.UUID, str] = {}
    for z in zeilen:
        if z.bankkonto_id != konto.id or z.betrag < 0:
            continue
        texte = lies_texte(bund, UMSATZ, z)
        name = topfname(
            tuple(
                t if isinstance(t, str) else None
                for t in (texte["gegenueber"], texte["verwendungszweck"])
            )
        )
        if name is None or _schluessel(name) in ausgelassen:
            continue
        genannt[z.id] = _schluessel(name)
        namen.setdefault(_schluessel(name), name)
    schluessel = {topf_id: s for s, topf_id in vorhanden.items()}
    anfaenge = {t.id: t.anfangsbestand for t in gruppe.toepfe}
    alle: dict[str | uuid.UUID, Decimal] = {
        **{schluessel.get(i, i): betrag for i, betrag in anfaenge.items()},
        **{s: NULL for s in namen if s not in vorhanden},
    }
    fester_tag = max((t.bekannt_am for t in gruppe.toepfe if t.bekannt_am), default=date.min)
    wahl = waehle_toepfe(
        (
            Bewegung[str | uuid.UUID](
                z.betrag,
                genannt.get(z.id)
                if z.bankkonto_id == konto.id
                else schluessel.get(z.bankkonto_id, z.bankkonto_id),
                offen=z.id if z.bankkonto_id == konto.id and z.betrag < 0 else None,
                nur_vorschlag=z.buchungstag <= fester_tag,
            )
            for z in zeilen
        ),
        anfaenge=alle,
        ohne_topf=None if konto.bekannt_am is None else konto.anfangsbestand,
    )
    je_topf: dict[str, list[UmsatzZeile]] = defaultdict(list)
    for z in zeilen:
        ziel = genannt.get(z.id) or (wahl[z.id].topf if z.id in wahl else None)
        if isinstance(ziel, str):
            je_topf[ziel].append(z)
            if ziel not in namen:
                namen[ziel] = ziel
    return _Zuordnung([z for z in zeilen if z.bankkonto_id == konto.id], namen, je_topf, vorhanden)


def schlage_aufteilung_vor(
    session: Session, *, person: Person, bund: Schluesselbund, konto_id: uuid.UUID
) -> Aufteilung:
    """Welche Töpfe die Umsätze eines Kontos nennen; gespeichert wird nichts.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn das Konto geschlossen ist oder keine Töpfe haben kann.
    """
    konto = eigenes_konto(session, person, konto_id)
    _pruefe_aufteilbar(konto)
    gruppe = gruppe_von(session, konto)
    zuordnung = _ordne_zu(session, bund, gruppe)
    namen = {
        t.id: name
        for t in gruppe.toepfe
        if isinstance(name := lies_texte(bund, BANKKONTO, t)["name"], str)
    }
    toepfe = tuple(
        Topfvorschlag(
            name=namen.get(zuordnung.vorhanden.get(s, konto.id), name),
            topf_id=zuordnung.vorhanden.get(s),
            umsaetze=len(zuordnung.je_topf[s]),
            betrag=sum((z.betrag for z in zuordnung.je_topf[s]), NULL),
        )
        for s, name in zuordnung.namen.items()
    )
    summe = sum((z.betrag for z in zuordnung.zeilen), NULL)
    return Aufteilung(
        toepfe=toepfe,
        offen=len(zuordnung.zeilen) - sum(t.umsaetze for t in toepfe),
        betrag_offen=summe - sum((t.betrag for t in toepfe), NULL),
    )


def _pruefe_aufteilbar(konto: Bankkonto) -> None:
    pruefe_offen(konto)
    if konto.topf or konto.art in OHNE_TOEPFE:
        msg = (
            "Töpfe gibt es nur unter einem Konto, nicht unter einem Topf, einer Kreditkarte oder"
            " einem Geldmarktfonds."
        )
        raise NichtMoeglichError(msg)


def teile_auf(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    konto_id: uuid.UUID,
    namen: Mapping[str, str],
    ohne: Sequence[str] = (),
) -> int:
    """Töpfe aus den Umsätzen eines Kontos anlegen und die Umsätze hineinlegen (Nummer 14).
    Liefert die Zahl der verschobenen.

    ``namen`` nennt je vorgeschlagenem Namen den, den die Person will; zwei gleiche legen zwei
    Vorschläge zusammen. ``ohne`` lässt Vorschläge aus.

    Raises:
        UnbekanntError, KeinRechtError, NichtMoeglichError: siehe ``schlage_aufteilung_vor``.
        NichtMoeglichError: auch, wenn es nichts aufzuteilen gibt.
        EingabeUngueltigError: bei einem leeren oder zu langen Namen.
    """
    gruppe = _gruppe(session, person, konto_id)
    if gruppe.konto.id != konto_id:
        _pruefe_aufteilbar(session.get_one(Bankkonto, konto_id))
    _pruefe_aufteilbar(gruppe.konto)
    zuordnung = _ordne_zu(session, bund, gruppe, ohne)
    gewuenscht = {_schluessel(alt): " ".join(neu.split()) for alt, neu in namen.items()}
    if any(not name for name in gewuenscht.values()):
        msg = "Ein Topf hat keinen Namen. Gib ihm einen oder lass ihn aus."
        raise EingabeUngueltigError(msg)
    ziele = dict(zuordnung.vorhanden)
    umzuege: list[Umzug] = []
    for schluessel, vorschlag in zuordnung.namen.items():
        name = gewuenscht.get(schluessel, vorschlag)
        topf_id = zuordnung.vorhanden.get(schluessel) or ziele.get(_schluessel(name))
        if topf_id is None:
            topf_id = lege_bankkonto_an(
                session,
                person=person,
                bund=bund,
                angaben=Kontoangaben(
                    art=Kontotyp(gruppe.konto.art), name=name, hauptkonto_id=konto_id, topf=True
                ),
            )
            ziele[_schluessel(name)] = topf_id
        topf = session.get_one(Bankkonto, topf_id)
        umzuege += [Umzug(z, topf) for z in zuordnung.je_topf[schluessel]]
    if not umzuege:
        msg = "Es gibt nichts aufzuteilen: Kein Umsatz nennt einen Topf."
        raise NichtMoeglichError(msg)
    umzuege = _ohne_gegenseiten(session, umzuege)
    ziehe_um(session, bund, umzuege)
    ziehe_anfang_nach(session, gruppe.konto)
    return len(umzuege)


def _ohne_gegenseiten(session: Session, umzuege: Sequence[Umzug]) -> list[Umzug]:
    """Beide Seiten einer Umbuchung dürfen nicht im selben Topf landen; dann bleiben sie, wo sie
    sind."""
    ziel = {u.zeile.id: u.nach.id for u in umzuege}
    ab, zu = aliased(UmsatzZeile), aliased(UmsatzZeile)
    gesperrt: set[uuid.UUID] = set()
    for abgang, von, zugang, nach in session.execute(
        select(ab.id, ab.bankkonto_id, zu.id, zu.bankkonto_id)
        .select_from(Umbuchung)
        .join(ab, ab.id == Umbuchung.abgang_id)
        .join(zu, zu.id == Umbuchung.zugang_id)
        .where(or_(ab.id.in_(ziel.keys()), zu.id.in_(ziel.keys())))
    ):
        if ziel.get(abgang, von) == ziel.get(zugang, nach):
            gesperrt |= {abgang, zugang}
    return [u for u in umzuege if u.zeile.id not in gesperrt]
