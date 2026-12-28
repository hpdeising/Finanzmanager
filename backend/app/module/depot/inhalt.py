# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Depots lesen und zu einem Stichtag rechnen (Fachkonzept Kap. 5.7, 11.1; E-71)."""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import zip_longest

from sqlalchemy import Select, exists, select, true
from sqlalchemy.orm import Session, aliased

from app.kern.geld import runde_auf_cent
from app.kern.rhythmus import Rhythmus
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte
from app.module.depot.bestand import (
    NULL,
    Abgang,
    Bestand,
    Umrechnung,
    Vorgang,
    Vorgangsart,
    Wertpapierart,
    ist_sprung,
    kurswert,
    rechne_bestand,
)
from app.module.depot.buchung import geldfluss
from app.module.depot.db import (
    DEPOT,
    VORGANG,
    WERTPAPIER,
    DepotVorgang,
    DepotZeile,
    Kursherkunft,
    KursZeile,
    SparplanZeile,
    WertpapierZeile,
)
from app.module.depot.merkmal import Platz, ordne, zeitpunkt


@dataclass(frozen=True, slots=True)
class Kursstand:
    """``herkunft`` fehlt bei Kursen aus der Zeit vor M9j: von Hand oder aus einer Datei."""

    id: uuid.UUID
    tag: date
    kurs: Decimal
    herkunft: Kursherkunft | None = None
    abweichend: Decimal | None = None
    """Der Kurs der Quelle, wenn sie für diesen Tag einen anderen nennt."""
    sprung: bool = False
    """Ein Kurs der Quelle weicht auffällig vom vorigen Kurs ab (Kap. 5.7, E-73)."""
    vorlaeufig: bool = False
    """Der Kurs stammt von der Quelle und vom selben Tag; er kann sich noch ändern."""
    umrechnung: Umrechnung | None = None
    """Woraus der Kurs der Quelle entstand, wenn sie eine fremde Währung nennt (E-75). Hat ein
    anderer Kurs Vorrang, gehört sie zu ``abweichend``."""


@dataclass(frozen=True, slots=True)
class Wertpapier:
    """``kurs`` ist der letzte bis zum Stichtag."""

    id: uuid.UUID
    isin: str
    art: Wertpapierart
    name: str | None = field(repr=False)
    kurs: Kursstand | None

    @property
    def nicht_lesbar(self) -> bool:
        return self.name is None

    @property
    def anzeige(self) -> str:
        return self.name or self.isin


@dataclass(frozen=True, slots=True)
class Position:
    """Bestand eines Wertpapiers in einem Depot am Stichtag."""

    wertpapier: Wertpapier
    bestand: Bestand = field(repr=False)

    @property
    def kurs(self) -> Kursstand | None:
        """Letzter Kurs, der für diesen Bestand zählt: nie einer von vor der letzten Teilung.

        Umgerechnet wird er nicht, weil Kurslisten alte Kurse teils schon bereinigt führen
        (Kap. 5.7 Nr. 7).
        """
        return None if self.kurs_vor_teilung is not None else self.wertpapier.kurs

    @property
    def kurs_vor_teilung(self) -> date | None:
        """Tag der letzten Teilung, wenn der letzte Kurs von davor ist."""
        kurs, geteilt_am = self.wertpapier.kurs, self.bestand.geteilt_am
        if kurs is None or geteilt_am is None or kurs.tag >= geteilt_am:
            return None
        return geteilt_am

    @property
    def kurswert(self) -> Decimal | None:
        if self.kurs is None:
            return None
        return kurswert(self.wertpapier.art, self.bestand.stueck, self.kurs.kurs)

    @property
    def gewinn(self) -> Decimal | None:
        """Nicht realisierter Gewinn oder Verlust der Stücke mit bekanntem Einstand."""
        kurs, einstand = self.kurs, self.bestand.einstand
        if kurs is None or einstand is None:
            return None
        stueck = self.bestand.stueck - self.bestand.stueck_ohne_einstand
        return kurswert(self.wertpapier.art, stueck, kurs.kurs) - einstand


