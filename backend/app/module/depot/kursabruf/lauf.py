# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse abrufen und prüfen (Fachkonzept Kap. 5.7, 11.1; E-73).

Ein Abruf fragt nacheinander je Wertpapier, was fehlt. Vor jeder Abfrage prüft er, dass Sitzung
und Einrichtung noch gelten; nach jeder speichert er, was gekommen ist. Während die Quelle
antwortet, hält er keine Datenbankverbindung. Wiederholt wird nichts.

Das Protokoll nennt nur die Art der Quelle, Dauer und Ergebnis.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.geld import runde_stueck
from app.kern.sicherheit import (
    Person,
    Schluesselbund,
    dek_der_sitzung,
    jetzt,
    person,
    pruefe_sitzung,
    schluesselbund_des_benutzers,
)
from app.kern.sprachmodell import Ausgang, Grenzen, Leitung
from app.kern.zeit import heute
from app.module.depot.bestand import NULL, Wertpapierart
from app.module.depot.db import Kursherkunft, KursquelleZeile, KursZeile
from app.module.depot.depots import eigenes_wertpapier, speichere_abgerufene
from app.module.depot.fehler import NichtMoeglichError, UnbekanntError
from app.module.depot.inhalt import Depot, Wertpapier, lade
from app.module.depot.kursabruf import QUELLEN
from app.module.depot.kursabruf.einrichtung import kennungen, zugang_der_person
from app.module.depot.kursabruf.fehler import ANHALTEN, Abrufart, KursabrufError
from app.module.depot.kursabruf.quelle import (
    EURO,
    Papier,
    Quellenzugang,
    Tageskurs,
    Treffer,
)

_logger = logging.getLogger(__name__)

# Produkteinstellungen (Fachkonzept 11.1). Kürzer als die Wartezeit von nginx (120 s).
GRENZEN: Final = Grenzen(ohne_daten=20, gesamt=90, bytes_hoechstens=4 * 1024 * 1024)
ERSTE_TAGE: Final = timedelta(days=14)
KURSGRENZE: Final = Decimal(10) ** 11
"""Kurse ab hier passen nicht in ``NUMERIC(19,8)``."""

GEAENDERT: Final = "Der Kursabruf wurde inzwischen geändert oder entfernt. Er hat angehalten."
LAEUFT_NOCH: Final = "Es läuft schon ein Abruf. Warte, bis er fertig ist."


class Anlass(StrEnum):
    """Warum abgerufen wird (Kap. 5.7)."""

    OEFFNEN = "oeffnen"
    KNOPF = "knopf"
    NACHLADEN = "nachladen"


class Abrufstand(StrEnum):
    """Was der Abruf für ein Wertpapier ergab."""

    NEU = "neu"
    AKTUELL = "aktuell"
    KEIN_KURS = "kein_kurs"
    OHNE_KENNUNG = "ohne_kennung"
    ANLEIHE = "anleihe"
    FEHLER = "fehler"
    OFFEN = "offen"


@dataclass(frozen=True, slots=True)
class Papierergebnis:
    wertpapier_id: uuid.UUID
    name: str = field(repr=False)
    stand: Abrufstand
    meldung: str | None = None


@dataclass(frozen=True, slots=True)
class Abruf:
    """Ergebnis eines Abrufs. ``meldung`` steht da, wenn er angehalten hat."""

    papiere: tuple[Papierergebnis, ...] = ()
    neue_kurse: int = 0
    verworfen: int = 0
    unlesbar: int = 0
    meldung: str | None = None


