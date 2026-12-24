# SPDX-License-Identifier: AGPL-3.0-or-later
"""Forderungen lesen und zu einem Stichtag rechnen (Fachkonzept Kap. 5, E-70).

Zinsen, Anrechnung und Verjährung kommen aus dem Rechenwerk und werden bei jeder Abfrage neu
berechnet. Stornierte Bestandteile und Zahlungen zählen nicht (E-26). Die Verjährung zeigt bei
offenen Prüfpunkten das früheste Ende (Kap. 5.5).
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, aliased

from app.kern.haushalt import Haushalt
from app.kern.ledger import EXTERNE_MITTEL, Buchung, Konto, Posting
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.stammdaten import Stammdaten, StammdatenError
from app.kern.texte import NICHT_LESBAR, Texttabelle, lies_texte
from app.module.forderungen.db import (
    BESTANDTEIL,
    FORDERUNG,
    SCHULDNER,
    TITEL,
    WIEDERVORLAGE,
    ForderungBestandteil,
    ForderungEreignis,
    Forderungstitelart,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    ForderungZinsregel,
    Schuldner,
)
from app.module.forderungen.ereignisse import aus_zeile
from app.module.forderungen.erledigung import Erledigung, erledigt
from app.rechenwerk import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Gruppe,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zahlung,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
    erlasse_aus,
)
from app.rechenwerk.berechnung import Ergebnis, berechne
from app.rechenwerk.verjaehrung import (
    FruehesteVerjaehrung,
    Neubeginnwahl,
    Pruefpunkte,
    Ruecklastschriftwahl,
    Werktagswahl,
    frueheste_verjaehrung,
)

OHNE_BUNDESLAND = (
    "Für die Verjährung fehlt das Bundesland des Haushalts. Trage es in den Einstellungen ein."
)


class Forderungszustand(StrEnum):
    """Stand einer Forderung am Stichtag."""

    OFFEN = "offen"
    AUSGEGLICHEN = "ausgeglichen"
    IRRTUEMLICH = "irrtuemlich"
    NICHT_BERECHNET = "nicht_berechnet"


@dataclass(frozen=True, slots=True)
class Schuldnerdaten:
    id: uuid.UUID
    name: str | None
    anschrift: str | None
    kontakt: str | None
    notiz: str | None
    nicht_lesbar: bool


@dataclass(frozen=True, slots=True)
class Bestandteildaten:
    id: uuid.UUID
    kennung: str
    bezeichnung: str | None
    nicht_lesbar: bool
    storniert_am: date | None
    teil: Bestandteil
    """Angaben für die Berechnung, mit den Zinsregeln."""


@dataclass(frozen=True, slots=True)
class Ereignisdaten:
    id: uuid.UUID
    typ: str
    datum: date
    betrag: Decimal | None
    """Betrag einer Zahlung oder eines Verzichts."""
    buchung_id: uuid.UUID | None
    storniert: bool
    ereignis: Ereignis


@dataclass(frozen=True, slots=True)
class Titeldaten:
    id: uuid.UUID
    art: Forderungstitelart
    stelle: str | None
    aktenzeichen: str | None
    nicht_lesbar: bool
    land: str | None
    erlassen_am: date | None


@dataclass(frozen=True, slots=True)
class Wiedervorlagedaten:
    id: uuid.UUID
    betreff: str | None
    notiz: str | None
    nicht_lesbar: bool
    faellig_am: date
    erledigt_am: date | None


@dataclass(frozen=True, slots=True)
class Inhalt:
    """Alles, was die Berechnung einer Forderung braucht, dazu ihre Texte."""

    id: uuid.UUID
    schuldner: Schuldnerdaten
    bezeichnung: str | None
    rechtsgrund: str | None
    notiz: str | None
    nicht_lesbar: bool
    parameter: Aktenparameter
    pruefpunkte: Pruefpunkte
    eroeffnet_am: date
    irrtuemlich_am: date | None
    bestandteile: tuple[Bestandteildaten, ...]
    ereignisse: tuple[Ereignisdaten, ...]
    haushalt_land: str | None

    @property
    def geltende_teile(self) -> list[Bestandteil]:
        return [b.teil for b in self.bestandteile if b.storniert_am is None]

    @property
    def geltende_ereignisse(self) -> list[Ereignis]:
        return [e.ereignis for e in self.ereignisse if not e.storniert]

    @property
    def zahlungen(self) -> list[Zahlung]:
        return [
            Zahlung(e.datum, e.betrag)
            for e in self.ereignisse
            if e.buchung_id is not None and not e.storniert and e.betrag is not None
        ]

    @property
    def anzeige(self) -> str:
        """„Schuldner, Bezeichnung“ für andere Stellen der Oberfläche."""
        teile = [t for t in (self.schuldner.name, self.bezeichnung) if t]
        return ", ".join(teile) or "Nicht lesbare Forderung"


@dataclass(frozen=True, slots=True)
class Stand:
    """Ergebnis der Berechnung zum Stichtag; ``hinweise`` nennt, was sich nicht rechnen ließ."""

    zustand: Forderungszustand
    ergebnis: Ergebnis | None
    verjaehrung: tuple[FruehesteVerjaehrung, ...] | None
    hinweise: tuple[str, ...] = ()
    erledigt: Mapping[str, Erledigung] = field(default_factory=dict[str, Erledigung])
    """Gegenstände der Verjährung, von denen am Stichtag nichts mehr offen ist."""

    @property
    def offen(self) -> Decimal | None:
        if self.zustand is Forderungszustand.IRRTUEMLICH:
            return Decimal(0)
        return None if self.ergebnis is None else self.ergebnis.gesamt

    @property
    def verjaehrt_ab(self) -> date | None:
        """Frühestes Ende der Verjährung über alle Teile, von denen noch etwas offen ist."""
        return min(
            (
                v.eintrag.ende
                for v in self.verjaehrung or ()
                if v.eintrag.ende is not None and v.eintrag.gegenstand not in self.erledigt
            ),
            default=None,
        )


# --- Lesen --------------------------------------------------------------------------------------


def _texte(
    bund: Schluesselbund, tabelle: Texttabelle, zeile: object
) -> tuple[dict[str, str | None], bool]:
    """Texte der Zeile, ``None`` für nicht lesbare; dazu, ob einer nicht lesbar ist."""
    gelesen = lies_texte(bund, tabelle, zeile)
    texte = {spalte: t if isinstance(t, str) else None for spalte, t in gelesen.items()}
    return texte, any(t is NICHT_LESBAR for t in gelesen.values())


def _schuldnerdaten(bund: Schluesselbund, zeile: Schuldner) -> Schuldnerdaten:
    texte, nicht_lesbar = _texte(bund, SCHULDNER, zeile)
    return Schuldnerdaten(id=zeile.id, nicht_lesbar=nicht_lesbar, **texte)


def schuldnerliste(
    session: Session, *, person: Person, bund: Schluesselbund
) -> list[Schuldnerdaten]:
    """Eigene Schuldner nach Namen."""
    zeilen = session.scalars(
        select(Schuldner).where(
            Schuldner.haushalt_id == person.haushalt_id,
            Schuldner.eigentuemer_id == person.benutzer_id,
        )
    )
    daten = [_schuldnerdaten(bund, z) for z in zeilen]
    return sorted(daten, key=lambda s: ((s.name or "").casefold(), str(s.id)))


def _bestandteile(
    session: Session, bund: Schluesselbund, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Bestandteildaten]]:
    zeilen = session.scalars(
        select(ForderungBestandteil)
        .where(ForderungBestandteil.forderung_id.in_(ids))
        .order_by(ForderungBestandteil.laufnummer)
    ).all()
    regeln: dict[uuid.UUID, list[Zinsregel]] = defaultdict(list)
    for r in session.scalars(
        select(ForderungZinsregel).where(
            ForderungZinsregel.bestandteil_id.in_([z.id for z in zeilen])
        )
    ):
        regeln[r.bestandteil_id].append(
            Zinsregel(Zinsregeltyp(r.typ), ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz)
        )
    ergebnis: dict[uuid.UUID, list[Bestandteildaten]] = defaultdict(list)
    for z in zeilen:
        texte, nicht_lesbar = _texte(bund, BESTANDTEIL, z)
        ergebnis[z.forderung_id].append(
            Bestandteildaten(
                id=z.id,
                kennung=z.kennung,
                bezeichnung=texte["bezeichnung"],
                nicht_lesbar=nicht_lesbar,
                storniert_am=z.storniert_am,
                teil=Bestandteil(
                    z.kennung,
                    Bestandteilart(z.art),
                    z.ursprungsbetrag,
                    regeln[z.id],
                    z.entstanden_am,
                    faellig_am=z.faellig_am,
                    kenntnis_am=z.kenntnis_am,
                ),
            )
        )
    return ergebnis


def _ereignisse(
    session: Session, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Ereignisdaten]]:
    zeilen = session.scalars(
        select(ForderungEreignis)
        .where(ForderungEreignis.forderung_id.in_(ids))
        .order_by(ForderungEreignis.datum, ForderungEreignis.erfasst_am, ForderungEreignis.id)
    ).all()
    buchungen = [z.buchung_id for z in zeilen if z.buchung_id is not None]
    storno = aliased(Buchung)
    gezahlt: dict[uuid.UUID, tuple[Decimal, bool]] = {
        buchung_id: (betrag, storniert)
        for buchung_id, betrag, storniert in session.execute(
            select(
                Posting.buchung_id,
                Posting.betrag,
                exists().where(storno.storno_von == Posting.buchung_id),
            )
            .join(Konto, Konto.id == Posting.konto_id)
            .where(Posting.buchung_id.in_(buchungen), Konto.rolle == EXTERNE_MITTEL)
        )
    }
    ergebnis: dict[uuid.UUID, list[Ereignisdaten]] = defaultdict(list)
    for z in zeilen:
        ereignis = aus_zeile(z)
        betrag, storniert = ereignis.betrag, False
        if z.buchung_id is not None:
            betrag, storniert = gezahlt[z.buchung_id]
        ergebnis[z.forderung_id].append(
            Ereignisdaten(z.id, z.typ, z.datum, betrag, z.buchung_id, storniert, ereignis)
        )
    return ergebnis


def _parameter(z: ForderungZeile) -> Aktenparameter:
    return Aktenparameter(
        anrechnung=Anrechnungsregel(z.anrechnung),
        tageszaehlung=Tageszaehlung(z.tageszaehlung),
        zinsbeginn=Zinsbeginn(z.zinsbeginn),
        zahltag=Zahltag(z.zahltag),
        teilung=Teilung(z.teilung),
        reihenfolge=None if z.reihenfolge is None else tuple(Gruppe(g) for g in z.reihenfolge),
    )


def lade(
    session: Session, *, person: Person, bund: Schluesselbund, forderung_id: uuid.UUID | None = None
) -> list[Inhalt]:
    """Eigene Forderungen, die zuletzt angelegte zuerst; mit ``forderung_id`` nur diese."""
    abfrage = (
        select(ForderungZeile, Schuldner)
        .join(Schuldner, Schuldner.id == ForderungZeile.schuldner_id)
        .where(
            ForderungZeile.haushalt_id == person.haushalt_id,
            ForderungZeile.eigentuemer_id == person.benutzer_id,
        )
        .order_by(ForderungZeile.angelegt_am.desc(), ForderungZeile.id)
    )
    if forderung_id is not None:
        abfrage = abfrage.where(ForderungZeile.id == forderung_id)
    zeilen = session.execute(abfrage).all()
    ids = [z.id for z, _ in zeilen]
    bestandteile = _bestandteile(session, bund, ids)
    ereignisse = _ereignisse(session, ids)
    land = session.scalar(select(Haushalt.bundesland).where(Haushalt.id == person.haushalt_id))
    ergebnis: list[Inhalt] = []
    for z, schuldner in zeilen:
        texte, nicht_lesbar = _texte(bund, FORDERUNG, z)
        ergebnis.append(
            Inhalt(
                id=z.id,
                schuldner=_schuldnerdaten(bund, schuldner),
                nicht_lesbar=nicht_lesbar,
                parameter=_parameter(z),
                pruefpunkte=Pruefpunkte(
                    Werktagswahl(z.p01), Neubeginnwahl(z.p02), Ruecklastschriftwahl(z.p17)
                ),
                eroeffnet_am=z.eroeffnet_am,
                irrtuemlich_am=z.irrtuemlich_am,
                bestandteile=tuple(bestandteile[z.id]),
                ereignisse=tuple(ereignisse[z.id]),
                haushalt_land=land,
                **texte,
            )
        )
    return ergebnis


def titel_der(session: Session, bund: Schluesselbund, forderung_id: uuid.UUID) -> list[Titeldaten]:
    """Titel der Forderung; das Recht prüft der Aufrufer."""
    ergebnis: list[Titeldaten] = []
    for z in session.scalars(
        select(ForderungTitel)
        .where(ForderungTitel.forderung_id == forderung_id)
        .order_by(ForderungTitel.laufnummer)
    ):
        texte, nicht_lesbar = _texte(bund, TITEL, z)
        ergebnis.append(
            Titeldaten(
                id=z.id,
                art=Forderungstitelart(z.art),
                nicht_lesbar=nicht_lesbar,
                land=z.land,
                erlassen_am=z.erlassen_am,
                **texte,
            )
        )
    return ergebnis


def wiedervorlagen_der(
    session: Session, bund: Schluesselbund, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Wiedervorlagedaten]]:
    """Wiedervorlagen je Forderung: offene nach Tag, danach erledigte."""
    ergebnis: dict[uuid.UUID, list[Wiedervorlagedaten]] = defaultdict(list)
    for z in session.scalars(
        select(ForderungWiedervorlage)
        .where(ForderungWiedervorlage.forderung_id.in_(ids))
        .order_by(
            ForderungWiedervorlage.erledigt_am.desc().nulls_first(),
            ForderungWiedervorlage.faellig_am,
            ForderungWiedervorlage.id,
        )
    ):
        texte, nicht_lesbar = _texte(bund, WIEDERVORLAGE, z)
        ergebnis[z.forderung_id].append(
            Wiedervorlagedaten(
                id=z.id,
                nicht_lesbar=nicht_lesbar,
                faellig_am=z.faellig_am,
                erledigt_am=z.erledigt_am,
                **texte,
            )
        )
    return ergebnis


# --- Rechnen ------------------------------------------------------------------------------------


def _rechne_verjaehrung(
    inhalt: Inhalt, stichtag: date, stammdaten: Stammdaten, ergebnis: Ergebnis
) -> tuple[tuple[FruehesteVerjaehrung, ...] | None, Sequence[str]]:
    if inhalt.haushalt_land is None:
        return None, (OHNE_BUNDESLAND,)
    try:
        return frueheste_verjaehrung(
            inhalt.geltende_teile,
            inhalt.geltende_ereignisse,
            stichtag,
            stammdaten.feiertage,
            inhalt.haushalt_land,
            inhalt.pruefpunkte,
            abschnitte=ergebnis.abschnitte,
            anrechnungen=ergebnis.anrechnungen,
        )
    except StammdatenError as fehler:
        return None, (f"Keine Verjährung: {fehler}",)


def rechne(inhalt: Inhalt, stichtag: date, stammdaten: Stammdaten) -> Stand:
    """Offener Betrag und Verjährung zum ``stichtag`` (Kap. 5.1 bis 5.3, 5.5).

    Eine als irrtümlich angelegt geschlossene Forderung wird nicht mehr berechnet.
    """
    if inhalt.irrtuemlich_am is not None:
        return Stand(Forderungszustand.IRRTUEMLICH, None, ())
    ereignisse = inhalt.geltende_ereignisse
    try:
        ergebnis = berechne(
            inhalt.parameter,
            inhalt.geltende_teile,
            inhalt.zahlungen,
            stichtag,
            stammdaten.basiszinsreihe,
            erlasse_aus(ereignisse),
        )
    except StammdatenError as fehler:
        return Stand(
            Forderungszustand.NICHT_BERECHNET, None, None, (f"Keine Berechnung: {fehler}",)
        )
    ausgeglichen = bool(inhalt.geltende_teile) and ergebnis.gesamt == 0
    if ausgeglichen:
        return Stand(Forderungszustand.AUSGEGLICHEN, ergebnis, ())
    if not inhalt.geltende_teile:
        return Stand(Forderungszustand.OFFEN, ergebnis, ())
    verjaehrung, hinweise = _rechne_verjaehrung(inhalt, stichtag, stammdaten, ergebnis)
    fertig = erledigt(
        verjaehrung or (), inhalt.geltende_teile, ergebnis, inhalt.parameter.tageszaehlung
    )
    return Stand(Forderungszustand.OFFEN, ergebnis, verjaehrung, tuple(hinweise), fertig)