@dataclass(frozen=True, slots=True)
class Vorgangsdaten:
    id: uuid.UUID
    art: Vorgangsart
    tag: date
    laufnummer: int
    wertpapier_id: uuid.UUID | None
    stueck: Decimal | None = field(repr=False)
    betrag: Decimal | None = field(repr=False)
    gebuehr: Decimal = field(repr=False)
    steuer: Decimal = field(repr=False)
    neu: Decimal | None
    alt: Decimal | None
    einstand: Decimal | None = field(repr=False)
    angeschafft_am: date | None
    fremdwaehrung: str | None
    umrechnungskurs: Decimal | None
    notiz: str | None = field(repr=False)
    nicht_lesbar: bool
    buchung_id: uuid.UUID | None
    storniert: bool

    @property
    def geldfluss(self) -> Decimal:
        """Was der Vorgang auf dem Bankkonto bewegt; null ohne Bewegung."""
        return geldfluss(self.art, self.betrag or NULL, self.gebuehr, self.steuer)


@dataclass(frozen=True, slots=True)
class Sparplan:
    id: uuid.UUID
    depot_id: uuid.UUID
    wertpapier: Wertpapier
    betrag: Decimal = field(repr=False)
    rhythmus: Rhythmus
    beginn: date
    ende: date | None


@dataclass(frozen=True, slots=True)
class Ausschuettungen:
    """Ausschüttungen eines Monats oder Jahres, alle Beträge in Euro."""

    beginn: date
    """Der erste Tag des Zeitraums."""
    betrag: Decimal
    gebuehr: Decimal
    steuer: Decimal

    @property
    def netto(self) -> Decimal:
        return self.betrag - self.gebuehr - self.steuer


@dataclass(frozen=True, slots=True)
class Depot:
    """Ein Depot am Stichtag. ``vorgaenge`` enthält alle, auch stornierte und spätere."""

    id: uuid.UUID
    name: str | None = field(repr=False)
    bank: str | None = field(repr=False)
    nicht_lesbar: bool
    geschlossen_am: date | None
    positionen: tuple[Position, ...] = field(repr=False)
    """Alle Wertpapiere mit einem Vorgang, auch ganz verkaufte."""
    vorgaenge: tuple[Vorgangsdaten, ...] = field(repr=False)
    ausschuettungen: tuple[Ausschuettungen, ...] = field(repr=False)
    """Je Monat."""
    ausschuettungen_je_jahr: tuple[Ausschuettungen, ...] = field(repr=False)
    sparplaene: tuple[Sparplan, ...] = field(repr=False)
    ziel_monat: Decimal | None = field(default=None, repr=False)
    anteil_grenze: Decimal | None = field(default=None, repr=False)

    @property
    def anzeige(self) -> str:
        return self.name or "Depot"

    @property
    def bestaende(self) -> tuple[Position, ...]:
        return tuple(p for p in self.positionen if p.bestand.posten)

    @property
    def ohne_kurs(self) -> int:
        return sum(p.kurswert is None for p in self.bestaende)

    @property
    def kurswert(self) -> Decimal:
        """Summe der Bestände mit Kurs."""
        return sum((p.kurswert for p in self.bestaende if p.kurswert is not None), NULL)

    @property
    def abgaenge(self) -> tuple[tuple[Wertpapier, Abgang], ...]:
        """Verkäufe und Ausbuchungen, die neuesten zuerst."""
        alle = [(p.wertpapier, a) for p in self.positionen for a in p.bestand.abgaenge]
        return tuple(sorted(alle, key=lambda paar: paar[1].tag, reverse=True))


def merkmal_von(bund: Schluesselbund, zeile: DepotVorgang) -> str | None:
    """Merkmal der Auszugszeile, aus der der Vorgang stammt (E-74); ``None``, wenn es keines gibt
    oder es sich nicht öffnen lässt."""
    if zeile.merkmal is None:
        return None
    text = lies_texte(bund, VORGANG, zeile)["merkmal"]
    return None if text is NICHT_LESBAR else text


def _platz(bund: Schluesselbund, zeile: DepotVorgang) -> Platz:
    merkmal = merkmal_von(bund, zeile)
    return Platz(zeile.tag, zeile.laufnummer, None if merkmal is None else zeitpunkt(merkmal))


def als_vorgaenge(bund: Schluesselbund, zeilen: Iterable[DepotVorgang]) -> list[Vorgang]:
    """Geltende Vorgänge eines Depots mit ihrer Reihenfolge am Tag (Kap. 5.7, E-74)."""
    geltend = list(zeilen)
    nummern = ordne(_platz(bund, z) for z in geltend)
    return [als_vorgang(z, nummern[z.laufnummer]) for z in geltend]