@dataclass(frozen=True, slots=True)
class Kontext:
    """Womit ein Abruf arbeitet: Sitzung und Einrichtung der Person."""

    fabrik: sessionmaker[Session]
    benutzer_id: uuid.UUID
    token: str = field(repr=False)
    zugang: Quellenzugang

    def oeffne(self, session: Session) -> tuple[Person, Schluesselbund]:
        """Sitzung und Einrichtung prüfen; hält das Entfernen der Person bis zum Ende der
        Transaktion auf (E-52).

        Raises:
            NichtMoeglichError: wenn eines davon nicht mehr gilt.
        """
        sitzung = pruefe_sitzung(session, token=self.token, zeitpunkt=jetzt())
        if sitzung is None or sitzung.benutzer_id != self.benutzer_id:
            session.commit()  # eine veraltete Sitzung bleibt gelöscht
            raise NichtMoeglichError(GEAENDERT)
        handle_als(session, self.benutzer_id)
        bund = schluesselbund_des_benutzers(
            session, self.benutzer_id, dek_der_sitzung(sitzung, self.token)
        )
        if zugang_der_person(session, self.benutzer_id, bund) != self.zugang:
            raise NichtMoeglichError(GEAENDERT)
        return person(session, self.benutzer_id), bund

    async def tue[T](self, arbeit: Callable[[Session, Person, Schluesselbund], T]) -> T:
        """``arbeit`` in einem Thread und einer eigenen Transaktion."""

        def lauf() -> T:
            with self.fabrik() as session:
                wer, bund = self.oeffne(session)
                ergebnis = arbeit(session, wer, bund)
                session.commit()
                return ergebnis

        return await asyncio.to_thread(lauf)


# --- Planen -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Auftrag:
    wertpapier_id: uuid.UUID
    name: str = field(repr=False)
    papier: Papier
    von: date
    bis: date
    zuletzt: date | None
    """Der jüngste Tag, für den die Quelle schon einen Kurs genannt hat."""


def letzter_werktag(tag: date) -> date:
    """``tag`` selbst oder der letzte Tag davor von Montag bis Freitag."""
    return tag - timedelta(days=max(0, tag.weekday() - 4))


def mit_bestand(depots: Iterable[Depot]) -> list[Wertpapier]:
    """Wertpapiere, von denen Stücke in einem Depot liegen, nach Namen."""
    papiere = {p.wertpapier.id: p.wertpapier for d in depots for p in d.bestaende}
    return sorted(papiere.values(), key=lambda w: (w.anzeige.casefold(), w.isin))


@dataclass(frozen=True, slots=True)
class _Vorhanden:
    """Tage, für die die Quelle schon einen Kurs genannt hat."""

    aeltester: date
    juengster: date
    vorlaeufig_ab: date | None
    """Der älteste vorläufige Kurs, dessen Tag noch einmal abgefragt wird."""


def _tage_der_quelle(
    session: Session, wertpapier_ids: list[uuid.UUID], tag: date
) -> dict[uuid.UUID, _Vorhanden]:
    vorlaeufig = and_(KursZeile.vorlaeufig, KursZeile.tag >= tag - ERSTE_TAGE)
    return {
        papier: _Vorhanden(*tage)
        for papier, *tage in session.execute(
            select(
                KursZeile.wertpapier_id,
                func.min(KursZeile.tag),
                func.max(KursZeile.tag),
                func.min(KursZeile.tag).filter(vorlaeufig),
            )
            .where(
                KursZeile.wertpapier_id.in_(wertpapier_ids),
                or_(
                    KursZeile.herkunft == Kursherkunft.QUELLE.value,
                    KursZeile.abgerufen.is_not(None),
                ),
            )
            .group_by(KursZeile.wertpapier_id)
        )
    }


def _zeitraum(
    anlass: Anlass, tag: date, vorhanden: _Vorhanden | None, erster_vorgang: date
) -> tuple[date, date] | None:
    """Welche Tage fehlen (Kap. 5.7); ``None``, wenn eine Abfrage nichts Neues brächte."""
    if anlass is Anlass.NACHLADEN:
        bis = tag if vorhanden is None else vorhanden.aeltester - timedelta(days=1)
        return (erster_vorgang, bis) if erster_vorgang <= bis else None
    if vorhanden is None:
        return tag - ERSTE_TAGE, tag
    if vorhanden.vorlaeufig_ab is not None:
        return vorhanden.vorlaeufig_ab, tag
    stand = tag if anlass is Anlass.KNOPF else tag - timedelta(days=1)
    if vorhanden.juengster >= letzter_werktag(stand):
        return None
    return vorhanden.juengster + timedelta(days=1), tag


