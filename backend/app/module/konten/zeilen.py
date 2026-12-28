# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze buchen, lösen, stornieren und umziehen, einen wie viele tausend (Fachkonzept Kap. 4.3,
5.10; E-68, E-78).

Jede Funktion braucht wenige Anweisungen, gleich wie viele Umsätze sie bekommt. Buchungen werden nie
geändert: Was sich ändert, wird storniert und neu gebucht (CLAUDE.md, Buchungen). Der
Anfangsbestand folgt erst mit ``stand.ziehe_anfang_nach``. Alle Funktionen schreiben ohne Commit;
die betroffenen Konten sind gesperrt.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.kern.ledger import buche_alle, storniere_alle
from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.module.konten.buchung import Entwerfer, Weise
from app.module.konten.db import (
    UMSATZ,
    Bankkonto,
    Gegenseite,
    GegenseiteVorher,
    Umbuchung,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import NichtMoeglichError


@dataclass(frozen=True, slots=True)
class Buchungsauftrag:
    """``gebuehr`` ist nur beim Abgang eines Umtauschs da und in seinem Betrag enthalten."""

    konto: Bankkonto
    zeile: UmsatzZeile
    weise: Weise = Weise.HAUSHALT
    gebuehr: Decimal | None = None
    gegenseite_id: uuid.UUID | None = None
    """Antwort, nach der er eingeordnet ist (Kap. 5.10, E-80); nur bei einer Umschichtung oder
    einer Umbuchung daraus."""


def buche_zeilen(session: Session, auftraege: Sequence[Buchungsauftrag]) -> None:
    """Umsätze buchen; hat einer schon eine Buchung, wird sie storniert (Kap. 4.3). Was keine
    Einnahme oder Ausgabe ist, verliert seine Kategorien."""
    if not auftraege:
        return
    bisher = [a.zeile.buchung_id for a in auftraege if a.zeile.buchung_id is not None]
    storniere_alle(session, buchung_ids=bisher)
    entwerfer = Entwerfer(session)
    buchungen = buche_alle(
        session,
        haushalt_id=auftraege[0].konto.haushalt_id,
        entwuerfe=[
            entwerfer.entwirf(a.konto, a.weise, a.zeile.buchungstag, a.zeile.betrag, a.gebuehr)
            for a in auftraege
        ],
    )
    for auftrag, buchung in zip(auftraege, buchungen, strict=True):
        auftrag.zeile.buchung_id = buchung.id
        auftrag.zeile.stand = Umsatzstand.GEBUCHT.value
        auftrag.zeile.gleicht_id = None
        auftrag.zeile.umgeschichtet = auftrag.weise is Weise.UMSCHICHTUNG
    _setze_gegenseiten(session, auftraege)
    ohne = [a.zeile.id for a in auftraege if a.weise is not Weise.HAUSHALT]
    if bisher and ohne:
        session.execute(delete(UmsatzKategorie).where(UmsatzKategorie.umsatz_id.in_(ohne)))
    session.flush()


def _setze_gegenseiten(session: Session, auftraege: Sequence[Buchungsauftrag]) -> None:
    """Woher die Umsätze kommen oder wohin sie gehen (Kap. 5.10, Nummern 20 und 25). Eine
    Umbuchung behält es, als Einnahme, Ausgabe oder Zahlung verliert ein Umsatz es."""
    verloren: list[uuid.UUID] = []
    for auftrag in auftraege:
        zeile = auftrag.zeile
        umgebucht = auftrag.weise in (Weise.UMBUCHUNG, Weise.UMTAUSCH)
        neu = auftrag.gegenseite_id or (zeile.gegenseite_id if umgebucht else None)
        if neu is None and zeile.gegenseite_id is not None:
            verloren.append(zeile.id)
            zeile.war_umgeschichtet = False
        zeile.gegenseite_id = neu
    vergiss_vorher(session, verloren)


def vergiss_vorher(session: Session, umsatz_ids: Collection[uuid.UUID]) -> None:
    if umsatz_ids:
        session.execute(delete(GegenseiteVorher).where(GegenseiteVorher.umsatz_id.in_(umsatz_ids)))


def _umbuchungen_mit(session: Session, ids: Collection[uuid.UUID]) -> Sequence[Umbuchung]:
    return session.scalars(
        select(Umbuchung).where(or_(Umbuchung.abgang_id.in_(ids), Umbuchung.zugang_id.in_(ids)))
    ).all()


def loese_zeilen(
    session: Session, zeilen: Sequence[UmsatzZeile], *, neu_buchen: bool
) -> set[uuid.UUID]:
    """Verknüpfung, Umbuchung oder Umschichtung entfernen. Liefert die Umsätze, die eine hatten.

    Danach sind sie wieder Einnahme oder Ausgabe, eine Umbuchung mit bekannter Gegenseite wieder
    Umschichtung (Kap. 5.10, Nummer 25). Ohne ``neu_buchen`` bleiben ihre Buchungen, weil der
    Aufrufer sie storniert. Die andere Seite einer Umbuchung wird immer neu gebucht. Eine Zahlung
    im anderen Modul bleibt, wie sie ist.
    """
    ids = {z.id for z in zeilen}
    geloest = {z.id for z in zeilen if z.umgeschichtet}
    umgebucht: set[uuid.UUID] = set()
    andere: set[uuid.UUID] = set()
    for umbuchung in _umbuchungen_mit(session, ids):
        beide = {umbuchung.abgang_id, umbuchung.zugang_id}
        umgebucht |= beide & ids
        andere |= beide - ids
        session.delete(umbuchung)
    for eintrag in session.scalars(
        select(UmsatzVerknuepfung).where(UmsatzVerknuepfung.umsatz_id.in_(ids))
    ):
        geloest.add(eintrag.umsatz_id)
        session.delete(eintrag)
    geloest |= umgebucht
    for zeile in zeilen:
        zeile.umgeschichtet = zeile.id in umgebucht and zeile.gegenseite_id is not None
    session.flush()
    gegenseiten = session.scalars(select(UmsatzZeile).where(UmsatzZeile.id.in_(andere))).all()
    eigene = [z for z in zeilen if z.id in geloest] if neu_buchen else []
    konten = konten_von(session, [*eigene, *gegenseiten])
    buche_zeilen(
        session,
        [
            Buchungsauftrag(konten[z.bankkonto_id], z)
            if z.gegenseite_id is None or z.id not in umgebucht | andere
            else Buchungsauftrag(
                konten[z.bankkonto_id], z, Weise.UMSCHICHTUNG, gegenseite_id=z.gegenseite_id
            )
            for z in (*eigene, *gegenseiten)
        ],
    )
    return geloest


def konten_von(session: Session, zeilen: Collection[UmsatzZeile]) -> dict[uuid.UUID, Bankkonto]:
    """Konten der Umsätze nach ihrer ID."""
    ids = {z.bankkonto_id for z in zeilen}
    return {k.id: k for k in session.scalars(select(Bankkonto).where(Bankkonto.id.in_(ids)))}


def storniere_zeilen(session: Session, zeilen: Sequence[UmsatzZeile]) -> None:
    """Umsätze mit ihren Buchungen stornieren; sie bleiben gespeichert.

    Eine Verknüpfung oder Umbuchung entfällt; die Zahlung im anderen Modul bleibt, und die andere
    Seite der Umbuchung ist wieder Einnahme oder Ausgabe. Eine bestätigte Dublette ist wieder
    offen: Sonst zählte keiner von beiden, und niemand sähe es.

    Raises:
        NichtMoeglichError: wenn einer schon storniert ist.
    """
    if any(z.stand == Umsatzstand.STORNIERT.value for z in zeilen):
        msg = "Der Umsatz ist schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    loese_zeilen(session, zeilen, neu_buchen=False)
    vergiss_vorher(session, [z.id for z in zeilen if z.gegenseite_id is not None])
    _storniere(session, zeilen)
    for dublette in session.scalars(
        select(UmsatzZeile).where(
            UmsatzZeile.gleicht_id.in_([z.id for z in zeilen]),
            UmsatzZeile.stand == Umsatzstand.DUBLETTE.value,
        )
    ):
        dublette.stand = Umsatzstand.MOEGLICHE_DUBLETTE.value
    session.flush()


def _storniere(session: Session, zeilen: Sequence[UmsatzZeile]) -> None:
    storniere_alle(session, buchung_ids=[z.buchung_id for z in zeilen if z.buchung_id is not None])
    for zeile in zeilen:
        zeile.buchung_id = None
        zeile.umgeschichtet = zeile.war_umgeschichtet = False
        zeile.gegenseite_id = None
        zeile.stand = Umsatzstand.STORNIERT.value
    session.flush()


def weisen_von(
    session: Session, zeilen: Sequence[UmsatzZeile]
) -> dict[uuid.UUID, tuple[Weise, Decimal | None]]:
    """Wogegen die Umsätze jetzt gebucht sind, je mit der Gebühr eines Umtauschs."""
    ids = [z.id for z in zeilen]
    ergebnis: dict[uuid.UUID, tuple[Weise, Decimal | None]] = {
        z.id: (Weise.UMSCHICHTUNG if z.umgeschichtet else Weise.HAUSHALT, None) for z in zeilen
    }
    for umsatz_id in session.scalars(
        select(UmsatzVerknuepfung.umsatz_id).where(UmsatzVerknuepfung.umsatz_id.in_(ids))
    ):
        ergebnis[umsatz_id] = (Weise.VERKNUEPFT, None)
    ab, zu = aliased(UmsatzZeile), aliased(UmsatzZeile)
    von, nach = aliased(Bankkonto), aliased(Bankkonto)
    for abgang, zugang, gebuehr, w_von, w_nach in session.execute(
        select(
            Umbuchung.abgang_id, Umbuchung.zugang_id, Umbuchung.gebuehr, von.waehrung, nach.waehrung
        )
        .join(ab, ab.id == Umbuchung.abgang_id)
        .join(von, von.id == ab.bankkonto_id)
        .join(zu, zu.id == Umbuchung.zugang_id)
        .join(nach, nach.id == zu.bankkonto_id)
        .where(or_(Umbuchung.abgang_id.in_(ids), Umbuchung.zugang_id.in_(ids)))
    ):
        weise = Weise.UMBUCHUNG if w_von == w_nach else Weise.UMTAUSCH
        for umsatz_id, enthalten in ((abgang, gebuehr), (zugang, None)):
            if umsatz_id in ergebnis:
                ergebnis[umsatz_id] = (weise, enthalten)
    return ergebnis


# --- Umziehen -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Auszugsangaben:
    """Was eine Vorlage zu einem Umsatz nennt und ein freier Import nicht wusste."""

    buchungstag: date
    betrag: Decimal = field(repr=False)
    merkmal: str = field(repr=False)
    begonnen_am: date | None = None
    gebuehr: Decimal | None = field(default=None, repr=False)

    def trage_ein(self, bund: Schluesselbund, zeile: UmsatzZeile) -> None:
        zeile.begonnen_am, zeile.gebuehr = self.begonnen_am, self.gebuehr
        setze_texte(bund, UMSATZ, zeile, {"merkmal": self.merkmal})


@dataclass(frozen=True, slots=True)
class Umzug:
    zeile: UmsatzZeile
    nach: Bankkonto
    angaben: Auszugsangaben | None = None
    """Fehlt, wenn sich nur das Konto ändert."""


def ziehe_um(
    session: Session, bund: Schluesselbund, umzuege: Sequence[Umzug]
) -> dict[uuid.UUID, UmsatzZeile]:
    """Gebuchte Umsätze stornieren und im Ziel neu buchen (Kap. 5.10, Nummer 10). Liefert je alter
    ID den neuen Umsatz.

    Texte, Kategorien, Notiz, Zuordnung, Import und Merkmal gehen mit. Ändert sich der Betrag oder
    stünde eine Umbuchung danach auf einem einzigen Konto, entfällt die Zuordnung; Kategorien
    bleiben dann, wenn es nur eine ist. Eine Gegenseite (E-80) hängt nicht am Betrag; sie entfällt
    nur, wenn der Umsatz jetzt auf ihrem Konto steht.
    """
    if not umzuege:
        return {}
    alle = [u.zeile for u in umzuege]
    ziel = {u.zeile.id: u.nach.id for u in umzuege}
    unhaltbar = {
        u.zeile.id
        for u in umzuege
        if u.angaben is not None
        and u.angaben.betrag != u.zeile.betrag
        and not (u.zeile.umgeschichtet and u.zeile.gegenseite_id is not None)
    } | _auf_einem_konto(session, ziel)
    loese_zeilen(session, [z for z in alle if z.id in unhaltbar], neu_buchen=False)
    weisen = weisen_von(session, alle)
    gegenseiten = _bleibende_gegenseiten(session, umzuege, weisen)
    _storniere(session, alle)
    neu: dict[uuid.UUID, UmsatzZeile] = {}
    for umzug in umzuege:
        neu[umzug.zeile.id] = _abschrift(bund, umzug)
    session.add_all(neu.values())
    session.flush()
    _haenge_um(session, neu)
    buche_zeilen(
        session,
        [
            Buchungsauftrag(
                u.nach,
                neu[u.zeile.id],
                *weisen[u.zeile.id],
                gegenseite_id=gegenseiten[u.zeile.id][0] if u.zeile.id in gegenseiten else None,
            )
            for u in umzuege
        ],
    )
    for alt, (_, war_umgeschichtet) in gegenseiten.items():
        neu[alt].war_umgeschichtet = war_umgeschichtet
        session.execute(
            update(GegenseiteVorher)
            .where(GegenseiteVorher.umsatz_id == alt)
            .values(umsatz_id=neu[alt].id)
        )
    session.flush()
    return neu


def _bleibende_gegenseiten(
    session: Session,
    umzuege: Sequence[Umzug],
    weisen: dict[uuid.UUID, tuple[Weise, Decimal | None]],
) -> dict[uuid.UUID, tuple[uuid.UUID, bool]]:
    """Gegenseite je Umsatz und ob er vorher schon Umschichtung war. Wer auf ihr Konto zieht,
    verliert sie; ``weisen`` folgt dem."""
    mit = [u for u in umzuege if u.zeile.gegenseite_id is not None]
    konten = dict(
        session.execute(
            select(Gegenseite.id, Gegenseite.bankkonto_id).where(
                Gegenseite.id.in_({u.zeile.gegenseite_id for u in mit})
            )
        ).all()
    )
    ergebnis: dict[uuid.UUID, tuple[uuid.UUID, bool]] = {}
    verloren: list[uuid.UUID] = []
    for umzug in mit:
        zeile, nach = umzug.zeile, umzug.nach
        if zeile.gegenseite_id is None:
            continue
        konto_id = konten[zeile.gegenseite_id]
        if konto_id is not None and konto_id == (nach.hauptkonto_id if nach.topf else nach.id):
            verloren.append(zeile.id)
            if weisen[zeile.id][0] is Weise.UMSCHICHTUNG and not zeile.war_umgeschichtet:
                weisen[zeile.id] = (Weise.HAUSHALT, None)
        else:
            ergebnis[zeile.id] = (zeile.gegenseite_id, zeile.war_umgeschichtet)
    vergiss_vorher(session, verloren)
    return ergebnis


def _auf_einem_konto(session: Session, ziel: Mapping[uuid.UUID, uuid.UUID]) -> set[uuid.UUID]:
    """Umsätze, deren Umbuchung nach dem Umzug beide Seiten auf demselben Konto hätte."""
    ergebnis: set[uuid.UUID] = set()
    ab, zu = aliased(UmsatzZeile), aliased(UmsatzZeile)
    for abgang, von, zugang, nach in session.execute(
        select(ab.id, ab.bankkonto_id, zu.id, zu.bankkonto_id)
        .select_from(Umbuchung)
        .join(ab, ab.id == Umbuchung.abgang_id)
        .join(zu, zu.id == Umbuchung.zugang_id)
        .where(or_(ab.id.in_(ziel.keys()), zu.id.in_(ziel.keys())))
    ):
        if ziel.get(abgang, von) == ziel.get(zugang, nach):
            ergebnis |= {abgang, zugang} & ziel.keys()
    return ergebnis


def _abschrift(bund: Schluesselbund, umzug: Umzug) -> UmsatzZeile:
    alt, angaben = umzug.zeile, umzug.angaben
    neu = UmsatzZeile(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte
        haushalt_id=alt.haushalt_id,
        bankkonto_id=umzug.nach.id,
        import_id=alt.import_id,
        position=alt.position,
        buchungstag=alt.buchungstag if angaben is None else angaben.buchungstag,
        valuta=alt.valuta,
        betrag=alt.betrag if angaben is None else angaben.betrag,
        herkunft=alt.herkunft,
        # Bis zur Buchung gleich danach; einen Umsatz ohne Buchung gibt es nur so.
        stand=Umsatzstand.MOEGLICHE_DUBLETTE.value,
        begonnen_am=alt.begonnen_am,
        gebuehr=alt.gebuehr,
        nach_stand=alt.nach_stand and angaben is None,
    )
    texte = lies_texte(bund, UMSATZ, alt)
    if NICHT_LESBAR in texte.values():
        msg = "Ein Text eines Umsatzes lässt sich nicht öffnen. Er bleibt, wo er ist."
        raise NichtMoeglichError(msg)
    setze_texte(bund, UMSATZ, neu, {s: t if isinstance(t, str) else None for s, t in texte.items()})
    if angaben is not None:
        angaben.trage_ein(bund, neu)
    return neu


def _haenge_um(session: Session, neu: Mapping[uuid.UUID, UmsatzZeile]) -> None:
    """Kategorien abschreiben; Verknüpfung, Umbuchung und Dubletten auf den neuen Umsatz zeigen
    lassen."""
    teile: dict[uuid.UUID, list[UmsatzKategorie]] = {}
    for teil in session.scalars(
        select(UmsatzKategorie).where(UmsatzKategorie.umsatz_id.in_(neu.keys()))
    ):
        teile.setdefault(teil.umsatz_id, []).append(teil)
    alte_betraege = dict(
        session.execute(
            select(UmsatzZeile.id, UmsatzZeile.betrag).where(UmsatzZeile.id.in_(teile.keys()))
        ).all()
    )
    for alt, liste in teile.items():
        betrag = neu[alt].betrag
        gleich = betrag == alte_betraege[alt]
        if not gleich and len(liste) != 1:
            continue
        session.add_all(
            UmsatzKategorie(
                umsatz_id=neu[alt].id,
                kategorie_id=t.kategorie_id,
                betrag=t.betrag if gleich else betrag,
            )
            for t in liste
        )
    eintraege: list[Umbuchung | UmsatzVerknuepfung] = []
    for u in _umbuchungen_mit(session, neu.keys()):
        eintraege.append(
            Umbuchung(
                abgang_id=neu[u.abgang_id].id if u.abgang_id in neu else u.abgang_id,
                zugang_id=neu[u.zugang_id].id if u.zugang_id in neu else u.zugang_id,
                gebuehr=u.gebuehr,
                gebuehr_kategorie_id=u.gebuehr_kategorie_id,
            )
        )
        session.delete(u)
    for v in session.scalars(
        select(UmsatzVerknuepfung).where(UmsatzVerknuepfung.umsatz_id.in_(neu.keys()))
    ):
        eintraege.append(
            UmsatzVerknuepfung(
                umsatz_id=neu[v.umsatz_id].id,
                buchung_id=v.buchung_id,
                quelle=v.quelle,
                ziel=v.ziel,
                euro_betrag=v.euro_betrag,
            )
        )
        session.delete(v)
    session.flush()  # Eine Buchung hängt nie an zwei Umsätzen zugleich.
    session.add_all(eintraege)
    for dublette in session.scalars(
        select(UmsatzZeile).where(
            and_(UmsatzZeile.gleicht_id.in_(neu.keys()), UmsatzZeile.id.not_in(neu.keys()))
        )
    ):
        if dublette.gleicht_id is not None:
            dublette.gleicht_id = neu[dublette.gleicht_id].id
    session.flush()