def als_vorgang(zeile: DepotVorgang, laufnummer: int) -> Vorgang:
    """``laufnummer`` ist der Platz, der am Tag gilt."""
    return Vorgang(
        id=zeile.id,
        art=Vorgangsart(zeile.art),
        tag=zeile.tag,
        laufnummer=laufnummer,
        stueck=zeile.stueck or NULL,
        betrag=zeile.betrag or NULL,
        gebuehr=zeile.gebuehr,
        steuer=zeile.steuer,
        neu=zeile.verhaeltnis_neu,
        alt=zeile.verhaeltnis_alt,
        einstand=zeile.einstand,
        angeschafft_am=zeile.angeschafft_am,
    )


def wertpapiere(
    session: Session, *, person: Person, bund: Schluesselbund, stichtag: date
) -> list[Wertpapier]:
    """Eigene Wertpapiere nach Namen, mit dem letzten Kurs bis zum Stichtag."""
    zeilen = session.scalars(
        select(WertpapierZeile).where(
            WertpapierZeile.haushalt_id == person.haushalt_id,
            WertpapierZeile.eigentuemer_id == person.benutzer_id,
        )
    ).all()
    kurse = _letzte_kurse(session, [z.id for z in zeilen], stichtag)
    ergebnis: list[Wertpapier] = []
    for zeile in zeilen:
        name = lies_texte(bund, WERTPAPIER, zeile)["name"]
        ergebnis.append(
            Wertpapier(
                zeile.id,
                zeile.isin,
                Wertpapierart(zeile.art),
                None if name is NICHT_LESBAR else name,
                kurse.get(zeile.id),
            )
        )
    return sorted(ergebnis, key=lambda w: (w.anzeige.casefold(), w.isin))


def _teilungstage(
    session: Session, wertpapier_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[date]]:
    """Tage geltender Teilungen je eigenem Wertpapier, in allen Depots."""
    tage: dict[uuid.UUID, list[date]] = defaultdict(list)
    for papier, tag in session.execute(
        select(DepotVorgang.wertpapier_id, DepotVorgang.tag).where(
            DepotVorgang.wertpapier_id.in_(list(wertpapier_ids)),
            DepotVorgang.art == Vorgangsart.TEILUNG.value,
            DepotVorgang.storniert_am.is_(None),
        )
    ):
        if papier is not None:
            tage[papier].append(tag)
    return tage


def _kursstand(k: KursZeile, voriger: KursZeile | None, teilungen: Iterable[date]) -> Kursstand:
    herkunft = None if k.herkunft is None else Kursherkunft(k.herkunft)
    vergleichbar = (
        herkunft is Kursherkunft.QUELLE
        and voriger is not None
        and not any(voriger.tag < t <= k.tag for t in teilungen)
    )
    von_der_quelle = herkunft is Kursherkunft.QUELLE
    abweichend = k.abgerufen if k.abgerufen != k.kurs else None
    return Kursstand(
        k.id,
        k.tag,
        k.kurs,
        herkunft,
        abweichend,
        vergleichbar and voriger is not None and _springt(voriger, k),
        von_der_quelle and k.vorlaeufig,
        _umrechnung(k) if von_der_quelle or abweichend is not None else None,
    )


def _springt(voriger: KursZeile, k: KursZeile) -> bool:
    """Verglichen wird in der Währung der Quelle, wenn sie beide Kurse darin nennt (E-75)."""
    gleiche = k.quelle_waehrung is not None and voriger.quelle_waehrung == k.quelle_waehrung
    if gleiche and voriger.quelle_kurs is not None and k.quelle_kurs is not None:
        return ist_sprung(voriger.quelle_kurs, k.quelle_kurs)
    return ist_sprung(voriger.kurs, k.kurs)


def _umrechnung(k: KursZeile) -> Umrechnung | None:
    if (
        k.quelle_kurs is None
        or k.quelle_waehrung is None
        or k.referenzkurs is None
        or k.referenz_tag is None
    ):
        return None
    return Umrechnung(
        k.quelle_kurs,
        k.quelle_waehrung,
        k.referenzkurs,
        k.referenz_tag,
        k.umrechnung_vorlaeufig,
        k.eigener_kurs,
    )