def plane(
    session: Session,
    wer: Person,
    bund: Schluesselbund,
    *,
    zugang: Quellenzugang,
    anlass: Anlass,
    tag: date,
) -> list[Auftrag | Papierergebnis]:
    """Was abzufragen ist, und was ohne Abfrage feststeht; nach Namen."""
    depots = lade(session, person=wer, bund=bund, stichtag=tag)
    papiere = mit_bestand(depots)
    ids = [p.id for p in papiere]
    zugeordnet = kennungen(session, bund=bund, quelle=zugang.quelle, wertpapier_ids=ids)
    vorhanden = _tage_der_quelle(session, ids, tag)
    beginn: dict[uuid.UUID, date] = {}
    for depot in depots:
        for v in depot.vorgaenge:
            if v.wertpapier_id is not None and not v.storniert:
                beginn[v.wertpapier_id] = min(v.tag, beginn.get(v.wertpapier_id, v.tag))
    plan: list[Auftrag | Papierergebnis] = []
    for papier in papiere:
        if papier.art is Wertpapierart.ANLEIHE:
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.ANLEIHE))
            continue
        eintrag = zugeordnet.get(papier.id)
        kennung = None if eintrag is None else eintrag.kennung
        if kennung is None and QUELLEN[zugang.quelle].braucht_kennung(zugang):
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.OHNE_KENNUNG))
            continue
        bekannt = vorhanden.get(papier.id)
        zeitraum = _zeitraum(anlass, tag, bekannt, beginn[papier.id])
        if zeitraum is None:
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.AKTUELL))
            continue
        plan.append(
            Auftrag(
                papier.id,
                papier.anzeige,
                Papier(papier.isin, kennung),
                *zeitraum,
                zuletzt=None if bekannt is None else bekannt.juengster,
            )
        )
    return plan


def _belege_tag(session: Session, benutzer_id: uuid.UUID, tag: date, anlass: Anlass) -> bool:
    """Den Tag als erledigt vermerken, bevor etwas hinausgeht; ``False``, wenn er es beim Öffnen
    schon ist. So gibt es je Tag höchstens einen Versuch von selbst, auch in zwei Fenstern."""
    bedingung = [KursquelleZeile.benutzer_id == benutzer_id]
    if anlass is Anlass.OEFFNEN:
        bedingung.append(KursquelleZeile.abruf_tag.is_distinct_from(tag))
    return (
        session.scalar(
            update(KursquelleZeile)
            .where(*bedingung)
            .values(abruf_tag=tag)
            .returning(KursquelleZeile.benutzer_id)
        )
        is not None
    )


# --- Prüfen -------------------------------------------------------------------------------------


def pruefe_kurse(
    kurse: Iterable[Tageskurs], *, von: date, bis: date, tag: date
) -> tuple[dict[date, Decimal], int]:
    """Kurse im Zeitraum, die gespeichert werden dürfen, und wie viele verworfen sind (Kap. 5.7).

    Raises:
        KursabrufError: wenn ein Kurs nicht in Euro ist.
    """
    gut: dict[date, Decimal] = {}
    verworfen = 0
    for eintrag in kurse:
        if eintrag.waehrung.upper() != EURO:
            raise KursabrufError(Abrufart.WAEHRUNG, eintrag.waehrung)
        if von <= eintrag.tag <= bis or eintrag.tag > tag:
            if eintrag.tag > tag or not NULL < eintrag.kurs < KURSGRENZE:
                verworfen += 1
                continue
            kurs = runde_stueck(eintrag.kurs)
            if not NULL < kurs < KURSGRENZE:  # erst nach dem Runden null oder zu groß
                verworfen += 1
                continue
            gut[eintrag.tag] = kurs
    return gut, verworfen


# --- Abrufen ------------------------------------------------------------------------------------

