# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse abrufen, prüfen und umrechnen (Fachkonzept Kap. 5.7, 11.1; E-73, E-75).

Ein Abruf fragt nacheinander je Wertpapier, was fehlt. Vor jeder Abfrage prüft er, dass Sitzung
und Einrichtung noch gelten; nach jeder speichert er, was gekommen ist. Während die Quelle
antwortet, hält er keine Datenbankverbindung. Wiederholt wird nichts.

Kurse in fremder Währung legt er zuerst ab (``offen``). Danach rechnet er alles um, was offen oder
nur vorläufig umgerechnet ist, und lädt dafür Wechselkurse nur, wenn die vorhandenen nicht reichen.

Das Protokoll nennt nur die Art der Quelle, Dauer und Ergebnis.
"""

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import and_, func, or_, select, true, update
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.geld import EURO, runde_stueck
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
from app.kern.wechselkurse import Kursbuch, Referenzkurse, hole, lade_kursbuch
from app.kern.zeit import heute
from app.module.depot.bestand import NULL, AbgerufenerKurs, Umrechnung, Wertpapierart
from app.module.depot.db import Kursherkunft, KursOffenZeile, KursquelleZeile, KursZeile, Quellenart
from app.module.depot.depots import eigenes_wertpapier, speichere_abgerufene
from app.module.depot.fehler import NichtMoeglichError, UnbekanntError
from app.module.depot.inhalt import Depot, Wertpapier, lade
from app.module.depot.kursabruf import QUELLEN, gemerkt, offen
from app.module.depot.kursabruf.einrichtung import kennungen, zugang_der_person
from app.module.depot.kursabruf.fehler import (
    ANHALTEN,
    MELDUNGEN,
    Abrufart,
    KursabrufError,
)
from app.module.depot.kursabruf.quelle import Papier, Quellenzugang, Tageskurs
from app.module.depot.kursabruf.umrechnung import (
    gepruefte_waehrung,
    in_euro,
    rechne_um,
    referenzwaehrung,
    waehrungsname,
)

_logger = logging.getLogger(__name__)

# Produkteinstellungen (Fachkonzept 11.1). Kürzer als die Wartezeit von nginx (120 s).
GRENZEN: Final = Grenzen(ohne_daten=20, gesamt=90, bytes_hoechstens=4 * 1024 * 1024)
ERSTE_TAGE: Final = timedelta(days=14)
KURSGRENZE: Final = Decimal(10) ** 11
"""Kurse ab hier passen nicht in ``NUMERIC(19,8)``."""
NACHKOMMASTELLEN: Final = 20
"""So viele nimmt die Datenbank bei einem Kurs in fremder Währung auf; gerundet wird dort nicht."""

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
    NICHT_UMGERECHNET = "nicht_umgerechnet"
    OHNE_WECHSELKURS = "ohne_wechselkurs"
    """Weder die EZB noch die Person nennt einen Kurs für die Währung (E-81)."""
    OHNE_ZUSTIMMUNG = "ohne_zustimmung"


FEHLT: Final = frozenset(
    {
        Abrufstand.OFFEN,
        Abrufstand.FEHLER,
        Abrufstand.NICHT_UMGERECHNET,
        Abrufstand.OHNE_WECHSELKURS,
    }
)


@dataclass(frozen=True, slots=True)
class Papierergebnis:
    wertpapier_id: uuid.UUID
    name: str = field(repr=False)
    stand: Abrufstand
    meldung: str | None = None


@dataclass(frozen=True, slots=True)
class Abruf:
    """Ergebnis eines Abrufs. ``meldung`` steht da, wenn er angehalten hat, ``ezb_meldung``, wenn
    die Wechselkurse nicht zu laden waren."""

    papiere: tuple[Papierergebnis, ...] = ()
    neue_kurse: int = 0
    verworfen: int = 0
    unlesbar: int = 0
    meldung: str | None = None
    ezb_meldung: str | None = None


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

    async def tue_mit_sitzung[T](self, arbeit: Callable[[Session], T]) -> T:
        """Wie ``tue`` für Arbeit, die Person und Schlüssel nicht braucht."""
        return await self.tue(lambda session, _wer, _bund: arbeit(session))


# --- Planen -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Auftrag:
    wertpapier_id: uuid.UUID
    name: str = field(repr=False)
    papier: Papier
    von: date
    bis: date
    waehrung: str
    """Die Währung beim Zuordnen (E-75)."""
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
    """Tage, für die die Quelle schon einen Kurs genannt hat, auch noch nicht umgerechnete."""

    aeltester: date
    juengster: date
    vorlaeufig_ab: date | None
    """Der älteste vorläufige Kurs, dessen Tag noch einmal abgefragt wird."""

    def und(self, anderer: "_Vorhanden") -> "_Vorhanden":
        vorlaeufige = [t for t in (self.vorlaeufig_ab, anderer.vorlaeufig_ab) if t is not None]
        return _Vorhanden(
            min(self.aeltester, anderer.aeltester),
            max(self.juengster, anderer.juengster),
            min(vorlaeufige, default=None),
        )


def _tage_der_quelle(
    session: Session, wertpapier_ids: list[uuid.UUID], tag: date
) -> dict[uuid.UUID, _Vorhanden]:
    vorhanden: dict[uuid.UUID, _Vorhanden] = {}
    for tabelle, bedingung in (
        (
            KursZeile,
            or_(
                KursZeile.herkunft == Kursherkunft.QUELLE.value,
                KursZeile.abgerufen.is_not(None),
            ),
        ),
        (KursOffenZeile, true()),
    ):
        vorlaeufig = and_(tabelle.vorlaeufig, tabelle.tag >= tag - ERSTE_TAGE)
        for papier, *tage in session.execute(
            select(
                tabelle.wertpapier_id,
                func.min(tabelle.tag),
                func.max(tabelle.tag),
                func.min(tabelle.tag).filter(vorlaeufig),
            )
            .where(tabelle.wertpapier_id.in_(wertpapier_ids), bedingung)
            .group_by(tabelle.wertpapier_id)
        ):
            neu = _Vorhanden(*tage)
            bisher = vorhanden.get(papier)
            vorhanden[papier] = neu if bisher is None else bisher.und(neu)
    return vorhanden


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


@dataclass(frozen=True, slots=True)
class Plan:
    eintraege: list[Auftrag | Papierergebnis]
    fremd: frozenset[uuid.UUID]
    """Wertpapiere mit Bestand, die in fremder Währung zugeordnet sind oder aus einer früheren
    Zuordnung noch Kurse zum Umrechnen haben; nur ihretwegen geht etwas zur EZB."""


def plane(
    session: Session,
    wer: Person,
    bund: Schluesselbund,
    *,
    zugang: Quellenzugang,
    anlass: Anlass,
    tag: date,
) -> Plan:
    """Was abzufragen ist, und was ohne Abfrage feststeht; nach Namen."""
    depots = lade(session, person=wer, bund=bund, stichtag=tag)
    papiere = mit_bestand(depots)
    ids = [p.id for p in papiere]
    zugeordnet = kennungen(session, bund=bund, quelle=zugang.quelle, wertpapier_ids=ids)
    vorhanden = _tage_der_quelle(session, ids, tag)
    offene = offen.wartende(session, ids)
    beginn: dict[uuid.UUID, date] = {}
    for depot in depots:
        for v in depot.vorgaenge:
            if v.wertpapier_id is not None and not v.storniert:
                beginn[v.wertpapier_id] = min(v.tag, beginn.get(v.wertpapier_id, v.tag))
    plan: list[Auftrag | Papierergebnis] = []
    fremd: set[uuid.UUID] = set()
    for papier in papiere:
        if papier.art is Wertpapierart.ANLEIHE:
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.ANLEIHE))
            continue
        eintrag = zugeordnet.get(papier.id)
        kennung = None if eintrag is None else eintrag.kennung
        if kennung is None and QUELLEN[zugang.quelle].braucht_kennung(zugang):
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.OHNE_KENNUNG))
            continue
        waehrung = EURO if eintrag is None else eintrag.waehrung
        if waehrung != EURO and not zugang.ezb:
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.OHNE_ZUSTIMMUNG))
            continue
        bekannt = vorhanden.get(papier.id)
        zeitraum = _zeitraum(anlass, tag, bekannt, beginn[papier.id])
        if waehrung != EURO or (zugang.ezb and papier.id in offene):
            fremd.add(papier.id)
        if zeitraum is None:
            plan.append(Papierergebnis(papier.id, papier.anzeige, Abrufstand.AKTUELL))
            continue
        plan.append(
            Auftrag(
                papier.id,
                papier.anzeige,
                Papier(papier.isin, kennung),
                *zeitraum,
                waehrung=waehrung,
                zuletzt=None if bekannt is None else bekannt.juengster,
            )
        )
    return Plan(plan, frozenset(fremd))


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


@dataclass(frozen=True, slots=True)
class Geprueft:
    """Kurse, die gelten dürfen: in Euro gerundet, in fremder Währung genau wie von der Quelle."""

    kurse: dict[date, Decimal] = field(repr=False)
    waehrung: str
    verworfen: int


def pruefe_kurse(
    kurse: Iterable[Tageskurs], *, von: date, bis: date, tag: date, erwartet: str | None
) -> Geprueft:
    """Kurse im Zeitraum, die gespeichert werden dürfen, und wie viele verworfen sind (Kap. 5.7).

    ``erwartet`` ist die Währung beim Zuordnen. Fehlt sie, etwa bei „Kurs testen“, gilt die eine,
    die die Quelle nennt.

    Raises:
        KursabrufError: bei einer anderen, einer unbekannten und bei mehreren Währungen.
    """
    eintraege = list(kurse)
    for genannt in {k.waehrung for k in eintraege if k.waehrung is not None}:
        waehrung = gepruefte_waehrung(genannt)
        erwartet = erwartet or waehrung
        if waehrung != erwartet:
            raise KursabrufError(
                Abrufart.WAEHRUNG_ANDERS,
                waehrung=waehrungsname(waehrung),
                erwartet=waehrungsname(erwartet),
            )
    waehrung = erwartet or EURO
    gut: dict[date, Decimal] = {}
    verworfen = 0
    for eintrag in eintraege:
        if not (von <= eintrag.tag <= bis or eintrag.tag > tag):
            continue
        if eintrag.tag > tag or not _brauchbar(eintrag.kurs, waehrung):
            verworfen += 1
            continue
        gut[eintrag.tag] = runde_stueck(eintrag.kurs) if waehrung == EURO else eintrag.kurs
    return Geprueft(gut, waehrung, verworfen)


def _brauchbar(kurs: Decimal, waehrung: str) -> bool:
    """Größer als null und nicht zu groß, bei Euro auch noch nach dem Runden."""
    if not NULL < kurs < KURSGRENZE:
        return False
    if waehrung == EURO:
        return NULL < runde_stueck(kurs) < KURSGRENZE
    exponent = kurs.as_tuple().exponent
    return isinstance(exponent, int) and exponent >= -NACHKOMMASTELLEN


# --- Umrechnen ----------------------------------------------------------------------------------


async def _referenzkurse(
    kontext: Kontext,
    ausgang: Ausgang,
    bedarf: Mapping[date, set[str]],
    *,
    tag: date,
    von_selbst: bool,
) -> tuple[Referenzkurse, bool]:
    """Referenzkurse für Kurse dieser Tage und Währungen, und ob das Laden gescheitert ist."""
    return await hole(
        kontext.tue_mit_sitzung,
        ausgang,
        tage=bedarf,
        waehrungen={referenzwaehrung(w) for gefragt in bedarf.values() for w in gefragt},
        heute=tag,
        von_selbst=von_selbst,
    )


async def _eigene_kurse(kontext: Kontext, bedarf: Mapping[date, set[str]]) -> Kursbuch:
    """Eigene Wechselkurse der Person für diese Währungen (E-81)."""
    waehrungen = {referenzwaehrung(w): min(bedarf) for gefragt in bedarf.values() for w in gefragt}
    return await kontext.tue(
        lambda session, wer, _bund: lade_kursbuch(session, wer.benutzer_id, waehrungen)
    )


def _in_euro(umrechnung: Umrechnung, *, vorlaeufig: bool) -> AbgerufenerKurs | None:
    """Kurs in Euro; ``None``, wenn er sich nicht speichern lässt."""
    kurs = in_euro(umrechnung, vorlaeufig=vorlaeufig)
    return kurs if NULL < kurs.kurs < KURSGRENZE else None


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
    papiere: dict[uuid.UUID, Papierergebnis] = field(
        default_factory=dict[uuid.UUID, Papierergebnis], repr=False
    )
    neue_kurse: int = 0
    verworfen: int = 0
    unlesbar: int = 0
    meldung: str | None = None
    ezb_meldung: str | None = None

    def abruf(self) -> Abruf:
        return Abruf(
            tuple(self.papiere.values()),
            self.neue_kurse,
            self.verworfen,
            self.unlesbar,
            self.meldung,
            self.ezb_meldung,
        )

    async def laufe(self, ausgang: Ausgang) -> None:
        plan = await self.kontext.tue(self._beginne)
        if plan is None:
            self.ergebnis = "heute_schon"
            return
        async with ausgang.verbinde(GRENZEN) as leitung:
            for eintrag in plan.eintraege:
                if isinstance(eintrag, Papierergebnis):
                    self.papiere[eintrag.wertpapier_id] = eintrag
                elif self.meldung is not None:
                    self._vermerke(eintrag, Abrufstand.OFFEN)
                else:
                    await self._frage(leitung, eintrag)
        if plan.fremd:
            await self._rechne_um(ausgang, plan.fremd)
        fehlend = sum(p.stand in FEHLT for p in self.papiere.values())
        if fehlend and self.ergebnis == "ok":
            self.ergebnis = "teilweise" if self.ezb_meldung is None else Abrufart.WECHSELKURS.value
        await self.kontext.tue(lambda session, _wer, _bund: self._schliesse_ab(session, fehlend))

    def _beginne(self, session: Session, wer: Person, bund: Schluesselbund) -> Plan | None:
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

    def _schliesse_ab(self, session: Session, fehlend: int) -> None:
        session.execute(
            update(KursquelleZeile)
            .where(KursquelleZeile.benutzer_id == self.kontext.benutzer_id)
            .values(abruf_am=jetzt(), abruf_ergebnis=self.ergebnis, abruf_offen=fehlend)
        )

    def _vermerke(self, auftrag: Auftrag, stand: Abrufstand, meldung: str | None = None) -> None:
        self.papiere[auftrag.wertpapier_id] = Papierergebnis(
            auftrag.wertpapier_id, auftrag.name, stand, meldung
        )

    async def _frage(self, leitung: Leitung, auftrag: Auftrag) -> None:
        # Entfernen wirkt spätestens vor der nächsten Abfrage.
        await self.kontext.tue(lambda _session, _wer, _bund: None)
        zugang = self.kontext.zugang
        try:
            antwort = await QUELLEN[zugang.quelle].kurse(
                leitung, zugang, auftrag.papier, auftrag.von, auftrag.bis
            )
            geprueft = pruefe_kurse(
                antwort.kurse,
                von=auftrag.von,
                bis=auftrag.bis,
                tag=self.tag,
                erwartet=auftrag.waehrung,
            )
        except KursabrufError as fehler:
            if fehler.art in ANHALTEN:
                self.ergebnis, self.meldung = fehler.art.value, str(fehler)
                self._vermerke(auftrag, Abrufstand.OFFEN)
            else:
                self._vermerke(auftrag, Abrufstand.FEHLER, str(fehler))
            return
        self.verworfen += geprueft.verworfen
        self.unlesbar += antwort.unlesbar
        neu = 0
        if geprueft.kurse:
            neu = await self.kontext.tue(
                lambda session, wer, bund: _speichere(
                    session, wer, bund, zugang.quelle, auftrag, geprueft, self.tag
                )
            )
        self.neue_kurse += neu
        self._vermerke(auftrag, self._stand(auftrag, neu, bool(geprueft.kurse)))

    def _stand(self, auftrag: Auftrag, neu: int, geliefert: bool) -> Abrufstand:
        if neu:
            return Abrufstand.NEU
        lange_her = auftrag.zuletzt is None or auftrag.zuletzt < self.tag - ERSTE_TAGE
        if not geliefert and lange_her and self.anlass is not Anlass.NACHLADEN:
            return Abrufstand.KEIN_KURS
        return Abrufstand.AKTUELL

    async def _rechne_um(self, ausgang: Ausgang, fremd: frozenset[uuid.UUID]) -> None:
        """Alles umrechnen, was offen oder nur vorläufig umgerechnet ist (Kap. 5.7, E-75)."""
        kurse = await self.kontext.tue(
            lambda session, _wer, _bund: offen.umzurechnen(session, fremd)
        )
        if not kurse:
            return
        bedarf: dict[date, set[str]] = defaultdict(set)
        for kurs in kurse:
            bedarf[kurs.tag].add(kurs.waehrung)
        referenz, gescheitert = await _referenzkurse(
            self.kontext,
            ausgang,
            bedarf,
            tag=self.tag,
            von_selbst=self.anlass is Anlass.OEFFNEN,
        )
        if gescheitert:
            self.ezb_meldung = MELDUNGEN[Abrufart.WECHSELKURS]
        eigene = await _eigene_kurse(self.kontext, bedarf)
        je_papier: dict[uuid.UUID, list[offen.OffenerKurs]] = defaultdict(list)
        for kurs in kurse:
            je_papier[kurs.wertpapier_id].append(kurs)
        for papier, eintraege in je_papier.items():
            await self._rechne_papier_um(papier, eintraege, referenz, eigene)

    async def _rechne_papier_um(
        self,
        papier: uuid.UUID,
        eintraege: list[offen.OffenerKurs],
        referenz: Referenzkurse,
        eigene: Kursbuch,
    ) -> None:
        fertig: dict[date, AbgerufenerKurs] = {}
        entfallen: list[date] = []
        meldung: str | None = None
        wartet = False
        for eintrag in eintraege:
            try:
                umrechnung = rechne_um(
                    eintrag.kurs, eintrag.waehrung, eintrag.tag, referenz, eigene
                )
            except KursabrufError as fehler:
                if eintrag.gespeichert and eintrag.eigener_kurs:
                    continue  # Ihr eigener Kurs ist gelöscht; der umgerechnete bleibt.
                meldung = meldung or str(fehler)  # Der früheste Tag zählt.
                entfallen.append(eintrag.tag)
                continue
            if umrechnung is None:
                wartet = wartet or not eintrag.gespeichert
                continue
            kurs = _in_euro(umrechnung, vorlaeufig=eintrag.vorlaeufig)
            if kurs is None:
                self.verworfen += 1
                entfallen.append(eintrag.tag)
            else:
                fertig[eintrag.tag] = kurs
        neu = await self.kontext.tue(
            lambda session, wer, _: _uebernimm(session, wer, papier, eintraege, fertig, entfallen)
        )
        self.neue_kurse += neu
        bisher = self.papiere[papier]
        if bisher.stand in FEHLT:  # Der Grund der Quelle ist wichtiger.
            return
        if wartet:
            stand = Abrufstand.NICHT_UMGERECHNET
        elif neu:
            stand = Abrufstand.NEU
        else:
            stand = bisher.stand if meldung is None else Abrufstand.OHNE_WECHSELKURS
        self.papiere[papier] = replace(bisher, stand=stand, meldung=meldung)


def _gilt_noch(
    session: Session, wer: Person, bund: Schluesselbund, quelle: Quellenart, auftrag: Auftrag
) -> bool:
    """Ob ISIN und Zuordnung noch die sind, mit denen gefragt wurde (E-81). Sonst brächte die
    Antwort Kurse zurück, die die Person gerade entfernt hat. Das Wertpapier ist danach gesperrt."""
    papier = eigenes_wertpapier(session, wer, auftrag.wertpapier_id, sperren=True)
    eintrag = kennungen(session, bund=bund, quelle=quelle, wertpapier_ids=[papier.id]).get(
        papier.id
    )
    jetzige = (None, EURO) if eintrag is None else (eintrag.kennung, eintrag.waehrung)
    return (papier.isin, *jetzige) == (
        auftrag.papier.isin,
        auftrag.papier.kennung,
        auftrag.waehrung,
    )


def _speichere(
    session: Session,
    wer: Person,
    bund: Schluesselbund,
    quelle: Quellenart,
    auftrag: Auftrag,
    geprueft: Geprueft,
    tag: date,
) -> int:
    """Kurse in Euro speichern, andere ablegen, bis sie umgerechnet sind."""
    try:
        if not _gilt_noch(session, wer, bund, quelle, auftrag):
            return 0
        if geprueft.waehrung == EURO:
            return speichere_abgerufene(
                session,
                person=wer,
                wertpapier_id=auftrag.wertpapier_id,
                kurse={
                    t: AbgerufenerKurs(kurs, vorlaeufig=t == tag)
                    for t, kurs in geprueft.kurse.items()
                },
            )
        offen.lege_ab(
            session,
            person=wer,
            wertpapier_id=auftrag.wertpapier_id,
            waehrung=geprueft.waehrung,
            kurse=geprueft.kurse,
            heute=tag,
        )
    except UnbekanntError:  # inzwischen gelöscht
        pass
    return 0


def _uebernimm(
    session: Session,
    wer: Person,
    papier: uuid.UUID,
    eintraege: list[offen.OffenerKurs],
    fertig: dict[date, AbgerufenerKurs],
    entfallen: list[date],
) -> int:
    """Nur, was noch so gespeichert ist wie beim Umrechnen; Entferntes bleibt entfernt (E-81)."""
    try:
        eigenes_wertpapier(session, wer, papier, sperren=True)
        vorhanden = set(offen.umzurechnen(session, [papier]))
        gueltig = {eintrag.tag for eintrag in eintraege if eintrag in vorhanden}
        return offen.uebernimm(
            session,
            person=wer,
            wertpapier_id=papier,
            kurse={t: kurs for t, kurs in fertig.items() if t in gueltig},
            entfallen=[t for t in entfallen if t in gueltig],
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
    andere_isin: bool
    """Die Quelle führt unter der Kennung ein Wertpapier mit anderer ISIN."""
    tag: date | None = None
    kurs: AbgerufenerKurs | None = None
    """Fehlt nur, solange die Person dem Laden der Wechselkurse noch nicht zugestimmt hat, und
    ohne Wechselkurs."""
    ohne_wechselkurs: str | None = None
    """Meldung, wenn weder die EZB noch die Person einen Kurs für die Währung nennt (E-81)."""


def papier_zum_testen(
    session: Session, wer: Person, wertpapier_id: uuid.UUID, kennung: str | None
) -> Papier:
    """Raises:
    UnbekanntError: siehe ``eigenes_wertpapier``.
    NichtMoeglichError: bei einer Anleihe.
    """
    zeile = eigenes_wertpapier(session, wer, wertpapier_id)
    if zeile.art == Wertpapierart.ANLEIHE.value:
        msg = (
            "Für Anleihen gibt es keinen Kursabruf, weil dort Kurse in Prozent gelten. Trage den "
            "Kurs von Hand ein."
        )
        raise NichtMoeglichError(msg)
    return Papier(zeile.isin, kennung)


async def teste(kontext: Kontext, ausgang: Ausgang, leitung: Leitung, papier: Papier) -> Probe:
    """Name, Börsenplatz und letzter Kurs zur Kennung, in Euro umgerechnet; gespeichert wird davon
    nichts. Der gemerkte Treffer einer Suche spart die Abfrage nach der Währung.

    Raises:
        KursabrufError: auch bei einer unbekannten Währung, ohne aktuellen Kurs und wenn die
            Wechselkurse nicht zu laden sind.
    """
    zugang, tag = kontext.zugang, heute()
    quelle, wer = QUELLEN[zugang.quelle], kontext.benutzer_id
    treffer = gemerkt.gemerkter(wer, zugang.quelle, papier.kennung)
    if treffer is None:
        treffer = await quelle.beschreibe(leitung, zugang, papier)
        if treffer is not None:
            gemerkt.merke(wer, zugang.quelle, [treffer])
    erwartet = None if treffer is None else gepruefte_waehrung(treffer.waehrung)

    def probe(waehrung: str) -> Probe:
        return Probe(
            name=None if treffer is None else treffer.name,
            boersenplatz=None if treffer is None else treffer.boersenplatz,
            waehrung=waehrung,
            andere_isin=treffer is not None and treffer.isin not in {None, papier.isin},
        )

    if erwartet not in {None, EURO} and not zugang.ezb:
        return probe(erwartet or EURO)  # Ohne Zustimmung kostet der Test noch keinen Kurs.
    von = tag - ERSTE_TAGE
    antwort = await quelle.kurse(leitung, zugang, papier, von, tag)
    geprueft = pruefe_kurse(antwort.kurse, von=von, bis=tag, tag=tag, erwartet=erwartet)
    if not geprueft.kurse:
        raise KursabrufError(Abrufart.KEIN_KURS)
    letzter = max(geprueft.kurse)
    ergebnis = probe(geprueft.waehrung)
    kurs = geprueft.kurse[letzter]
    if geprueft.waehrung == EURO:
        return replace(ergebnis, tag=letzter, kurs=AbgerufenerKurs(kurs, vorlaeufig=letzter == tag))
    if not zugang.ezb:
        return ergebnis
    bedarf = {letzter: {geprueft.waehrung}}
    referenz, _ = await _referenzkurse(kontext, ausgang, bedarf, tag=tag, von_selbst=False)
    eigene = await _eigene_kurse(kontext, bedarf)
    try:
        umrechnung = rechne_um(kurs, geprueft.waehrung, letzter, referenz, eigene)
    except KursabrufError as fehler:
        return replace(ergebnis, ohne_wechselkurs=str(fehler))
    if umrechnung is None:
        raise KursabrufError(Abrufart.WECHSELKURS)
    in_euro_ = _in_euro(umrechnung, vorlaeufig=letzter == tag)
    if in_euro_ is None:
        raise KursabrufError(Abrufart.KEIN_KURS)
    return replace(ergebnis, tag=letzter, kurs=in_euro_)
