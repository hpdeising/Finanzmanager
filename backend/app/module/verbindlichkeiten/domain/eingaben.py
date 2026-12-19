# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eingaben der Berechnung von Zinsen und Anrechnung (Fachkonzept Kap. 4.5, 5.1 bis 5.3).

Die Berechnung arbeitet auf diesen Werten, nicht auf der Datenbank: Zinsen und Anrechnung
werden bei jeder Abfrage neu berechnet (E-21). Stornierte Zahlungen gibt der Aufrufer nicht mit.
"""

import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Final, NoReturn

from app.kern.geld import speicherbar
from app.kern.stammdaten import LAENDER
from app.module.verbindlichkeiten.domain.begriffe import (
    Anrechnungsregel,
    Bestandteilart,
    Bestreitensumfang,
    Ereignistyp,
    Erlassumfang,
    Gruppe,
    Schriftrichtung,
    Tageszaehlung,
    Teilerlass,
    Teilung,
    Vergleichspartei,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.domain.fehler import EingabeUngueltigError

TEXT_LAENGE: Final = 300
"""Höchstlänge einer einzeiligen Textangabe; so lang darf auch ein Feld eines Schreibens sein."""

_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class Zinsregel:
    """Berechnungsvorschrift für die Zinsen eines Bestandteils (Kap. 4.5, 5.2).

    ``ab`` ist der genannte Tag des Zinsbeginns, ``bis`` der letzte verzinste Tag; ohne ``bis``
    gilt die Regel bis zur nächsten Zinsregel oder bis zum Stichtag. Eine Zinsregel ``keine``
    beginnt eine Pause ohne Verzinsung; ohne ``ab`` gilt sie von Anfang an.
    """

    typ: Zinsregeltyp
    ab: date | None = None
    bis: date | None = None
    aufschlag: Decimal | None = None
    satz: Decimal | None = None

    def __post_init__(self) -> None:
        if self.typ.verzinslich and self.ab is None:
            _fehler("Eine verzinsliche Zinsregel braucht ab.")
        if self.typ is Zinsregeltyp.KEINE and self.bis is not None:
            _fehler("Eine Zinsregel keine endet mit der nächsten Zinsregel, nicht mit bis.")
        if self.ab is not None and self.bis is not None and self.bis < self.ab:
            _fehler("bis liegt vor ab.")
        if (self.aufschlag is not None) != (self.typ is Zinsregeltyp.BASISZINS_PLUS):
            _fehler("Einen Aufschlag hat genau die Zinsregel basiszins_plus.")
        if (self.satz is not None) != (self.typ is Zinsregeltyp.FEST):
            _fehler("Einen festen Satz hat genau die Zinsregel fest.")


@dataclass(frozen=True, slots=True, init=False)
class Bestandteil:
    """Teil der Forderung mit eigener Rechtslogik (Kap. 3, 4.5).

    ``kennung`` benennt den Bestandteil in Rechenweg und Anrechnung. ``entstanden_am`` ordnet
    Bestandteile derselben Gruppe für die Anrechnung (älteste Position zuerst, Kap. 5.3).
    ``faellig_am`` und ``kenntnis_am`` (Kenntnis des Gläubigers, sonst mit der Fälligkeit
    gegeben) bestimmen den Beginn der Verjährung einer nicht titulierten Forderung (Kap. 5.5).
    """

    kennung: str
    art: Bestandteilart
    betrag: Decimal
    zinsregeln: tuple[Zinsregel, ...] = ()
    entstanden_am: date | None = None
    faellig_am: date | None = None
    kenntnis_am: date | None = None

    def __init__(
        self,
        kennung: str,
        art: Bestandteilart,
        betrag: Decimal,
        zinsregeln: Iterable[Zinsregel] = (),
        entstanden_am: date | None = None,
        *,
        faellig_am: date | None = None,
        kenntnis_am: date | None = None,
    ) -> None:
        regeln = tuple(sorted(zinsregeln, key=lambda r: r.ab or date.min))
        object.__setattr__(self, "kennung", kennung)
        object.__setattr__(self, "art", art)
        object.__setattr__(self, "betrag", betrag)
        object.__setattr__(self, "zinsregeln", regeln)
        object.__setattr__(self, "entstanden_am", entstanden_am)
        object.__setattr__(self, "faellig_am", faellig_am)
        object.__setattr__(self, "kenntnis_am", kenntnis_am)
        self._pruefe()

    def _pruefe(self) -> None:
        if not self.kennung:
            _fehler("Ein Bestandteil braucht eine Kennung.")
        if self.betrag <= 0:
            _fehler("Der Betrag eines Bestandteils muss positiv sein.")
        if self.art is Bestandteilart.ZINSEN and any(r.typ.verzinslich for r in self.zinsregeln):
            _fehler("Zinsen sind nie verzinslich (§ 289 S. 1 BGB).")
        if not self.art.verzinslich and any(r.typ.verzinslich for r in self.zinsregeln):
            # Bis zur Aufteilung ist die Zusammensetzung unbekannt (E-65).
            _fehler(
                "Eine nicht aufgeteilte Nebenforderung trägt bis zur Aufteilung keine Zinsen, "
                "weil ihre Zusammensetzung unbekannt ist."
            )
        for vorige, naechste in zip(self.zinsregeln, self.zinsregeln[1:], strict=False):
            beginn_vorige = vorige.ab or date.min
            beginn_naechste = naechste.ab or date.min
            if beginn_naechste <= beginn_vorige:
                _fehler("Zwei Zinsregeln eines Bestandteils beginnen am selben Tag.")
            if vorige.bis is not None and vorige.bis >= beginn_naechste:
                _fehler("Zinsregeln eines Bestandteils überlappen sich.")


@dataclass(frozen=True, slots=True)
class Zahlung:
    """Nicht stornierte Zahlung mit ihrer Wertstellung (Kap. 5.3, E-26)."""

    datum: date
    betrag: Decimal

    def __post_init__(self) -> None:
        if self.betrag <= 0:
            _fehler("Der Betrag einer Zahlung muss positiv sein.")


P27: Final = Teilerlass.NACH_ANRECHNUNGSREGEL
"""Modulparameter zu P-27 mit der Voreinstellung aus dem Fachkonzept (Kap. 5.2, E-58)."""


@dataclass(frozen=True, slots=True)
class Erlass:
    """Erlass als Eingabe der Berechnung (Kap. 5.2, E-58).

    Bei ``umfang = rest`` die ganze Restschuld am ``datum``, bei ``betrag`` der genannte
    ``betrag``. ``bestandteile`` nennt optional die Kennungen der Bestandteile, auf die ein
    Teilerlass verteilt wird (P-27); bei ``rest`` gibt es sie nicht, weil danach jeder Bestandteil
    0,00 € ist.
    """

    datum: date
    umfang: Erlassumfang
    betrag: Decimal | None = None
    bestandteile: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _pruefe_erlass(self.umfang, self.betrag, self.bestandteile)


def erlasse_aus(ereignisse: Iterable["Ereignis"]) -> tuple[Erlass, ...]:
    """Die Erlasse unter den ``ereignisse`` als Eingaben der Berechnung (Kap. 5.2, E-58).

    Ein Ereignis ``erlass`` hat immer Datum und Umfang; das prüft ``Ereignis``.
    """
    return tuple(
        Erlass(e.datum, e.umfang, e.betrag, e.bestandteile)
        for e in ereignisse
        if e.typ is Ereignistyp.ERLASS
        and e.datum is not None
        and isinstance(e.umfang, Erlassumfang)
    )


def _pruefe_erlass(
    umfang: Erlassumfang | None, betrag: Decimal | None, bestandteile: tuple[str, ...]
) -> None:
    """Angaben eines Erlasses (Kap. 4.5, E-58, P-27)."""
    if umfang is None:
        _fehler("Beim Erlass fehlt der Umfang: der ganze Rest oder ein Betrag.")
    if umfang is Erlassumfang.BETRAG and betrag is None:
        _fehler("Beim Erlass eines Betrags fehlt der Betrag.")
    if umfang is Erlassumfang.REST and betrag is not None:
        _fehler("Beim Erlass des ganzen Rests gibt es keinen Betrag.")
    if umfang is Erlassumfang.REST and bestandteile:
        _fehler("Beim Erlass des ganzen Rests gibt es keine Auswahl von Bestandteilen.")
    if len(set(bestandteile)) != len(bestandteile):
        _fehler("Ein Bestandteil steht beim Erlass doppelt.")
    if any(not kennung for kennung in bestandteile):
        _fehler("Ein Bestandteil des Erlasses hat keine Kennung.")
    if betrag is not None:
        if betrag <= 0:
            _fehler("Der erlassene Betrag muss positiv sein.")
        try:
            speicherbar(betrag)
        except (TypeError, ValueError):
            _fehler("Der erlassene Betrag hat höchstens vier Nachkommastellen.")


@dataclass(frozen=True, slots=True)
class Aktenparameter:
    """Rechenvorgaben einer Akte; die Voreinstellungen sind die des Fachkonzepts (Kap. 5.1).

    ``reihenfolge`` gilt nur bei ``anrechnung = individuell``: die Gruppen in der Reihenfolge,
    die die Vereinbarung mit dem Gläubiger festlegt.
    """

    anrechnung: Anrechnungsregel = Anrechnungsregel.BGB_367
    tageszaehlung: Tageszaehlung = Tageszaehlung.ACT_365
    zinsbeginn: Zinsbeginn = Zinsbeginn.GENANNTER_TAG
    zahltag: Zahltag = Zahltag.ALTER_BETRAG
    teilung: Teilung = Teilung.KALENDER
    teilungstage: frozenset[date] = field(default_factory=frozenset[date])
    reihenfolge: tuple[Gruppe, ...] | None = None

    def __post_init__(self) -> None:
        if self.anrechnung is Anrechnungsregel.INDIVIDUELL:
            if self.reihenfolge is None or sorted(set(self.reihenfolge)) != sorted(
                self.reihenfolge
            ):
                _fehler("Individuelle Anrechnung braucht jede Gruppe genau einmal.")
            if set(GRUPPEN_PFLICHT) - set(self.reihenfolge):
                _fehler("Individuelle Anrechnung braucht jede Gruppe genau einmal.")
        elif self.reihenfolge is not None:
            _fehler("Eine eigene Reihenfolge gibt es nur bei individueller Anrechnung.")

    @property
    def gruppenfolge(self) -> tuple[Gruppe, ...]:
        """Reihenfolge der Gruppen bei der Anrechnung (Kap. 5.3).

        ``bgb_367``: Kosten, Zinsen, Hauptforderung (§ 367 Abs. 1 BGB). ``bgb_497``: Kosten der
        Rechtsverfolgung, Hauptforderung, Zinsen (§ 497 Abs. 3 BGB). ``individuell``: laut
        Vereinbarung.
        """
        if self.anrechnung is Anrechnungsregel.BGB_367:
            return (Gruppe.KOSTEN, Gruppe.ZINSEN, Gruppe.HAUPTFORDERUNG)
        if self.anrechnung is Anrechnungsregel.BGB_497:
            return (Gruppe.KOSTEN, Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN)
        if self.reihenfolge is None:  # durch __post_init__ ausgeschlossen
            _fehler("Individuelle Anrechnung braucht eine Reihenfolge.")
        return self.reihenfolge

    @property
    def anrechnungsfolge(self) -> tuple[Gruppe, ...]:
        """``gruppenfolge`` mit der nicht aufgeteilten Nebenforderung (E-65).

        Sie steht bei ``bgb_367`` an der Stelle von Kosten und Zinsen vor ihnen, also zuerst
        (§ 367 Abs. 1 BGB; Entscheidung vom 19.12.2026). Bei ``individuell`` steht sie dort, wo
        der Nutzer sie einreiht, sonst ebenfalls zuerst. Bei ``bgb_497`` gibt es sie nicht
        (``pruefe_regel``).
        """
        folge = self.gruppenfolge
        if Gruppe.NEBENFORDERUNG in folge:
            return folge
        return (Gruppe.NEBENFORDERUNG, *folge)


GRUPPEN_PFLICHT: Final = (Gruppe.KOSTEN, Gruppe.ZINSEN, Gruppe.HAUPTFORDERUNG)
"""Gruppen, die eine individuelle Reihenfolge immer nennt; die nicht aufgeteilte Nebenforderung
(E-65) darf sie zusätzlich einreihen."""


def pruefe_regel(parameter: Aktenparameter, bestandteile: Iterable[Bestandteil]) -> None:
    """Solange eine Akte eine nicht aufgeteilte Nebenforderung hat, ist ``bgb_497`` nicht
    wählbar (E-65): § 497 Abs. 3 BGB trennt Kosten, Hauptforderung und Zinsen, die Summe
    trennt sie nicht.

    Raises:
        EingabeUngueltigError: bei ``bgb_497`` mit nicht aufgeteilter Nebenforderung.
    """
    if parameter.anrechnung is Anrechnungsregel.BGB_497 and any(
        b.art is Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT for b in bestandteile
    ):
        _fehler(
            "Mit einer nicht aufgeteilten Nebenforderung ist die Anrechnung nach § 497 Abs. 3 BGB"
            " nicht wählbar. Teile die Nebenforderung zuerst auf."
        )


def _fehler(meldung: str) -> NoReturn:
    raise EingabeUngueltigError(meldung)


# Ereignisse, die sich auf einen Titel der Akte beziehen können: Zustellung, Rechtskraft und
# Errichtung (Kap. 4.5, 5.5, E-59).
TITEL_EREIGNISSE: Final = frozenset(
    {
        Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
        Ereignistyp.ZUSTELLUNG_URTEIL,
        Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
        Ereignistyp.RECHTSKRAFT,
        Ereignistyp.ERRICHTUNG_TITEL,
    }
)

# Die Ereignisse der Übernahme mit Stand (Kap. 4.5, 6, E-65); alle mit Datum.
UEBERNAHME_EREIGNISSE: Final = frozenset(
    {
        Ereignistyp.STAND_UEBERNOMMEN,
        Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT,
        Ereignistyp.ERLEDIGT_UEBERNOMMEN,
        Ereignistyp.NEBENFORDERUNG_AUFGETEILT,
    }
)

# Die Ereignisse des außergerichtlichen Vergleichs (Kap. 4.5, 6, E-58).
VERGLEICHSEREIGNISSE: Final = frozenset(
    {
        Ereignistyp.VERGLEICH_ANGEBOTEN,
        Ereignistyp.VERGLEICH_VEREINBART,
        Ereignistyp.VERGLEICH_GESCHEITERT,
    }
)


@dataclass(frozen=True, slots=True)
class Ereignis:
    """Datiertes, rechtlich relevantes Geschehen (Kap. 3, 4.5); Fristen folgen daraus (Kap. 5.4).

    ``datum`` kann fehlen, etwa wenn bei einer Zustellung das Datum unbekannt ist; dann gibt es
    keine Frist, sondern eine Warnung. ``versaeumnisurteil`` unterscheidet bei
    ``zustellung_urteil`` das Versäumnisurteil vom streitigen Urteil, ``bekanntgabe_am`` nennt
    bei ``eintragungsanordnung`` den Tag der Bekanntgabe. ``gericht_land`` ist das Land des
    Gerichts, bei dem die Handlung vorzunehmen ist; nach ihm richten sich die Feiertage (Kap. 5.4).
    ``zurueckgegeben`` markiert eine Zahlung, die per Rücklastschrift zurückgegeben wurde (P-17).
    ``rate`` ist bei ``ratenplan_vereinbart`` der optionale Betrag der vereinbarten Rate; er dient
    der Zuordnung importierter Zahlungen (Kap. 8, Entscheidung vom 29.11.2026).
    ``dr_aktenzeichen`` und ``gerichtsvollzieher`` sind bei ``eintragungsanordnung`` optionale
    Angaben, mit denen V-04 vorbelegt wird (Kap. 4.5, 9, Entscheidung vom 08.12.2026).
    ``vertreter_id`` ist bei ``vertreterwechsel`` der Vertreter ab ``datum``; ``None`` heißt
    dort „kein Vertreter“, der Gläubiger schreibt selbst (E-59). ``titel_id`` nennt bei
    Zustellung, Rechtskraft und Errichtung optional den Titel der Akte, auf den sich das Ereignis
    bezieht (``TITEL_EREIGNISSE``, E-59). ``uhrzeit`` ist optional, ohne Zeitzone, so wie
    eingegeben, auf die Minute genau; sie ordnet Ereignisse eines Tages in der Chronik und wirkt
    auf nichts sonst (Kap. 4.5, E-57). ``richtung`` und ``art`` gibt es nur bei
    ``schriftverkehr``; dessen Pflichtangaben und Text prüft ``Schriftverkehr``. ``umfang`` ist
    bei ``forderung_bestritten`` der Umfang des Bestreitens, ``bestritten_betrag`` bei
    ``teilweise`` optional der bestrittene Betrag; beides ist Angabe, keine Rechengröße (E-57).
    Ein Bestreiten aus der Zeit vor E-57 hat keinen Umfang.

    Der außergerichtliche Vergleich (E-58): ``vergleich_angeboten`` nennt, wer anbietet
    (``von``), den ``betrag`` und optional ``gueltig_bis``; ``vergleich_vereinbart`` den
    ``betrag``, ``zahlbar_bis`` und optional die ``rate``; ``vergleich_gescheitert`` hat keine
    Angaben. Alle drei brauchen ein Datum, weil nur Ereignisse mit Datum für die Merkmale zählen
    (Kap. 6). Die Angaben wirken auf keine Berechnung.

    Der Erlass (E-58): ``erlass`` hat ein Datum und den ``umfang`` ``rest`` oder ``betrag``, bei
    ``betrag`` den ``betrag`` und optional die Kennungen der ``bestandteile`` (P-27). Er wirkt in
    der Berechnung wie eine Zahlung (Kap. 5.2), ist aber keine.
    """

    typ: Ereignistyp
    datum: date | None
    versaeumnisurteil: bool = False
    bekanntgabe_am: date | None = None
    gericht_land: str | None = None
    zurueckgegeben: bool = False
    rate: Decimal | None = None
    dr_aktenzeichen: str | None = None
    gerichtsvollzieher: str | None = None
    vertreter_id: uuid.UUID | None = None
    titel_id: uuid.UUID | None = None
    uhrzeit: time | None = None
    richtung: Schriftrichtung | None = None
    art: str | None = None
    umfang: Bestreitensumfang | Erlassumfang | None = None
    bestritten_betrag: Decimal | None = None
    von: Vergleichspartei | None = None
    betrag: Decimal | None = None
    gueltig_bis: date | None = None
    zahlbar_bis: date | None = None
    bestandteile: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.uhrzeit is not None and (
            self.uhrzeit.tzinfo is not None
            or self.uhrzeit.second != 0
            or self.uhrzeit.microsecond != 0
        ):
            _fehler("Die Uhrzeit hat Stunden und Minuten, ohne Sekunden und ohne Zeitzone.")
        schrift = self.typ is Ereignistyp.SCHRIFTVERKEHR
        if self.richtung is not None and not schrift:
            _fehler("richtung gibt es nur bei schriftverkehr.")
        if self.art is not None:
            if not schrift:
                _fehler("art gibt es nur bei schriftverkehr.")
            _pruefe_angabe(self.art, "art")
        if self.typ is Ereignistyp.VERTRETERWECHSEL and self.datum is None:
            _fehler("Ein Vertreterwechsel braucht ein Datum.")
        if (
            self.typ in (Ereignistyp.AKTE_RUHT, Ereignistyp.AKTE_WIEDER_AUFGENOMMEN)
            and self.datum is None
        ):
            # Ohne Datum zählte das Ereignis für das Merkmal ``ruhend`` nie (Kap. 6, E-57).
            _fehler("Ruhen und Wiederaufnahme brauchen ein Datum.")
        if self.vertreter_id is not None and self.typ is not Ereignistyp.VERTRETERWECHSEL:
            _fehler("vertreter gibt es nur bei vertreterwechsel.")
        if self.titel_id is not None and self.typ not in TITEL_EREIGNISSE:
            _fehler("titel gibt es nur bei Zustellung, Rechtskraft oder Errichtung eines Titels.")
        anordnung = self.typ is Ereignistyp.EINTRAGUNGSANORDNUNG
        for name, wert in (
            ("dr_aktenzeichen", self.dr_aktenzeichen),
            ("gerichtsvollzieher", self.gerichtsvollzieher),
        ):
            if wert is not None:
                if not anordnung:
                    _fehler(f"{name} gibt es nur bei eintragungsanordnung.")
                _pruefe_angabe(wert, name)
        self._pruefe_vergleich()
        if self.rate is not None:
            if self.typ not in (Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.VERGLEICH_VEREINBART):
                _fehler("rate gibt es nur bei ratenplan_vereinbart und vergleich_vereinbart.")
            if self.rate <= 0:
                _fehler("Die Rate muss positiv sein.")
            try:
                speicherbar(self.rate)
            except (TypeError, ValueError):
                _fehler("Die Rate hat höchstens vier Nachkommastellen.")
        if self.umfang is not None:
            if self.typ is Ereignistyp.FORDERUNG_BESTRITTEN:
                if not isinstance(self.umfang, Bestreitensumfang):
                    _fehler("Ein Bestreiten hat den Umfang ganz oder teilweise.")
            elif self.typ is not Ereignistyp.ERLASS:
                _fehler("umfang gibt es nur bei forderung_bestritten und erlass.")
        if self.bestritten_betrag is not None:
            if self.umfang is not Bestreitensumfang.TEILWEISE:
                _fehler("bestritten_betrag gibt es nur bei umfang teilweise.")
            if self.bestritten_betrag <= 0:
                _fehler("Der bestrittene Betrag muss positiv sein.")
            try:
                speicherbar(self.bestritten_betrag)
            except (TypeError, ValueError):
                _fehler("Der bestrittene Betrag hat höchstens vier Nachkommastellen.")
        if self.zurueckgegeben and self.typ is not Ereignistyp.ZAHLUNG:
            _fehler("zurueckgegeben gibt es nur bei zahlung.")
        if self.gericht_land is not None and self.gericht_land not in LAENDER:
            _fehler("Unbekanntes Land des Gerichts.")
        if self.versaeumnisurteil and self.typ is not Ereignistyp.ZUSTELLUNG_URTEIL:
            _fehler("versaeumnisurteil gibt es nur bei zustellung_urteil.")
        if self.bekanntgabe_am is not None and self.typ is not Ereignistyp.EINTRAGUNGSANORDNUNG:
            _fehler("bekanntgabe_am gibt es nur bei eintragungsanordnung.")

    def _pruefe_erlass(self) -> None:
        """Angaben des Erlasses (Kap. 4.5, E-58, P-27)."""
        if self.typ in UEBERNAHME_EREIGNISSE and self.datum is None:
            # Ohne Datum gäbe es keine Reihenfolge von Merkmal und Ende (Kap. 6, E-65).
            _fehler("Ereignisse der Übernahme mit Stand brauchen ein Datum.")
        if self.typ is Ereignistyp.NEBENFORDERUNG_AUFGETEILT:
            if len(self.bestandteile) != 1 or not self.bestandteile[0]:
                _fehler("Eine Aufteilung nennt genau eine nicht aufgeteilte Nebenforderung.")
            return
        if self.typ is not Ereignistyp.ERLASS:
            if self.bestandteile:
                _fehler("bestandteile gibt es nur bei erlass.")
            return
        if self.datum is None:
            # Ohne Tag wirkt ein Erlass auf keine Berechnung (Kap. 5.2).
            _fehler("Ein Erlass braucht ein Datum.")
        if self.umfang is not None and not isinstance(self.umfang, Erlassumfang):
            _fehler("Ein Erlass hat den Umfang rest oder betrag.")
        _pruefe_erlass(self.umfang, self.betrag, self.bestandteile)

    def _pruefe_vergleich(self) -> None:
        """Angaben des außergerichtlichen Vergleichs (Kap. 4.5, E-58)."""
        angeboten = self.typ is Ereignistyp.VERGLEICH_ANGEBOTEN
        vereinbart = self.typ is Ereignistyp.VERGLEICH_VEREINBART
        if self.typ is Ereignistyp.ERLASS:
            self._pruefe_erlass()
            for name, wert in (
                ("von", self.von),
                ("gueltig_bis", self.gueltig_bis),
                ("zahlbar_bis", self.zahlbar_bis),
            ):
                if wert is not None:
                    _fehler(f"{name} gibt es nur beim Vergleich.")
            return
        self._pruefe_erlass()
        if self.typ in VERGLEICHSEREIGNISSE and self.datum is None:
            _fehler("Ein Ereignis zum Vergleich braucht ein Datum.")
        if self.von is not None and not angeboten:
            _fehler("von gibt es nur bei vergleich_angeboten.")
        if self.gueltig_bis is not None and not angeboten:
            _fehler("gueltig_bis gibt es nur bei vergleich_angeboten.")
        if self.zahlbar_bis is not None and not vereinbart:
            _fehler("zahlbar_bis gibt es nur bei vergleich_vereinbart.")
        if self.betrag is not None and not (angeboten or vereinbart):
            _fehler("betrag gibt es nur bei vergleich_angeboten, vergleich_vereinbart und erlass.")
        if angeboten and self.von is None:
            _fehler("Beim Vergleichsangebot fehlt, wer es macht: Gläubiger oder Schuldner.")
        if (angeboten or vereinbart) and self.betrag is None:
            _fehler("Beim Vergleich fehlt der Betrag.")
        if vereinbart and self.zahlbar_bis is None:
            _fehler("Beim vereinbarten Vergleich fehlt, bis wann er zu zahlen ist.")
        if self.betrag is not None:
            if self.betrag <= 0:
                _fehler("Der Betrag des Vergleichs muss positiv sein.")
            try:
                speicherbar(self.betrag)
            except (TypeError, ValueError):
                _fehler("Der Betrag des Vergleichs hat höchstens vier Nachkommastellen.")


def vertreter_am(ereignisse: Sequence[Ereignis], tag: date) -> uuid.UUID | None:
    """Der Vertreter der Akte am ``tag``; ``None``: kein Vertreter, der Gläubiger schreibt selbst.

    Es gilt das letzte Ereignis ``vertreterwechsel`` bis einschließlich ``tag`` (Kap. 4.5,
    E-59). ``ereignisse`` steht in der Reihenfolge der Akte: nach Datum, an einem Tag nach
    Erfassung; so gilt von zwei Wechseln am selben Tag der später erfasste.
    """
    vertreter: uuid.UUID | None = None
    for ereignis in ereignisse:
        if (
            ereignis.typ is Ereignistyp.VERTRETERWECHSEL
            and ereignis.datum is not None
            and ereignis.datum <= tag
        ):
            vertreter = ereignis.vertreter_id
    return vertreter


def _pruefe_angabe(wert: str, name: str) -> None:
    """Einzeilige Textangabe: nicht leer, ohne Steuerzeichen und Leerzeichen am Rand, nicht zu
    lang. Die Meldung nennt nur das Feld, nie den Wert (CLAUDE.md, Sicherheit)."""
    if not wert.strip():
        _fehler(f"{name} ist leer.")
    if _STEUERZEICHEN.search(wert):
        _fehler(f"{name}: Steuerzeichen und Zeilenumbrüche sind nicht erlaubt.")
    if wert != wert.strip():
        _fehler(f"{name}: Leerzeichen am Anfang oder Ende.")
    if len(wert) > TEXT_LAENGE:
        _fehler(f"{name}: höchstens {TEXT_LAENGE} Zeichen.")