_LAUFENDE: Final[set[uuid.UUID]] = set()
"""Personen mit laufendem Abruf. Das Backend läuft in einem Prozess, deshalb genügt der Speicher."""


async def rufe_ab(kontext: Kontext, ausgang: Ausgang, anlass: Anlass) -> Abruf:
    """Fehlende Kurse holen und speichern.

    Raises:
        NichtMoeglichError: wenn schon ein Abruf läuft oder die Einrichtung sich ändert.
    """
    if kontext.benutzer_id in _LAUFENDE:
        raise NichtMoeglichError(LAEUFT_NOCH)
    _LAUFENDE.add(kontext.benutzer_id)
    beginn = time.monotonic_ns()
    ergebnis = "abgebrochen"
    try:
        lauf = _Lauf(kontext, anlass, heute())
        await lauf.laufe(ausgang)
        ergebnis = lauf.ergebnis
        return lauf.abruf()
    finally:
        _LAUFENDE.discard(kontext.benutzer_id)
        _logger.info(
            "Kursabruf: Quelle %s, Dauer %d ms, Ergebnis %s",
            kontext.zugang.quelle.value,
            (time.monotonic_ns() - beginn) // 1_000_000,
            ergebnis,
        )


@dataclass(slots=True)
class _Lauf:
    kontext: Kontext
    anlass: Anlass
    tag: date
    ergebnis: str = "ok"
    papiere: list[Papierergebnis] = field(default_factory=list[Papierergebnis], repr=False)
    neue_kurse: int = 0
    verworfen: int = 0
    unlesbar: int = 0
    meldung: str | None = None

    def abruf(self) -> Abruf:
        return Abruf(
            tuple(self.papiere), self.neue_kurse, self.verworfen, self.unlesbar, self.meldung
        )

    async def laufe(self, ausgang: Ausgang) -> None:
        plan = await self.kontext.tue(self._beginne)
        if plan is None:
            self.ergebnis = "heute_schon"
            return
        async with ausgang.verbinde(GRENZEN) as leitung:
            for eintrag in plan:
                if isinstance(eintrag, Papierergebnis):
                    self.papiere.append(eintrag)
                elif self.meldung is not None:
                    self._vermerke(eintrag, Abrufstand.OFFEN)
                else:
                    await self._frage(leitung, eintrag)
        offen = sum(p.stand in {Abrufstand.OFFEN, Abrufstand.FEHLER} for p in self.papiere)
        if offen and self.ergebnis == "ok":
            self.ergebnis = "teilweise"
        await self.kontext.tue(lambda session, _wer, _bund: self._schliesse_ab(session, offen))

    def _beginne(
        self, session: Session, wer: Person, bund: Schluesselbund
    ) -> list[Auftrag | Papierergebnis] | None:
        if not _belege_tag(session, wer.benutzer_id, self.tag, self.anlass):
            return None
        return plane(
            session,
            wer,
            bund,
            zugang=self.kontext.zugang,
            anlass=self.anlass,
            tag=self.tag,
        )

    def _schliesse_ab(self, session: Session, offen: int) -> None:
        session.execute(
            update(KursquelleZeile)
            .where(KursquelleZeile.benutzer_id == self.kontext.benutzer_id)
            .values(abruf_am=jetzt(), abruf_ergebnis=self.ergebnis, abruf_offen=offen)
        )

    def _vermerke(self, auftrag: Auftrag, stand: Abrufstand, meldung: str | None = None) -> None:
        self.papiere.append(Papierergebnis(auftrag.wertpapier_id, auftrag.name, stand, meldung))

    async def _frage(self, leitung: Leitung, auftrag: Auftrag) -> None:
        # Entfernen wirkt spätestens vor der nächsten Abfrage.
        await self.kontext.tue(lambda _session, _wer, _bund: None)
        zugang = self.kontext.zugang
        try:
            antwort = await QUELLEN[zugang.quelle].kurse(
                leitung, zugang, auftrag.papier, auftrag.von, auftrag.bis
            )
            gut, verworfen = pruefe_kurse(
                antwort.kurse,
                von=auftrag.von,
                bis=auftrag.bis,
                tag=self.tag,
            )
        except KursabrufError as fehler:
            if fehler.art in ANHALTEN:
                self.ergebnis, self.meldung = fehler.art.value, str(fehler)
                self._vermerke(auftrag, Abrufstand.OFFEN)
            else:
                self._vermerke(auftrag, Abrufstand.FEHLER, str(fehler))
            return
        self.verworfen += verworfen
        self.unlesbar += antwort.unlesbar
        neu = 0
        if gut:
            neu = await self.kontext.tue(
                lambda session, wer, _: _speichere(session, wer, auftrag, gut, self.tag)
            )
        self.neue_kurse += neu
        self._vermerke(auftrag, self._stand(auftrag, neu, bool(gut)))

    def _stand(self, auftrag: Auftrag, neu: int, geliefert: bool) -> Abrufstand:
        if neu:
            return Abrufstand.NEU
        lange_her = auftrag.zuletzt is None or auftrag.zuletzt < self.tag - ERSTE_TAGE
        if not geliefert and lange_her and self.anlass is not Anlass.NACHLADEN:
            return Abrufstand.KEIN_KURS
        return Abrufstand.AKTUELL