def _letzte_kurse(
    session: Session, wertpapier_ids: list[uuid.UUID], stichtag: date
) -> dict[uuid.UUID, Kursstand]:
    """Der letzte Kurs je Wertpapier bis zum Stichtag, verglichen mit dem vorigen."""
    juengste = (
        select(KursZeile)
        .where(KursZeile.wertpapier_id == WertpapierZeile.id, KursZeile.tag <= stichtag)
        .order_by(KursZeile.tag.desc())
        .limit(2)
        .lateral()
    )
    eintrag = aliased(KursZeile, juengste)
    je_papier: dict[uuid.UUID, list[KursZeile]] = defaultdict(list)
    for k in session.scalars(
        select(eintrag)
        .select_from(WertpapierZeile)
        .join(juengste, true())
        .where(WertpapierZeile.id.in_(wertpapier_ids))
        .order_by(eintrag.tag.desc())
    ):
        je_papier[k.wertpapier_id].append(k)
    teilungen = _teilungstage(session, je_papier)
    return {
        papier: _kursstand(k[0], k[1] if len(k) > 1 else None, teilungen.get(papier, ()))
        for papier, k in je_papier.items()
    }


def kurse_von(session: Session, wertpapier_id: uuid.UUID) -> list[Kursstand]:
    """Alle Kurse eines Wertpapiers, der neueste zuerst."""
    zeilen = session.scalars(
        select(KursZeile)
        .where(KursZeile.wertpapier_id == wertpapier_id)
        .order_by(KursZeile.tag.desc())
    ).all()
    teilungen = _teilungstage(session, [wertpapier_id]).get(wertpapier_id, ())
    return [
        _kursstand(k, voriger, teilungen)
        for k, voriger in zip_longest(zeilen, zeilen[1:])
        if k is not None
    ]


def _eigene_depots(person: Person) -> Select[DepotZeile]:
    return select(DepotZeile).where(
        DepotZeile.haushalt_id == person.haushalt_id,
        DepotZeile.eigentuemer_id == person.benutzer_id,
    )


def hat_vorgang(session: Session, *, person: Person, stichtag: date) -> bool:
    """Ob es in einem eigenen Depot bis zum Stichtag einen geltenden Vorgang gibt (E-83)."""
    depots = _eigene_depots(person).with_only_columns(DepotZeile.id)
    return (
        session.scalar(
            select(
                exists().where(
                    DepotVorgang.depot_id.in_(depots),
                    DepotVorgang.storniert_am.is_(None),
                    DepotVorgang.tag <= stichtag,
                )
            )
        )
        is True
    )


@dataclass(frozen=True, slots=True)
class Depotname:
    """``name`` fehlt, wenn er sich nicht entschlüsseln lässt."""

    id: uuid.UUID
    name: str | None = field(repr=False)


def offene_depots(session: Session, *, person: Person, bund: Schluesselbund) -> list[Depotname]:
    """Nur die Namen, ohne etwas zu rechnen; in der Reihenfolge von ``lade`` (E-83)."""
    zeilen = session.scalars(
        _eigene_depots(person)
        .where(DepotZeile.geschlossen_am.is_(None))
        .order_by(DepotZeile.angelegt_am, DepotZeile.id)
    )
    namen = [(z.id, lies_texte(bund, DEPOT, z)["name"]) for z in zeilen]
    return [Depotname(i, None if name is NICHT_LESBAR else name) for i, name in namen]


def lade(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    stichtag: date,
    nur: uuid.UUID | None = None,
) -> list[Depot]:
    """Eigene Depots, offene zuerst, dann nach Anlage."""
    auswahl = _eigene_depots(person)
    if nur is not None:
        auswahl = auswahl.where(DepotZeile.id == nur)
    depots = session.scalars(auswahl.order_by(DepotZeile.angelegt_am, DepotZeile.id)).all()
    if not depots:
        return []
    papiere = {w.id: w for w in wertpapiere(session, person=person, bund=bund, stichtag=stichtag)}
    ids = [d.id for d in depots]
    vorgaenge: dict[uuid.UUID, list[DepotVorgang]] = {i: [] for i in ids}
    for zeile in session.scalars(
        select(DepotVorgang)
        .where(DepotVorgang.depot_id.in_(ids))
        .order_by(DepotVorgang.tag.desc(), DepotVorgang.laufnummer.desc(), DepotVorgang.angelegt_am)
    ):
        vorgaenge[zeile.depot_id].append(zeile)
    plaene: dict[uuid.UUID, list[Sparplan]] = {i: [] for i in ids}
    for plan in session.scalars(
        select(SparplanZeile)
        .where(SparplanZeile.depot_id.in_(ids))
        .order_by(SparplanZeile.angelegt_am, SparplanZeile.id)
    ):
        plaene[plan.depot_id].append(
            Sparplan(
                plan.id,
                plan.depot_id,
                papiere[plan.wertpapier_id],
                plan.betrag,
                Rhythmus(plan.rhythmus),
                plan.beginn,
                plan.ende,
            )
        )
    ergebnis = [
        _depot(bund, d, vorgaenge[d.id], papiere, tuple(plaene[d.id]), stichtag) for d in depots
    ]
    return sorted(ergebnis, key=lambda d: d.geschlossen_am is not None)


