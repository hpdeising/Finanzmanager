# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was ein Kontoauszug ändert, vor dem Speichern berechnet (Fachkonzept Kap. 5.8, 5.10, 8; E-68,
E-76, E-78).

Vorschau und Einlesen nutzen denselben Plan. Je Konto der Datei nennt er, welche Zeilen neu sind,
in welchen Topf sie gehören, welche Umbuchungen feststehen und welcher Stand sich ergibt.
Geschrieben wird hier nichts.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from types import MappingProxyType
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.import_ import Dateisalden, iban_normiert
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import lies_texte
from app.kern.zeit import heute, zukunftsmeldung
from app.module.konten.auszug import umbuchung
from app.module.konten.auszug.abgleich import Freier, Gesucht, gleiche_ab, vergleichbar
from app.module.konten.auszug.datei import (
    HOECHSTENS_ZEILEN,
    Auszugsdatei,
    Dateizeile,
    Neu,
    Ort,
)
from app.module.konten.auszug.erkennung import (
    KEINE,
    Entscheidung,
    Erkannt,
    Erkennung,
    GenannterStand,
    Kontenbestand,
    Wahl,
    Weg,
    erkenne,
    ist_fondskonto,
    lade_bestand,
)
from app.module.konten.auszug.fonds import Fondslage, lies_lage
from app.module.konten.auszug.geldmarkt import als_auszug
from app.module.konten.auszug.rechnung import (
    Abweichung,
    Antwort,
    Art,
    Bestandsumsatz,
    Lagebild,
    Planzeile,
    Rechnung,
    Tagesfrage,
    beantworte,
    beantworte_fonds,
    weicht_ab,
)
from app.module.konten.auszug.topfwahl import Bewegung, waehle_toepfe
from app.module.konten.auszug.umbuchung import Paar, Seite
from app.module.konten.db import (
    UMSATZ,
    Bankkonto,
    Gegenseite,
    Gegenseitenantwort,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.dubletten import (
    HOECHSTENS_TAGE,
    Bekannt,
    Glied,
    dublettenschluessel,
    finde_gleiche,
    ursprung,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError
from app.module.konten.gegenseiten import (
    Gegenseitenwahl,
    Gespeichert,
    herkunft_aus,
    hinweisgeber,
    lade_antworten,
    mit_frueherer_antwort,
    paare_mit_ziel,
    passende_konten,
    seiten_an,
    suche,
)
from app.module.konten.hinweise import (
    Fund,
    Hinweisgeber,
    Vorschlag,
    fasse_zusammen,
    ist_frage,
    nennt_geldmarkt,
    ohne_andere_seite,
)
from app.module.konten.kategorien import gebuehrenkategorie, ohne_kategorie
from app.module.konten.konten import OHNE_KONTOSTAND, eigenes_konto, geprueft_betrag
from app.module.konten.stand import (
    Fixpunkt,
    Tagesbetrag,
    anfang_des_topfs,
    angelegt_tag,
    fixpunkt_von,
    topf_unvollstaendig,
)
from app.module.konten.umsaetze import pruefe_offen

NULL: Final = Decimal(0)


@dataclass(frozen=True, slots=True)
class Auszug:
    """Gelesene Datei mit dem, was die Person dazu gewählt hat."""

    datei: Auszugsdatei
    konto_id: uuid.UUID | None = None
    """Konto, von dem aus die Person einliest."""
    entscheidungen: Mapping[int, Entscheidung] = MappingProxyType({})
    """Je Nummer eines Kontos oder Topfs der Datei."""
    zeilen_in: Mapping[int, int | uuid.UUID | None] = MappingProxyType({})
    """Je Zeile ohne Topfnamen: Nummer eines Topfs der Datei, ein vorhandener Topf oder keiner."""
    topfstaende: Mapping[int | uuid.UUID, Decimal] = field(default=MappingProxyType({}), repr=False)
    """Bekannter Stand nach dem Einlesen, je Nummer eines Topfs der Datei oder vorhandenem Topf
    (Kap. 5.10, Nummer 9)."""
    gegenseiten: tuple[Gegenseitenwahl, ...] = ()
    """Antworten zu eigenen Konten, die nur als Gegenseite vorkommen (E-80)."""
    trotz_luecken: bool = False
    nochmal: bool = False
    """Auch Zeilen übernehmen, deren Umsatz storniert ist."""


@dataclass(frozen=True, slots=True)
class Topfstand:
    """Ein Topf eines Kontos nach dem Einlesen."""

    ort: Ort
    name: str = field(repr=False)
    stand: Decimal = field(repr=False)
    angegeben: bool = False
    """Die Person hat für ihn einen Stand angegeben, jetzt oder früher."""
    ohne_angabe: Decimal | None = field(default=None, repr=False)
    """Stand ohne die Angabe zu dieser Datei; fehlt, wenn es zu ihr keine gibt."""


@dataclass(frozen=True, slots=True)
class Kontoplan:
    erkannt: Erkannt
    ort: Ort
    zeilen: tuple[Planzeile, ...]
    salden: Dateisalden = field(repr=False)
    fixpunkt: Fixpunkt | None = field(repr=False)
    """Bekannter Stand nach dem Einlesen."""
    neuer_fixpunkt: bool
    vorher: Lagebild | None
    """Fehlt bei einem neuen Konto."""
    nachher: Lagebild
    toepfe: tuple[Topfstand, ...]
    frage: Tagesfrage | None
    abweichung: Abweichung | None
    fondstage: tuple[date, ...] = ()
    """Tage aller Zeilen eines Geldmarktfonds, auch derer ohne Umsatz (E-84)."""
    anfang_fehlt: bool = False
    """Die Datei verkauft mehr Anteile, als bekannt sind, und es gibt keinen bekannten Stand."""
    stand_weicht_ab: bool = False
    """Neue Umsätze eines Geldmarktfonds passen nicht zu seinem bekannten Stand."""
    wiederanlagen_storniert: int = 0
    """Käufe aus einem früheren Auszug, die sich jetzt als Wiederanlage herausstellen."""

    @property
    def nicht_zugeordnet(self) -> Decimal:
        """Teil des Stands, der in keinem Topf liegt."""
        return self.nachher.stand_heute - sum((t.stand for t in self.toepfe), NULL)

    def unvollstaendig(self, topf: Topfstand) -> bool:
        return topf_unvollstaendig(self.nicht_zugeordnet, angegeben=topf.angegeben)

    def anzahl(self, *arten: Art) -> int:
        return sum(z.art in arten for z in self.zeilen)

    @property
    def moegliche_dubletten(self) -> int:
        return sum(z.art is Art.NEU and z.gleicht is not None for z in self.zeilen)

    @property
    def offene(self) -> tuple[Planzeile, ...]:
        """Zeilen ohne eindeutigen Topf, zu denen es Vorschläge geben kann."""
        return tuple(z for z in self.zeilen if z.moeglich is not None)

    @property
    def zeitraum(self) -> tuple[date, date]:
        tage = [*(z.tag for z in self.zeilen), *self.fondstage]
        return min(tage), max(tage)


@dataclass(frozen=True, slots=True)
class Gegenseitenplan:
    """Eigene Konten, die nur als Gegenseite vorkommen (Kap. 5.10, E-80)."""

    vorschlaege: tuple[Vorschlag, ...]
    """Auch die, zu denen die Person in dieser Anfrage geantwortet hat."""
    gespeicherte: tuple[Gespeichert, ...]
    """Frühere Umsätze, für die eine Antwort auch gilt."""
    neue: Mapping[int, str]
    """Je Zeile, die als Umschichtung gebucht wird, die Kennung ihrer Gegenseite."""
    wahlen: tuple[Gegenseitenwahl, ...]
    """Antworten der Person, mit den Konten der Datei statt ihrer Nummern."""


@dataclass(frozen=True, slots=True)
class Plan:
    erkennung: Erkennung
    konten: tuple[Kontoplan, ...]
    """Ohne die ausgelassenen."""
    paare: tuple[Paar, ...]
    gegenseiten: Gegenseitenplan
    datei: Auszugsdatei = field(repr=False)
    """Bei einem Geldmarktfonds hängt von früheren Auszügen ab, welche Zeilen Umsätze sind."""
    fonds: Fondslage | None = None

    @property
    def geaendert(self) -> bool:
        """Ob überhaupt etwas gespeichert würde, außer einem bekannten Stand."""
        fonds = self.fonds
        return (
            bool(self.paare)
            or any(k.anzahl(Art.NEU, Art.NACHTRAG, Art.UMZUG) for k in self.konten)
            or (fonds is not None and bool(fonds.zu_merken or fonds.zu_stornieren))
        )


def plane(session: Session, person: Person, bund: Schluesselbund, auszug: Auszug) -> Plan:
    """Raises:
    UnbekanntError, KeinRechtError: wenn die Person ein Konto nicht ändern darf.
    NichtMoeglichError: wenn ein Konto geschlossen ist oder für Stände von Töpfen der Kontostand
        fehlt.
    EingabeUngueltigError: ohne Umsätze, bei zu vielen, oder wenn eine Entscheidung nicht passt.
    """
    lage: Fondslage | None = None
    if auszug.datei.fonds is not None:
        lage = lies_lage(session, person, bund, auszug.datei.fonds)
        auszug = replace(auszug, datei=als_auszug(auszug.datei.fonds, lage.bekannte))
    datei = auszug.datei
    if datei.fonds is not None and not datei.fonds.zeilen and datei.fehler:
        erster = datei.fehler[0]
        msg = f"Keine Zeile der Datei lässt sich einlesen. Zeile {erster.nummer}: {erster.fehler}"
        raise EingabeUngueltigError(msg)
    if not datei.zeilen and (datei.fonds is None or not datei.fonds.zeilen):
        msg = "Die Datei enthält keine Umsätze. Wähle beim Export einen längeren Zeitraum."
        raise EingabeUngueltigError(msg)
    if len(datei.zeilen) > HOECHSTENS_ZEILEN:
        msg = (
            f"Die Datei enthält mehr als {HOECHSTENS_ZEILEN:_} Umsätze. Teile den Zeitraum auf"
            " mehrere Dateien auf."
        ).replace("_", ".")
        raise EingabeUngueltigError(msg)
    ziel = _ziel(session, person, auszug.konto_id)
    bestand = lade_bestand(session, person, bund)
    vorschlag = None if datei.fonds is None else _fondskonto(session, person, bund, bestand, datei)
    erkennung = erkenne(
        session,
        bestand=bestand,
        datei=datei,
        ziel=ziel,
        entscheidungen=auszug.entscheidungen,
        vorschlag=vorschlag,
    )
    planung = _Planung(session, person, bund, auszug, bestand, erkennung, lage)
    return planung.plane()


def _ziel(session: Session, person: Person, konto_id: uuid.UUID | None) -> Bankkonto | None:
    if konto_id is None:
        return None
    ziel = eigenes_konto(session, person, konto_id)
    if ziel.topf:
        msg = "Den Auszug eines Topfs gibt es nicht. Lies die Datei in das Konto darüber ein."
        raise NichtMoeglichError(msg)
    pruefe_offen(ziel)
    return ziel


def _fondskonto(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    bestand: Kontenbestand,
    datei: Auszugsdatei,
) -> uuid.UUID | None:
    """Das einzige schon angelegte Konto, das dieser Geldmarktfonds sein kann: Es heißt so, oder
    eine Antwort zu einem festen Text der Bank nennt es (Kap. 8, E-84)."""
    genannt = {
        a.bankkonto_id
        for kennung, a in lade_antworten(session, person, bund).items()
        if a.bankkonto_id is not None and nennt_geldmarkt(kennung)
    }
    [fonds] = datei.konten
    passende = [
        k.id
        for k in bestand.konten.values()
        if ist_fondskonto(bestand, k, fonds)
        and k.geschlossen_am is None
        and k.id not in bestand.gemerkt.values()
        and (k.id in genannt or "geldmarkt" in bestand.namen.get(k.id, "").casefold())
    ]
    return passende[0] if len(passende) == 1 else None


class _Planung:
    """Hält, was alle Schritte brauchen; ``plane`` geht sie der Reihe nach durch."""

    def __init__(
        self,
        session: Session,
        person: Person,
        bund: Schluesselbund,
        auszug: Auszug,
        bestand: Kontenbestand,
        erkennung: Erkennung,
        lage: Fondslage | None,
    ) -> None:
        self._session = session
        self._person = person
        self._bund = bund
        self._auszug = auszug
        self._datei = auszug.datei
        self._bestand = bestand
        self._erkennung = erkennung
        self._lage = lage
        self._wahlen = tuple(self._mit_konten(w) for w in auszug.gegenseiten)
        self._tage = [t for z in self._datei.zeilen for t in _tage(z)]
        self._gespeichert: dict[uuid.UUID, list[Bestandsumsatz]] = {}

    def plane(self) -> Plan:
        konten = [k for k in self._erkennung.konten if k.ort is not None]
        for konto in konten:
            if isinstance(konto.ort, uuid.UUID):
                pruefe_offen(self._bestand.konten[konto.ort])
        zeilen = {k.nummer: self._zeilen(k) for k in konten}
        if self._datei.mit_vorlage:
            self._erkenne_wieder(konten, zeilen)
        bewegt = {
            z.bestand.id
            for liste in zeilen.values()
            for z in liste
            if z.bestand is not None and _bucht_um(z)
        }
        if self._lage is not None:
            bewegt |= set(self._lage.zu_stornieren)
        plaene = tuple(self._plane_konto(k, zeilen[k.nummer], bewegt) for k in konten)
        self._pruefe_toepfe(plaene)
        plaene = self._mit_topfstaenden(plaene)
        if self._lage is not None:
            # Die Bank bündelt Bewegungen des Giros zu einer Order; Paare wären geraten (E-84).
            keine = Gegenseitenplan((), (), {}, ())
            return Plan(self._erkennung, plaene, (), keine, self._datei, self._lage)
        seiten = self._seiten(plaene)
        paare = tuple(self._paare(plaene, seiten))
        antworten = lade_antworten(self._session, self._person, self._bund)
        geber = hinweisgeber(self._session, self._person, self._bund, self._datei.inhaber)
        funde = dict(self._funde(plaene, paare, geber, antworten))
        # Frühere Antworten gehen vor: Was mit ihnen ein Paar ergibt, ist keine Frage mehr.
        bekannt = {
            kennung: a.bankkonto_id
            for kennung, a in antworten.items()
            if a.antwort != Gegenseitenantwort.FREMD.value
        }
        paare += self._paare_mit_ziel(plaene, seiten, paare, funde, bekannt)
        gegenseiten = self._gegenseitenplan(plaene, paare, funde, geber, antworten, bekannt)
        if self._wahlen:
            paare += self._paare_mit_ziel(plaene, seiten, paare, funde, bekannt | self._ziele())
        return Plan(self._erkennung, plaene, paare, gegenseiten, self._datei)

    def _zeilen(self, konto: Erkannt) -> list[Planzeile]:
        """Alle Zeilen des Kontos als neu, je in ihrem Topf, wenn die Datei ihn nennt."""
        toepfe = {t.kennung: t.ort for t in self._erkennung.toepfe_von(konto)}
        ergebnis: list[Planzeile] = []
        for zeile in self._datei.zeilen:
            if zeile.konto.ohne_topf != konto.kennung:
                continue
            try:
                geprueft_betrag(zeile.angaben.betrag, konto.waehrung)
            except EingabeUngueltigError as fehler:
                msg = f"Umsatz Nr. {zeile.nummer}: {fehler}"
                raise EingabeUngueltigError(msg) from fehler
            topf = None if zeile.konto.topf is None else toepfe[zeile.konto]
            ergebnis.append(Planzeile(zeile, ort=topf or _ort(konto)))
        return ergebnis

    # --- Wiedererkennen -------------------------------------------------------------------------

    def _erkenne_wieder(
        self, konten: Sequence[Erkannt], zeilen: Mapping[int, list[Planzeile]]
    ) -> None:
        """Übernommene Zeilen am Merkmal, sonst Umsätze früherer freier Importe (Kap. 8)."""
        bekannte = self._nach_merkmal()
        gesucht: list[tuple[list[Planzeile], int, Erkannt]] = []
        for konto in konten:
            entschieden = {
                t.ort
                for t in self._erkennung.toepfe_von(konto)
                if t.weg is Weg.PERSON and t.ort is not None
            }
            liste = zeilen[konto.nummer]
            for platz, z in enumerate(liste):
                merkmal = z.zeile.angaben.merkmal or ""
                umsatz = bekannte.get(merkmal)
                if (
                    umsatz is not None
                    and umsatz.stand is Umsatzstand.STORNIERT
                    and self._lage is not None
                    and merkmal in self._lage.wieder_da
                ):
                    continue
                if umsatz is None:
                    gesucht.append((liste, platz, konto))
                elif umsatz.stand is Umsatzstand.STORNIERT:
                    if not self._auszug.nochmal:
                        liste[platz] = replace(z, art=Art.STORNIERT, bestand=umsatz)
                elif (
                    z.ort in entschieden
                    and umsatz.konto_id == konto.ort
                    and umsatz.stand is Umsatzstand.GEBUCHT
                ):
                    # Erst jetzt hat die Person zu diesem Topf etwas entschieden.
                    liste[platz] = replace(z, art=Art.UMZUG, bestand=umsatz, wie_gespeichert=True)
                else:
                    liste[platz] = replace(
                        z,
                        art=Art.BEKANNT,
                        bestand=umsatz,
                        ort=umsatz.konto_id,
                        wie_gespeichert=True,
                    )
        if gesucht:
            self._gleiche_ab(konten, gesucht)

    def _nach_merkmal(self) -> dict[str, Bestandsumsatz]:
        """Umsätze aus derselben Vorlage im Zeitraum der Datei; ein geltender geht vor. Eine
        Korrektur behält den Tag des Beginns."""
        beginne = [z.angaben.begonnen_am for z in self._datei.zeilen if z.angaben.begonnen_am]
        ergebnis: dict[str, Bestandsumsatz] = {}
        if not beginne:
            return ergebnis
        for umsatz in self._session.scalars(
            select(UmsatzZeile)
            .where(
                UmsatzZeile.bankkonto_id.in_(self._bestand.konten.keys()),
                UmsatzZeile.merkmal.is_not(None),
                UmsatzZeile.begonnen_am.between(min(beginne), max(beginne)),
            )
            .order_by(UmsatzZeile.angelegt_am, UmsatzZeile.id)
        ):
            merkmal = lies_texte(self._bund, UMSATZ, umsatz)["merkmal"]
            if not isinstance(merkmal, str):
                continue
            vorhanden = ergebnis.get(merkmal)
            if vorhanden is None or vorhanden.stand is Umsatzstand.STORNIERT:
                ergebnis[merkmal] = _als_bestand(umsatz)
        return ergebnis

    def _gleiche_ab(
        self, konten: Sequence[Erkannt], gesucht: Sequence[tuple[list[Planzeile], int, Erkannt]]
    ) -> None:
        orte = {k.nummer: self._suchorte(k, konten) for k in konten}
        vorrat, umsaetze = self._freie({o for liste in orte.values() for o in liste})
        treffer = gleiche_ab(
            [
                Gesucht(
                    ort=konto.ort,
                    andere_orte=tuple(o for o in orte[konto.nummer] if o != konto.ort),
                    tag=(z := liste[platz].zeile.angaben).buchungstag,
                    beginn=z.begonnen_am or z.buchungstag,
                    betrag=z.betrag,
                    ohne_gebuehr=z.betrag + (z.gebuehr or 0),
                    texte=vergleichbar((z.gegenueber, z.verwendungszweck)),
                )
                for liste, platz, konto in gesucht
            ],
            vorrat,
        )
        for stelle, umsatz_id in treffer.items():
            liste, platz, konto = gesucht[stelle]
            liste[platz] = self._nachtrag(liste[platz], konto, umsaetze[umsatz_id])

    def _suchorte(self, konto: Erkannt, konten: Sequence[Erkannt]) -> tuple[uuid.UUID, ...]:
        """Das Konto selbst, dann die anderen der Datei und das Hauptkonto, alle in derselben
        Währung: Dort kann die Person die ganze Datei schon einmal frei eingelesen haben."""
        kandidaten: list[Ort | None] = [konto.ort, konto.hauptkonto]
        if isinstance(konto.ort, uuid.UUID):
            kandidaten.append(self._bestand.konten[konto.ort].hauptkonto_id)
        kandidaten += [k.ort for k in konten]
        return tuple(
            dict.fromkeys(
                k
                for k in kandidaten
                if isinstance(k, uuid.UUID) and self._bestand.konten[k].waehrung == konto.waehrung
            )
        )

    def _freie(
        self, konten: Collection[uuid.UUID]
    ) -> tuple[list[Freier], dict[uuid.UUID, Bestandsumsatz]]:
        """Umsätze freier Importe ohne Merkmal; gebuchte zuerst.

        Eine mögliche Dublette einer importierten Zeile ist dabei: Zwei gleiche Zeilen der Vorlage
        sind zwei Umsätze. Eine bestätigte ist es nicht, wohl aber eine, die einem von Hand
        erfassten Umsatz gegenübersteht.
        """
        ids = [
            t.id for k in konten for t in (self._bestand.konten[k], *self._bestand.toepfe_von(k))
        ]
        zeilen = self._session.scalars(
            select(UmsatzZeile)
            .where(
                UmsatzZeile.bankkonto_id.in_(ids),
                UmsatzZeile.import_id.is_not(None),
                UmsatzZeile.merkmal.is_(None),
                UmsatzZeile.stand != Umsatzstand.STORNIERT.value,
                UmsatzZeile.buchungstag.between(min(self._tage), max(self._tage)),
            )
            .order_by(UmsatzZeile.angelegt_am, UmsatzZeile.position, UmsatzZeile.id)
        ).all()
        von_hand = set(
            self._session.scalars(
                select(UmsatzZeile.id).where(
                    UmsatzZeile.id.in_([z.gleicht_id for z in zeilen if z.gleicht_id]),
                    UmsatzZeile.import_id.is_(None),
                )
            )
        )
        rang = {
            Umsatzstand.GEBUCHT.value: 0,
            Umsatzstand.MOEGLICHE_DUBLETTE.value: 1,
            Umsatzstand.DUBLETTE.value: 2,
        }
        vorrat: list[Freier] = []
        umsaetze: dict[uuid.UUID, Bestandsumsatz] = {}
        for z in sorted(zeilen, key=lambda z: rang[z.stand]):
            if z.stand == Umsatzstand.DUBLETTE.value and z.gleicht_id not in von_hand:
                continue
            texte = lies_texte(self._bund, UMSATZ, z)
            vorrat.append(
                Freier(
                    id=z.id,
                    ort=self._bestand.uebergeordnet(z.bankkonto_id),
                    tag=z.buchungstag,
                    betrag=z.betrag,
                    texte=vergleichbar(
                        t if isinstance(t, str) else None
                        for t in (texte["gegenueber"], texte["verwendungszweck"])
                    ),
                )
            )
            umsatz = _als_bestand(z)
            if z.gleicht_id in von_hand:  # Bleibt eine Dublette des Umsatzes von Hand.
                umsatz = replace(umsatz, stand=Umsatzstand.DUBLETTE)
            umsaetze[z.id] = umsatz
        return vorrat, umsaetze

    def _nachtrag(self, z: Planzeile, konto: Erkannt, umsatz: Bestandsumsatz) -> Planzeile:
        """Reicht das Merkmal, oder steht der Umsatz am falschen Tag, Betrag oder Konto?"""
        if umsatz.stand is Umsatzstand.DUBLETTE:
            return replace(z, art=Art.NACHTRAG, bestand=umsatz, ort=umsatz.konto_id)
        im_konto = self._bestand.uebergeordnet(umsatz.konto_id) == konto.ort
        # In einen Topf hat ihn die Person selbst gelegt.
        ort = umsatz.konto_id if im_konto and umsatz.konto_id != konto.ort else z.ort
        gleich = (umsatz.konto_id, umsatz.tag, umsatz.betrag) == (ort, z.tag, z.betrag)
        return replace(z, art=Art.NACHTRAG if gleich else Art.UMZUG, bestand=umsatz, ort=ort)

    # --- Ein Konto ------------------------------------------------------------------------------

    def _umsaetze(self, konto_id: uuid.UUID) -> list[Bestandsumsatz]:
        """Alle Umsätze des Kontos und seiner Töpfe, auch solche, die nicht zählen."""
        if konto_id not in self._gespeichert:
            ids = [konto_id, *(t.id for t in self._bestand.toepfe_von(konto_id))]
            self._gespeichert[konto_id] = [
                Bestandsumsatz(i, k, tag, betrag, Umsatzstand(stand), nach_stand, mit_merkmal)
                for i, k, tag, betrag, stand, nach_stand, mit_merkmal in self._session.execute(
                    select(
                        UmsatzZeile.id,
                        UmsatzZeile.bankkonto_id,
                        UmsatzZeile.buchungstag,
                        UmsatzZeile.betrag,
                        UmsatzZeile.stand,
                        UmsatzZeile.nach_stand,
                        UmsatzZeile.merkmal.is_not(None),
                    )
                    .where(UmsatzZeile.bankkonto_id.in_(ids))
                    .order_by(UmsatzZeile.buchungstag, UmsatzZeile.position.desc(), UmsatzZeile.id)
                )
            ]
        return self._gespeichert[konto_id]

    def _plane_konto(
        self, konto: Erkannt, zeilen: list[Planzeile], bewegt: Collection[uuid.UUID]
    ) -> Kontoplan:
        ort = _ort(konto)
        vorhanden = self._bestand.konten[ort] if isinstance(ort, uuid.UUID) else None
        gespeichert = [
            u
            for u in (self._umsaetze(vorhanden.id) if vorhanden else [])
            if u.stand is Umsatzstand.GEBUCHT
        ]
        zeilen = self._mit_dubletten(vorhanden, zeilen)
        salden = self._datei.salden.get(konto.kennung, Dateisalden())
        entscheidung = self._auszug.entscheidungen.get(konto.nummer, KEINE)
        fixpunkt, ersetzt = self._fixpunkt(
            vorhanden, salden, entscheidung, zeilen, gespeichert, konto.waehrung
        )
        # Was außer den neuen Zeilen zählt: das Gespeicherte, umgezogen, wohin der Plan es stellt.
        bleibt = [
            Tagesbetrag(u.tag, u.betrag, u.nach_stand and not ersetzt)
            for u in gespeichert
            if u.id not in bewegt
        ] + [Tagesbetrag(z.tag, z.betrag) for z in zeilen if _bucht_um(z)]
        rechnung = Rechnung(
            fixpunkt, tuple(bleibt), heute() if vorhanden is None else angelegt_tag(vorhanden)
        )
        frage = None
        if (
            vorhanden is not None
            and not ersetzt
            # Eine Vorlage mit Kontostand setzt den bekannten Stand selbst.
            and not (self._datei.mit_vorlage and salden.schlusssaldo is not None)
            and fixpunkt is not None
            and fixpunkt.offen
        ):
            nach_stand = {u.id for u in self._umsaetze(vorhanden.id) if u.nach_stand}
            antwort = entscheidung.im_stand_enthalten
            geordnet, frage = (
                beantworte(rechnung, fixpunkt.tag, tuple(zeilen), salden, antwort, nach_stand)
                if self._lage is None
                else beantworte_fonds(rechnung, fixpunkt.tag, tuple(zeilen), antwort, nach_stand)
            )
            zeilen = list(geordnet)
        anfang, _ = rechnung.mit(zeilen)
        toepfe = self._toepfe(konto, vorhanden)
        zeilen = self._waehle_toepfe(
            konto, zeilen, toepfe, gespeichert, bewegt, anfang.betrag, bekannt=fixpunkt is not None
        )
        vorher = (
            None
            if vorhanden is None
            else Rechnung(
                fixpunkt_von(vorhanden),
                tuple(Tagesbetrag(u.tag, u.betrag, u.nach_stand) for u in gespeichert),
                angelegt_tag(vorhanden),
            ).lagebild(())
        )
        nachher = rechnung.lagebild(zeilen)
        return Kontoplan(
            erkannt=konto,
            ort=ort,
            zeilen=tuple(zeilen),
            salden=salden,
            fixpunkt=fixpunkt,
            neuer_fixpunkt=ersetzt,
            vorher=vorher,
            nachher=nachher,
            toepfe=self._topfstaende(toepfe, zeilen, gespeichert, bewegt),
            frage=frage,
            abweichung=rechnung.vergleiche(zeilen, salden),
            fondstage=(
                ()
                if self._datei.fonds is None
                else tuple(e.tag for e in self._datei.fonds.ereignisse)
            ),
            anfang_fehlt=self._lage is not None and self._lage.anfang_fehlt and fixpunkt is None,
            stand_weicht_ab=(
                self._lage is not None
                and vorher is not None
                and fixpunkt is not None
                and not ersetzt
                and (frage is None or frage.antwort is not Antwort.OFFEN)
                and weicht_ab(vorher, nachher, zeilen, fixpunkt.tag)
            ),
            wiederanlagen_storniert=0 if self._lage is None else len(self._lage.zu_stornieren),
        )

    def _fixpunkt(
        self,
        konto: Bankkonto | None,
        salden: Dateisalden,
        entscheidung: Entscheidung,
        zeilen: Sequence[Planzeile],
        gespeichert: Sequence[Bestandsumsatz],
        waehrung: str,
    ) -> tuple[Fixpunkt | None, bool]:
        """Bekannter Stand nach dem Einlesen und ob er aus der Datei kommt."""
        bisher = None if konto is None else fixpunkt_von(konto)
        if entscheidung.bekannter_stand is not None:
            return self._genannter_stand(entscheidung.bekannter_stand, waehrung), True
        schluss = salden.schlusssaldo
        if schluss is None:
            if entscheidung.stand_uebernehmen:
                msg = "Die Datei nennt keinen Saldo. Lies sie ein, ohne den Stand zu übernehmen."
                raise EingabeUngueltigError(msg)
            return bisher, False
        neu = Fixpunkt(schluss.tag, schluss.betrag, schluss.tag >= heute())
        if konto is None or entscheidung.stand_uebernehmen:
            return neu, True
        if not self._datei.mit_vorlage or (bisher is not None and bisher.tag > neu.tag):
            return bisher, False
        if bisher is not None and bisher.tag == neu.tag:
            # Ein späterer Auszug kann an diesem Tag schon weiter gewesen sein.
            in_datei = {z.bestand.id for z in zeilen if z.bestand is not None}
            fehlt = any(
                u.tag == neu.tag and u.mit_merkmal and u.id not in in_datei for u in gespeichert
            )
            # Beginnt die Datei mitten am Tag, fehlt ihr nur, was davor war, und sie rechnet weiter.
            dazu = [z.betrag for z in zeilen if z.tag == neu.tag and z.zaehlt_neu]
            setzt_fort = bool(dazu) and sum(dazu, bisher.betrag) == neu.betrag
            if fehlt and not setzt_fort:
                return bisher, False
        return neu, True

    def _genannter_stand(self, genannt: GenannterStand, waehrung: str) -> Fixpunkt:
        """Stand, den die Person zu einem Geldmarktfonds nennt; die Datei hat keinen (E-84)."""
        if self._lage is None:
            msg = "Den Kontostand gibst du hier nur bei einem Geldmarktfonds an."
            raise EingabeUngueltigError(msg)
        if genannt.tag > heute():
            raise EingabeUngueltigError(zukunftsmeldung("Der Tag des Stands"))
        geprueft_betrag(genannt.betrag, waehrung)
        return Fixpunkt(genannt.tag, genannt.betrag, genannt.tag >= heute())

    def _mit_dubletten(self, konto: Bankkonto | None, zeilen: list[Planzeile]) -> list[Planzeile]:
        """Neue Zeilen, denen ein Umsatz des Kontos gleicht. Zeilen einer Vorlage unterscheidet ihr
        Merkmal; sie können nur einem von Hand erfassten Umsatz gleichen."""
        stellen = [i for i, z in enumerate(zeilen) if z.art is Art.NEU]
        if not stellen:
            return zeilen
        alle = [zeilen[i].zeile.angaben for i in stellen]
        tage = [a.buchungstag for a in alle]
        gleiche = finde_gleiche(
            [
                dublettenschluessel(a.buchungstag, a.betrag, a.gegen_iban, a.verwendungszweck)
                for a in alle
            ],
            [] if konto is None else self._bekannte(konto, min(tage), max(tage)),
            in_datei=not self._datei.mit_vorlage,
        )
        ergebnis = list(zeilen)
        for stelle, gleicht in zip(stellen, gleiche, strict=True):
            ergebnis[stelle] = replace(
                zeilen[stelle], gleicht=stellen[gleicht] if isinstance(gleicht, int) else gleicht
            )
        return ergebnis

    def _bekannte(self, konto: Bankkonto, von: date, bis: date) -> list[Bekannt]:
        """Umsätze des Kontos samt Töpfen, denen eine Zeile aus dem Zeitraum gleichen kann.

        Eine bestätigte Dublette gehört dazu: Sonst zählte dieselbe Zeile beim nächsten Auszug doch
        noch neben dem Umsatz, den die Person von Hand erfasst hat.
        """
        ids = [konto.id, *(t.id for t in self._bestand.toepfe_von(konto.id))]
        glieder = glieder_von(self._session, ids)
        gegenueber = {
            g.gleicht_id
            for g in glieder.values()
            if g.import_id is not None and g.stand is not Umsatzstand.STORNIERT
        }
        rand = timedelta(days=HOECHSTENS_TAGE)
        frage = select(UmsatzZeile).where(
            UmsatzZeile.bankkonto_id.in_(ids),
            UmsatzZeile.buchungstag.between(von - rand, bis + rand),
        )
        if self._datei.mit_vorlage:
            frage = frage.where(UmsatzZeile.import_id.is_(None), UmsatzZeile.merkmal.is_(None))
        ergebnis: list[Bekannt] = []
        for zeile in self._session.scalars(
            frage.order_by(UmsatzZeile.angelegt_am, UmsatzZeile.position, UmsatzZeile.id)
        ):
            steht_fuer = ursprung(zeile.id, glieder)
            if steht_fuer is None:
                continue
            texte = lies_texte(self._bund, UMSATZ, zeile)
            iban, zweck = (
                t if isinstance(t, str) else None
                for t in (texte["gegen_iban"], texte["verwendungszweck"])
            )
            ergebnis.append(
                Bekannt(
                    id=zeile.id,
                    ursprung=steht_fuer,
                    schluessel=dublettenschluessel(zeile.buchungstag, zeile.betrag, iban, zweck),
                    gebucht=zeile.stand == Umsatzstand.GEBUCHT.value,
                    importiert=zeile.import_id is not None,
                    gegenueber=zeile.id in gegenueber,
                )
            )
        return ergebnis

    # --- Töpfe ----------------------------------------------------------------------------------

    def _toepfe(self, konto: Erkannt, vorhanden: Bankkonto | None) -> dict[Ort, str]:
        """Vorhandene Töpfe des Kontos und neue der Datei, je mit Namen."""
        ergebnis: dict[Ort, str] = {}
        if vorhanden is not None:
            for t in self._bestand.toepfe_von(vorhanden.id):
                if t.geschlossen_am is None:
                    ergebnis[t.id] = self._bestand.namen.get(t.id, "Nicht lesbar")
        for t in self._erkennung.toepfe_von(konto):
            if t.neu and t.wahl is Wahl.NEU and t.ort is not None:
                ergebnis[t.ort] = t.name
        return ergebnis

    def _waehle_toepfe(
        self,
        konto: Erkannt,
        zeilen: list[Planzeile],
        toepfe: Mapping[Ort, str],
        gespeichert: Sequence[Bestandsumsatz],
        bewegt: Collection[uuid.UUID],
        anfang: Decimal,
        *,
        bekannt: bool,
    ) -> list[Planzeile]:
        """Zeilen eines Topfs, den die Datei nicht nennt (Kap. 5.10, Nummern 12 und 13)."""
        ort = _ort(konto)
        ergebnis = [self._nach_wunsch(z, konto, toepfe) for z in zeilen]
        offen = {
            i
            for i, z in enumerate(ergebnis)
            if z.zeile.topf_offen
            and z.zeile.nummer not in self._auszug.zeilen_in
            and z.ort == ort
            and z.gleicht is None
            and z.art not in (Art.BEKANNT, Art.STORNIERT)
            and _zaehlt(z)
        }
        if not offen or not toepfe:
            return ergebnis
        in_datei = {z.bestand.id for z in ergebnis if z.bestand is not None}
        andere = [u for u in gespeichert if u.id not in in_datei and u.id not in bewegt]
        feste = self._feste_toepfe(ergebnis, andere, offen)
        anfaenge = dict.fromkeys(toepfe, NULL) | {
            t: anfang_des_topfs(self._topffixpunkt(t), feste.get(t, [])) for t in toepfe
        }
        spaetester = max(
            (f.tag for t in toepfe if (f := self._topffixpunkt(t)) is not None), default=date.min
        )
        luecke = any(self._datei.luecken)
        wahl = waehle_toepfe(
            _bewegungen(ergebnis, andere, offen, ort, spaetester),
            anfaenge=anfaenge,
            ohne_topf=(anfang - sum(anfaenge.values(), NULL)) if bekannt and not luecke else None,
        )
        for i in offen:
            z = ergebnis[i]
            topf = wahl[i].topf
            if topf is not None and topf in toepfe:
                ergebnis[i] = self._in_topf(z, topf)
            else:  # Ein geschlossener Topf kommt infrage, aber nicht als Vorschlag.
                moeglich = tuple(t for t in wahl[i].moeglich if t in toepfe)
                ergebnis[i] = replace(z, moeglich=moeglich)
        return ergebnis

    def _topffixpunkt(self, topf: Ort) -> Fixpunkt | None:
        return fixpunkt_von(self._bestand.konten[topf]) if isinstance(topf, uuid.UUID) else None

    def _feste_toepfe(
        self,
        zeilen: Sequence[Planzeile],
        andere: Sequence[Bestandsumsatz],
        offen: Collection[int],
    ) -> dict[Ort, list[Tagesbetrag]]:
        """Was je Topf schon feststeht."""
        ergebnis: dict[Ort, list[Tagesbetrag]] = defaultdict(list)
        for u in andere:
            ergebnis[u.konto_id].append(Tagesbetrag(u.tag, u.betrag))
        for i, z in enumerate(zeilen):
            if i not in offen and _zaehlt(z):
                ergebnis[z.ort].append(Tagesbetrag(z.tag, z.betrag))
        return ergebnis

    def _nach_wunsch(self, z: Planzeile, konto: Erkannt, toepfe: Mapping[Ort, str]) -> Planzeile:
        """Topf, den die Person für diese Zeile gewählt hat."""
        if z.zeile.nummer not in self._auszug.zeilen_in or not z.zeile.topf_offen:
            return z
        gewaehlt = self._auszug.zeilen_in[z.zeile.nummer]
        if gewaehlt is None or z.art in (Art.BEKANNT, Art.STORNIERT):
            return z
        topf: Ort | None = gewaehlt if isinstance(gewaehlt, uuid.UUID) else None
        if isinstance(gewaehlt, int):
            topf = next(
                (t.ort for t in self._erkennung.toepfe_von(konto) if t.nummer == gewaehlt), None
            )
        if topf is None or topf not in toepfe:
            msg = f"Zeile {z.zeile.nummer}: Wähle einen Topf dieses Kontos."
            raise EingabeUngueltigError(msg)
        return self._in_topf(z, topf)

    def _in_topf(self, z: Planzeile, topf: Ort) -> Planzeile:
        """Ein Umsatz, der nur das Merkmal bekäme, zieht damit um."""
        if z.art is Art.NACHTRAG and z.bestand is not None and z.bestand.konto_id != topf:
            if z.bestand.stand is Umsatzstand.DUBLETTE:
                return z
            return replace(z, art=Art.UMZUG, ort=topf)
        return replace(z, ort=topf)

    def _topfstaende(
        self,
        toepfe: Mapping[Ort, str],
        zeilen: Sequence[Planzeile],
        gespeichert: Sequence[Bestandsumsatz],
        bewegt: Collection[uuid.UUID],
    ) -> tuple[Topfstand, ...]:
        umgebucht = {*bewegt} | {z.bestand.id for z in zeilen if z.bestand and _bucht_um(z)}
        je_topf: dict[Ort, list[Tagesbetrag]] = defaultdict(list)
        for u in gespeichert:
            if u.id not in umgebucht:
                je_topf[u.konto_id].append(Tagesbetrag(u.tag, u.betrag))
        for z in zeilen:
            if z.zaehlt_neu or _bucht_um(z):
                je_topf[z.ort].append(Tagesbetrag(z.tag, z.betrag))
        return tuple(
            Topfstand(
                topf,
                name,
                anfang_des_topfs(self._topffixpunkt(topf), je_topf[topf])
                + sum((u.betrag for u in je_topf[topf]), NULL),
                angegeben=self._topffixpunkt(topf) is not None,
            )
            for topf, name in toepfe.items()
        )

    def _mit_topfstaenden(self, plaene: Sequence[Kontoplan]) -> tuple[Kontoplan, ...]:
        """Stände, die die Person zu dieser Datei angibt (Kap. 5.10, Nummer 9). Sie gelten nach dem
        letzten Umsatz und ändern nicht, welchem Topf eine Zeile zugeordnet wird."""
        nummern = {t.nummer: t.ort for t in self._erkennung.toepfe}
        je_topf: dict[Ort, Decimal] = {}
        for genannt, stand in self._auszug.topfstaende.items():
            ort = nummern.get(genannt) if isinstance(genannt, int) else genannt
            plan = next((p for p in plaene if any(t.ort == ort for t in p.toepfe)), None)
            if ort is None or plan is None:
                msg = "Ein angegebener Stand gehört zu keinem Topf dieser Datei."
                raise EingabeUngueltigError(msg)
            if plan.fixpunkt is None:
                raise NichtMoeglichError(OHNE_KONTOSTAND)
            je_topf[ort] = geprueft_betrag(stand, plan.erkannt.waehrung)
        return tuple(
            replace(
                plan,
                toepfe=tuple(
                    replace(t, stand=je_topf[t.ort], angegeben=True, ohne_angabe=t.stand)
                    if t.ort in je_topf
                    else t
                    for t in plan.toepfe
                ),
            )
            for plan in plaene
        )

    def _pruefe_toepfe(self, plaene: Sequence[Kontoplan]) -> None:
        for plan in plaene:
            for z in plan.zeilen:
                if (
                    z.art in (Art.NEU, Art.UMZUG)
                    and isinstance(z.ort, uuid.UUID)
                    and self._bestand.konten[z.ort].geschlossen_am is not None
                ):
                    msg = (
                        f"Zeile {z.zeile.nummer} gehört zu einem geschlossenen Topf. Öffne ihn"
                        " zuerst wieder oder lass ihn in der Vorschau aus."
                    )
                    raise NichtMoeglichError(msg)

    # --- Umbuchungen ----------------------------------------------------------------------------

    def _seiten(self, plaene: Sequence[Kontoplan]) -> list[Seite]:
        """Zeilen der Datei, die danach zählen und weder Kategorie noch Zuordnung haben."""
        gespeicherte = [
            z.bestand.id for p in plaene for z in p.zeilen if z.bestand is not None and _zaehlt(z)
        ]
        frei = set(
            self._session.scalars(
                select(UmsatzZeile.id).where(UmsatzZeile.id.in_(gespeicherte), ohne_kategorie())
            )
        ) | {
            z.bestand.id  # Eine mögliche Dublette wird erst mit dem Einlesen gebucht.
            for p in plaene
            for z in p.zeilen
            if z.bestand is not None and z.bestand.stand is Umsatzstand.MOEGLICHE_DUBLETTE
        }
        return [
            Seite(
                platz=z.zeile.nummer,
                konto=plan.ort,
                waehrung=plan.erkannt.waehrung,
                tag=z.tag,
                betrag=z.betrag,
                neu=z.art is not Art.BEKANNT,
                gegen_iban=iban_normiert(z.zeile.angaben.gegen_iban),
                beginn=z.zeile.beginn,
                text=z.zeile.angaben.gegenueber,
                gebuehr=z.zeile.angaben.gebuehr or NULL,
            )
            for plan in plaene
            for z in plan.zeilen
            if _zaehlt(z) and (z.bestand is None or z.bestand.id in frei)
        ]

    def _mit_gebuehr(self) -> bool:
        """Ob ein Umtausch mit Gebühr möglich ist: Sie braucht eine Kategorie."""
        if not self._bestand.konten:  # Mit dem ersten Konto kommen die Kategorien.
            return True
        kategorie = gebuehrenkategorie(self._session, person=self._person, bund=self._bund)
        return kategorie is not None

    def _paare(self, plaene: Sequence[Kontoplan], seiten: Sequence[Seite]) -> Iterable[Paar]:
        yield from umbuchung.in_der_datei(seiten, mit_gebuehr=self._mit_gebuehr())
        ibans: dict[Ort, str] = {**self._bestand.ibans}
        for k in self._erkennung.konten:
            if isinstance(k.ort, Neu) and k.kennung.iban is not None:
                ibans[k.ort] = k.kennung.iban
        if ibans and not self._datei.mit_vorlage:
            in_datei = {z.bestand.id for p in plaene for z in p.zeilen if z.bestand is not None}
            yield from umbuchung.ueber_iban([*seiten, *self._gegenseiten(in_datei, seiten)], ibans)

    def _gegenseiten(
        self, in_datei: Collection[uuid.UUID], seiten: Sequence[Seite]
    ) -> Iterable[Seite]:
        """Freie gespeicherte Umsätze aller Konten der Person rund um den Zeitraum der Datei."""
        rand = timedelta(days=umbuchung.HOECHSTENS_TAGE)
        betraege = {(s.waehrung, -s.betrag) for s in seiten}
        for z in self._session.scalars(
            select(UmsatzZeile).where(
                UmsatzZeile.bankkonto_id.in_(self._bestand.konten.keys()),
                UmsatzZeile.buchungstag.between(min(self._tage) - rand, max(self._tage) + rand),
                ohne_kategorie(),
            )
        ):
            waehrung = self._bestand.konten[z.bankkonto_id].waehrung
            if z.id in in_datei or (waehrung, z.betrag) not in betraege:
                continue
            iban = lies_texte(self._bund, UMSATZ, z)["gegen_iban"]
            yield Seite(
                platz=z.id,
                konto=self._bestand.uebergeordnet(z.bankkonto_id),
                waehrung=waehrung,
                tag=z.buchungstag,
                betrag=z.betrag,
                neu=False,
                gegen_iban=iban if isinstance(iban, str) else None,
            )

    # --- Eigene Konten als Gegenseite -----------------------------------------------------------

    def _mit_konten(self, wahl: Gegenseitenwahl) -> Gegenseitenwahl:
        """Raises:
        EingabeUngueltigError: wenn die Antwort ein Konto nennt, das ausgelassen wird.
        """

        def ort(genannt: Ort | None) -> Ort | None:
            if not isinstance(genannt, Neu):
                return genannt
            gefunden = next(
                (k.ort for k in self._erkennung.konten if k.nummer == genannt.nummer), None
            )
            if gefunden is None:
                msg = (
                    "Ein Vorschlag nennt ein Konto, das du auslässt. Wähle dafür ein anderes oder"
                    " lies das Konto mit ein."
                )
                raise EingabeUngueltigError(msg)
            return gefunden

        return replace(wahl, konto=ort(wahl.konto), hauptkonto=ort(wahl.hauptkonto))

    def _ziele(self) -> dict[str, Ort | None]:
        """Konto je Kennung nach den Antworten dieser Anfrage; ``None``: ohne Ziel, oder es entsteht
        erst mit dem Einlesen."""
        gegeben = [a for a in self._wahlen if a.antwort is not Gegenseitenantwort.FREMD]
        ziele = {a.kennung: a.konto for a in gegeben}
        return ziele | {a.kennung: ziele.get(a.wie) for a in gegeben if a.wie is not None}

    def _funde(
        self,
        plaene: Sequence[Kontoplan],
        paare: Sequence[Paar],
        geber: Hinweisgeber,
        antworten: Mapping[str, Gegenseite],
    ) -> Iterable[tuple[int, Fund]]:
        """Zeilen der Datei mit einem Hinweis nach ihrer Nummer, deren andere Seite nicht auch in
        der Datei steht."""
        verbunden = {s.platz for p in paare for s in (p.abgang, p.zugang)}
        dateiformat = self._datei.format
        vorlagen_je_konto = self._bestand.vorlagen_je_konto()
        for plan in plaene:
            vorlagen = (
                (dateiformat,)
                if self._datei.mit_vorlage
                else herkunft_aus(None, dateiformat.value, vorlagen_je_konto.get(plan.ort, ()))
                if isinstance(plan.ort, uuid.UUID)
                else ()
            )
            for z in plan.zeilen:
                if not _zaehlt(z) or z.zeile.nummer in verbunden:
                    continue
                angaben, waehrung = z.zeile.angaben, plan.erkannt.waehrung
                hinweis = geber.finde(
                    angaben.gegenueber,
                    angaben.verwendungszweck,
                    angaben.gegen_iban,
                    waehrung,
                    vorlagen,
                    plan.erkannt.art,
                )
                if hinweis is not None:
                    hinweis = mit_frueherer_antwort(hinweis, plan.ort, antworten)
                    yield (
                        z.zeile.nummer,
                        Fund(hinweis, plan.ort, waehrung, z.tag, z.betrag, z.zeile.beginn),
                    )

    def _gegenseitenplan(
        self,
        plaene: Sequence[Kontoplan],
        paare: Sequence[Paar],
        funde: Mapping[int, Fund],
        geber: Hinweisgeber,
        antworten: Mapping[str, Gegenseite],
        bekannt: Mapping[str, Ort | None],
    ) -> Gegenseitenplan:
        """Vorschläge zu Umsätzen der Datei, und was eine Antwort gleich einordnet (Kap. 5.10,
        Nummern 18, 19 und 24)."""
        ibans = {*self._bestand.ibans.values()} | {
            k.kennung.iban for k in self._erkennung.konten if k.kennung.iban is not None
        }
        verbunden = {s.platz for p in paare for s in (p.abgang, p.zugang)}
        fragen = {
            f.hinweis.kennung
            for nummer, f in funde.items()
            if nummer not in verbunden and ist_frage(f.hinweis, antworten, ibans)
        }
        # Nur wenn etwas zu fragen ist, müssen die Texte früherer Umsätze gelesen werden.
        gespeicherte = (
            suche(self._session, self._bund, self._bestand, geber, antworten) if fragen else []
        )
        zeilen = {z.zeile.nummer: z for p in plaene for z in p.zeilen}
        # Was schon gebucht ist, steht unter ``gespeicherte``.
        neue = {nummer: f for nummer, f in funde.items() if _wird_gebucht(zeilen[nummer])}
        bleiben = {
            id(f) for f in ohne_andere_seite([*neue.values(), *(g.fund for g in gespeicherte)])
        }
        offen = {
            nummer: f
            for nummer, f in neue.items()
            if nummer not in verbunden and id(f) in bleiben and f.hinweis.kennung in fragen
        }
        gespeicherte = [
            g
            for g in gespeicherte
            if not g.eingeordnet
            and g.umsatz_id not in verbunden
            and id(g.fund) in bleiben
            and g.fund.hinweis.kennung in fragen
        ]
        in_datei = {z.bestand.id for z in zeilen.values() if z.bestand is not None}
        gefragt = {f.hinweis.kennung for f in offen.values()} | {
            g.fund.hinweis.kennung for g in gespeicherte if g.umsatz_id in in_datei
        }
        gespeicherte = [g for g in gespeicherte if g.fund.hinweis.kennung in gefragt]
        ziele = self._ziele()
        return Gegenseitenplan(
            vorschlaege=fasse_zusammen(
                [*offen.values(), *(g.fund for g in gespeicherte)],
                self._oberstes,
                partial(passende_konten, self._bestand, antworten),
            ),
            gespeicherte=tuple(gespeicherte),
            neue={
                nummer: f.hinweis.kennung
                for nummer, f in neue.items()
                if (f.hinweis.kennung in bekannt and bekannt[f.hinweis.kennung] != f.konto)
                or (nummer in offen and ziele.get(f.hinweis.kennung, f.konto) != f.konto)
            },
            wahlen=self._wahlen,
        )

    def _oberstes(self, ort: Ort) -> Ort:
        """Hauptkonto, unter dem ein neues Konto neben diesem stünde."""
        if isinstance(ort, uuid.UUID):
            return self._bestand.konten[ort].hauptkonto_id or ort
        erkannt = next(k for k in self._erkennung.konten if k.ort == ort)
        return erkannt.hauptkonto or ort

    def _paare_mit_ziel(
        self,
        plaene: Sequence[Kontoplan],
        seiten: Sequence[Seite],
        paare: Sequence[Paar],
        funde: Mapping[int, Fund],
        ziele: Mapping[str, Ort | None],
    ) -> tuple[Paar, ...]:
        """Umschichtungen, deren andere Seite jetzt da ist (Kap. 5.10, Nummer 23)."""
        if not any(ziele.values()):
            return ()
        verbunden = {s.platz for p in paare for s in (p.abgang, p.zugang)}
        mit_hinweis = {
            z.zeile.nummer: ziele.get(funde[z.zeile.nummer].hinweis.kennung)
            for p in plaene
            for z in p.zeilen
            if z.zeile.nummer in funde and _wird_gebucht(z)
        }
        eigene = [
            replace(s, ziel=mit_hinweis[s.platz])
            if isinstance(s.platz, int) and s.platz in mit_hinweis
            else s
            for s in seiten
            if s.platz not in verbunden
        ]
        # Was die Datei bewegt oder schon als Zeile dabei ist, zählt nicht noch einmal.
        nummern = {s.platz for s in seiten}
        dabei = {
            z.bestand.id
            for p in plaene
            for z in p.zeilen
            if z.bestand is not None and (_bucht_um(z) or z.zeile.nummer in nummern)
        } | verbunden
        orte = {p.ort for p in plaene} | {s.ziel for s in eigene}
        rand = timedelta(days=umbuchung.HOECHSTENS_TAGE)
        gespeicherte = seiten_an(
            self._session,
            self._bund,
            self._bestand,
            {o for o in orte if isinstance(o, uuid.UUID)},
            (min(self._tage) - rand, max(self._tage) + rand),
            neu=False,
        )
        return tuple(
            paare_mit_ziel(
                self._session,
                self._person,
                [*eigene, *(s for s in gespeicherte if s.platz not in dabei)],
                mit_gebuehr=self._mit_gebuehr(),
            )
        )


def _ort(konto: Erkannt) -> Ort:
    if konto.ort is None:  # Ausgelassene Konten plant niemand.
        raise AssertionError
    return konto.ort


def _tage(zeile: Dateizeile) -> tuple[date, date]:
    return zeile.tag, zeile.angaben.begonnen_am or zeile.tag


def _als_bestand(z: UmsatzZeile) -> Bestandsumsatz:
    return Bestandsumsatz(
        z.id, z.bankkonto_id, z.buchungstag, z.betrag, Umsatzstand(z.stand), z.nach_stand
    )


def _bucht_um(z: Planzeile) -> bool:
    """Ein gespeicherter Umsatz zählt danach anders als vorher: anderswo, anders oder jetzt erst."""
    return z.art is Art.UMZUG or (
        z.art is Art.NACHTRAG
        and z.bestand is not None
        and z.bestand.stand is Umsatzstand.MOEGLICHE_DUBLETTE
    )


def _wird_gebucht(z: Planzeile) -> bool:
    """Ob das Einlesen aus der Zeile einen Umsatz macht, der vorher nicht zählte."""
    return z.bestand is None or z.bestand.stand is Umsatzstand.MOEGLICHE_DUBLETTE


def _zaehlt(z: Planzeile) -> bool:
    """Ob die Zeile nach dem Einlesen zum Stand zählt."""
    if z.art is Art.NEU:
        return z.gleicht is None
    if z.art is Art.BEKANNT:
        return z.bestand is not None and z.bestand.stand is Umsatzstand.GEBUCHT
    return z.art is not Art.STORNIERT and (
        z.bestand is not None and z.bestand.stand is not Umsatzstand.DUBLETTE
    )


def _bewegungen(
    zeilen: Sequence[Planzeile],
    andere: Sequence[Bestandsumsatz],
    offen: Collection[int],
    ort: Ort,
    fester_tag: date,
) -> Iterable[Bewegung[Ort]]:
    """Umsätze des Kontos samt Töpfen in zeitlicher Reihenfolge. Was nicht in der Datei steht,
    kommt am letzten Tag nach ihren Zeilen, sonst davor."""
    letzter = max(z.tag for z in zeilen)
    naechste = 0

    def bisher(u: Bestandsumsatz) -> Bewegung[Ort]:
        return Bewegung(u.betrag, None if u.konto_id == ort else u.konto_id)

    for i, z in enumerate(zeilen):
        while naechste < len(andere) and (
            andere[naechste].tag < z.tag or andere[naechste].tag == z.tag != letzter
        ):
            yield bisher(andere[naechste])
            naechste += 1
        if not _zaehlt(z):
            continue
        yield Bewegung(
            z.betrag,
            None if z.ort == ort else z.ort,
            offen=i if i in offen else None,
            stand_vorher=z.zeile.stand_vorher,
            nur_vorschlag=z.tag <= fester_tag,
        )
    yield from (bisher(u) for u in andere[naechste:])


def glieder_von(session: Session, konto_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Glied]:
    """Stand und Verweis aller Umsätze eines Kontos und seiner Töpfe."""
    return {
        umsatz_id: Glied(Umsatzstand(stand), gleicht_id, import_id)
        for umsatz_id, stand, gleicht_id, import_id in session.execute(
            select(
                UmsatzZeile.id, UmsatzZeile.stand, UmsatzZeile.gleicht_id, UmsatzZeile.import_id
            ).where(UmsatzZeile.bankkonto_id.in_(konto_ids))
        )
    }


def offene_frage(plan: Plan) -> date | None:
    """Tag, für den die Antwort der Person noch fehlt (Kap. 5.8, Nummer 6)."""
    return next(
        (
            k.frage.tag
            for k in plan.konten
            if k.frage is not None and k.frage.antwort is Antwort.OFFEN
        ),
        None,
    )