def _speichere(
    session: Session, wer: Person, auftrag: Auftrag, kurse: dict[date, Decimal], tag: date
) -> int:
    try:
        return speichere_abgerufene(
            session, person=wer, wertpapier_id=auftrag.wertpapier_id, kurse=kurse, heute=tag
        )
    except UnbekanntError:  # inzwischen gelöscht
        return 0


# --- Kurs testen --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Probe:
    """Was die Quelle zu einer Kennung nennt, bevor sie gespeichert wird."""

    name: str | None = field(repr=False)
    boersenplatz: str | None
    waehrung: str
    tag: date
    kurs: Decimal = field(repr=False)
    andere_isin: bool
    """Die Quelle führt unter der Kennung ein Wertpapier mit anderer ISIN."""


def papier_zum_testen(
    session: Session, wer: Person, wertpapier_id: uuid.UUID, kennung: str | None
) -> Papier:
    """Raises:
    UnbekanntError: siehe ``eigenes_wertpapier``.
    NichtMoeglichError: bei einer Anleihe.
    """
    zeile = eigenes_wertpapier(session, wer, wertpapier_id)
    if zeile.art == Wertpapierart.ANLEIHE.value:
        msg = "Für Anleihen gibt es keinen Kursabruf, weil dort Kurse in Prozent gelten."
        raise NichtMoeglichError(msg)
    return Papier(zeile.isin, kennung)


async def teste(
    leitung: Leitung, zugang: Quellenzugang, papier: Papier, bekannt: Treffer | None
) -> Probe:
    """Name, Börsenplatz und letzter Kurs zur Kennung; gespeichert wird nichts. ``bekannt`` ist
    der gemerkte Treffer einer Suche und spart die Abfrage nach der Währung.

    Raises:
        KursabrufError: auch bei einer anderen Währung als Euro und ohne aktuellen Kurs.
    """
    quelle, tag = QUELLEN[zugang.quelle], heute()
    treffer = bekannt or await quelle.beschreibe(leitung, zugang, papier)
    if treffer is not None and (treffer.waehrung or "").upper() != EURO:
        raise KursabrufError(Abrufart.WAEHRUNG, treffer.waehrung)
    von = tag - ERSTE_TAGE
    antwort = await quelle.kurse(leitung, zugang, papier, von, tag)
    gut, _ = pruefe_kurse(antwort.kurse, von=von, bis=tag, tag=tag)
    if not gut:
        raise KursabrufError(Abrufart.KEIN_KURS)
    letzter = max(gut)
    return Probe(
        name=None if treffer is None else treffer.name,
        boersenplatz=None if treffer is None else treffer.boersenplatz,
        waehrung=EURO,
        tag=letzter,
        kurs=gut[letzter],
        andere_isin=treffer is not None and treffer.isin not in {None, papier.isin},
    )