def _depot(
    bund: Schluesselbund,
    depot: DepotZeile,
    zeilen: list[DepotVorgang],
    papiere: Mapping[uuid.UUID, Wertpapier],
    sparplaene: tuple[Sparplan, ...],
    stichtag: date,
) -> Depot:
    texte = lies_texte(bund, DEPOT, depot)
    name, bank = (None if t is NICHT_LESBAR else t for t in (texte["name"], texte["bank"]))
    geltend = [z for z in zeilen if z.storniert_am is None]
    bis_dahin = [z for z in geltend if z.tag <= stichtag]
    vorgaenge = als_vorgaenge(bund, geltend)
    nummern = {v.id: v.laufnummer for v in vorgaenge}
    je_papier: defaultdict[uuid.UUID | None, list[Vorgang]] = defaultdict(list)
    for zeile, vorgang in zip(geltend, vorgaenge, strict=True):
        je_papier[zeile.wertpapier_id].append(vorgang)
    positionen = tuple(
        Position(papier, rechne_bestand(je_papier[i], stichtag))
        for i, papier in papiere.items()
        if i in je_papier
    )
    daten = [_vorgangsdaten(bund, z, nummern.get(z.id, z.laufnummer)) for z in zeilen]
    return Depot(
        id=depot.id,
        name=name,
        bank=bank,
        nicht_lesbar=NICHT_LESBAR in texte.values(),
        geschlossen_am=depot.geschlossen_am,
        positionen=positionen,
        vorgaenge=tuple(sorted(daten, key=lambda v: (v.tag, v.laufnummer), reverse=True)),
        ausschuettungen=_summiere(bis_dahin, lambda tag: tag.replace(day=1)),
        ausschuettungen_je_jahr=_summiere(bis_dahin, lambda tag: tag.replace(month=1, day=1)),
        sparplaene=sparplaene,
        ziel_monat=depot.ziel_monat,
        anteil_grenze=depot.anteil_grenze,
    )


def _vorgangsdaten(bund: Schluesselbund, zeile: DepotVorgang, laufnummer: int) -> Vorgangsdaten:
    notiz = lies_texte(bund, VORGANG, zeile)["notiz"]
    return Vorgangsdaten(
        id=zeile.id,
        art=Vorgangsart(zeile.art),
        tag=zeile.tag,
        laufnummer=laufnummer,
        wertpapier_id=zeile.wertpapier_id,
        stueck=zeile.stueck,
        betrag=zeile.betrag,
        gebuehr=zeile.gebuehr,
        steuer=zeile.steuer,
        neu=zeile.verhaeltnis_neu,
        alt=zeile.verhaeltnis_alt,
        einstand=zeile.einstand,
        angeschafft_am=zeile.angeschafft_am,
        fremdwaehrung=zeile.fremdwaehrung,
        umrechnungskurs=zeile.umrechnungskurs,
        notiz=None if notiz is NICHT_LESBAR else notiz,
        nicht_lesbar=notiz is NICHT_LESBAR,
        buchung_id=zeile.buchung_id,
        storniert=zeile.storniert_am is not None,
    )


def _summiere(
    zeilen: Iterable[DepotVorgang], beginn: Callable[[date], date]
) -> tuple[Ausschuettungen, ...]:
    """Ausschüttungen je Zeitraum, der neueste zuerst; ``beginn`` nennt dessen ersten Tag."""
    summen: dict[date, tuple[Decimal, Decimal, Decimal]] = {}
    for z in zeilen:
        if z.art != Vorgangsart.AUSSCHUETTUNG.value or z.betrag is None:
            continue
        ab = beginn(z.tag)
        betrag, gebuehr, steuer = summen.get(ab, (NULL, NULL, NULL))
        summen[ab] = (betrag + z.betrag, gebuehr + z.gebuehr, steuer + z.steuer)
    return tuple(
        Ausschuettungen(ab, *(runde_auf_cent(w) for w in werte))
        for ab, werte in sorted(summen.items(), reverse=True)
    )
