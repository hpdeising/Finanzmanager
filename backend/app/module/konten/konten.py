# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten anlegen, ändern und lesen (Fachkonzept Kap. 4.2, 4.5, 5.10, 11.1; E-68,
E-78).

Rechte: Ein Konto sieht nur, wer es anlegt, in jeder Betriebsart. Ist es „Für alle im Haushalt
sichtbar“, lesen die anderen mit; ändern darf weiter nur der Eigentümer. Konten einer entfernten
Person sieht niemand (E-54). Was die Person nicht sieht, gibt es für sie nicht.

Der Stand eines Kontos ist der Saldo seines Kontos im Buchungskern (Kap. 4.1). Fester Punkt ist
der Stand, den die Person angibt; den Anfangsbestand rechnet ``stand`` daraus (Kap. 5.8, E-76).
"""

import re
import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.kern.geld import EURO, betrag_in, ist_waehrung, speicherbar
from app.kern.import_ import iban_normiert
from app.kern.ledger import salden, saldo
from app.kern.sicherheit import Benutzer, Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.kern.wechselkurse import Umrechnung, lade_kursbuch
from app.kern.zeit import datum_text, heute, zukunftsmeldung
from app.module.konten.buchung import lege_ledgerkonto_an
from app.module.konten.db import (
    BANKKONTO,
    NAME_LAENGE,
    Bankkonto,
    Gegenseite,
    Kontotyp,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import (
    EingabeUngueltigError,
    KeinRechtError,
    NichtMoeglichError,
    UnbekanntError,
)
from app.module.konten.kategorien import lege_grundausstattung_an, sperre_eigene_konten
from app.module.konten.stand import (
    Fixpunkt,
    gruppe_von,
    setze_fixpunkt,
    topf_unvollstaendig,
    ziehe_anfang_nach,
)

_IBAN: Final = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")


def geprueft_betrag(wert: Decimal, waehrung: str = EURO) -> Decimal:
    """Betrag mit den Nachkommastellen seiner Währung (Kap. 5.9, Nummer 1); nie gerundet.

    Raises:
        EingabeUngueltigError: sonst; die Meldung nennt den Wert nicht.
    """
    try:
        speicherbar(wert)
    except (TypeError, ValueError):
        msg = "Der Betrag ist zu groß oder hat zu viele Nachkommastellen."
        if waehrung == EURO:
            msg += " Gib ihn auf den Cent genau an."
        raise EingabeUngueltigError(msg) from None
    try:
        return betrag_in(wert, waehrung)
    except ValueError as fehler:
        msg = (
            "Der Betrag hat mehr als zwei Nachkommastellen. Gib ihn auf den Cent genau an."
            if waehrung == EURO
            else str(fehler)
        )
        raise EingabeUngueltigError(msg) from None


def gepruefte_iban(iban: str | None) -> str | None:
    """IBAN ohne Leerzeichen, mit geprüften Prüfziffern (ISO 13616); leer ergibt keine.

    Raises:
        EingabeUngueltigError: wenn Aufbau oder Prüfziffern nicht stimmen.
    """
    normiert = iban_normiert(iban)
    if normiert is None:
        return None
    if _IBAN.fullmatch(normiert) is not None:
        ziffern = "".join(str(int(z, 36)) for z in normiert[4:] + normiert[:4])
        if int(ziffern) % 97 == 1:
            return normiert
    msg = "Die IBAN stimmt nicht. Prüfe die Ziffern."
    raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Kontoangaben:
    """Was die Person an einem Konto angibt (E-68).

    ``bekannter_stand`` gilt am Ende des Tages ``bekannt_am``; ohne beide kennt die Person ihn
    nicht (E-76). Bei einer Kreditkarte ist ein offener Betrag negativ. ``waehrung`` wählt sie beim
    Anlegen, ohne Angabe Euro; danach steht sie fest (E-77).

    Raises:
        EingabeUngueltigError: bei einer ungültigen Angabe.
    """

    art: Kontotyp
    name: str = field(repr=False)
    bekannter_stand: Decimal | None = field(default=None, repr=False)
    bekannt_am: date | None = None
    bank: str | None = field(default=None, repr=False)
    iban: str | None = field(default=None, repr=False)
    sichtbar: bool = False
    geschlossen_am: date | None = None
    waehrung: str | None = None
    hauptkonto_id: uuid.UUID | None = None
    topf: bool = False
    """Die Bank zählt sein Geld im Stand des Kontos ``hauptkonto_id`` mit (Kap. 5.10)."""

    def __post_init__(self) -> None:
        name = " ".join(self.name.split())
        if not name:
            msg = "Der Name fehlt. Gib dem Konto einen."
            raise EingabeUngueltigError(msg)
        object.__setattr__(self, "name", name)
        bank = " ".join((self.bank or "").split()) or None
        object.__setattr__(self, "bank", bank)
        if len(name) > NAME_LAENGE or len(bank or "") > NAME_LAENGE:
            msg = f"Name oder Bank ist zu lang. Kürze auf höchstens {NAME_LAENGE} Zeichen."
            raise EingabeUngueltigError(msg)
        object.__setattr__(self, "iban", gepruefte_iban(self.iban))
        if (self.bekannter_stand is None) != (self.bekannt_am is None):
            msg = "Gib zum Kontostand auch den Tag an, für den er gilt, oder lass beides leer."
            raise EingabeUngueltigError(msg)
        if self.topf and (self.hauptkonto_id is None or self.iban is not None):
            msg = "Ein Topf gehört zu einem Konto und hat keine eigene IBAN."
            raise EingabeUngueltigError(msg)
        if self.waehrung is not None and not ist_waehrung(self.waehrung):
            msg = "Diese Währung kennt das Programm nicht. Wähle eine aus der Liste."
            raise EingabeUngueltigError(msg)
        for tag, name in ((self.bekannt_am, "Stand vom"), (self.geschlossen_am, "Geschlossen am")):
            if tag is not None and tag > heute():
                raise EingabeUngueltigError(zukunftsmeldung(f"Der Tag bei „{name}“"))


@dataclass(frozen=True, slots=True)
class Fluss:
    """Was in einer Währung auf das vermutete Konto ging und von ihm kam, beide positiv."""

    waehrung: str
    hinein: Decimal = field(repr=False)
    heraus: Decimal = field(repr=False)


def fluesse(betraege: Iterable[tuple[str, Decimal]]) -> tuple[Fluss, ...]:
    """Je Währung, was hinein- und herausging; Beträge aus Sicht des eigenen Kontos."""
    summen: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for waehrung, betrag in betraege:
        summen[waehrung][betrag > 0] += abs(betrag)
    return tuple(Fluss(w, hinein, heraus) for w, (hinein, heraus) in sorted(summen.items()))


@dataclass(frozen=True, slots=True)
class Gruppensumme:
    """Stand eines Kontos mit allen Unterkonten und Töpfen; bei verschiedenen Währungen in Euro."""

    betrag: Decimal
    waehrung: str
    umgerechnet: bool = False
    unvollstaendig: bool = False
    """Für mindestens eines fehlt der Wechselkurs."""
    ohne_stand: int = 0
    """So viele Konten zählen nicht mit, weil ihr Stand noch nicht bekannt ist (E-80)."""


@dataclass(frozen=True, slots=True)
class Kontodaten:
    """Ein Konto, wie die Person es sieht, mit seinem Stand am Stichtag."""

    id: uuid.UUID
    art: Kontotyp
    waehrung: str
    name: str | None
    bank: str | None
    iban: str | None
    nicht_lesbar: bool
    bekannter_stand: Decimal | None
    bekannt_am: date | None
    bekannt_offen: bool
    """An diesem Tag konnten nach der Angabe noch Umsätze folgen (Kap. 5.8, Nummer 6)."""
    anfangsbestand: Decimal
    anfang_am: date
    sichtbar: bool
    geschlossen_am: date | None
    eigen: bool
    stand: Decimal
    umrechnung: Umrechnung | None
    """Stand in Euro; ``None`` bei einem Konto in Euro und ohne Wechselkurs (Kap. 5.9)."""
    moegliche_dubletten: int
    letzter_umsatz_am: date | None
    hauptkonto_id: uuid.UUID | None = None
    topf: bool = False
    stand_mit_toepfen: Decimal | None = None
    """Kontostand der Bank bei einem Konto mit Töpfen; ``stand`` ist dann „noch nicht
    zugeordnet“."""
    umrechnung_mit_toepfen: Umrechnung | None = None
    """``stand_mit_toepfen`` in Euro: die Summe der einzeln gerundeten Beträge, damit alle Summen
    in Euro zusammenpassen."""
    stand_unklar: bool = False
    """Dem Topf fehlen Entnahmen, deren Topf die Bank nicht nennt; ``stand`` ist dann nur, was
    seine Umsätze ergeben (Kap. 5.10, Nummer 8)."""
    summe: Gruppensumme | None = None
    """Nur an einem Konto, unter dem andere stehen."""
    stand_fehlt: bool = False
    """„Stand noch nicht bekannt“: Es kam bisher nur als Gegenseite vor (Kap. 5.10, Nummer 21)."""
    umschichtungen: tuple[Fluss, ...] = ()
    """Was dann hinein- und herausging; nur für den Eigentümer."""

    @property
    def stand_in_euro(self) -> Decimal | None:
        """``None``, wenn der Wechselkurs fehlt."""
        if self.waehrung == EURO or not self.stand:
            return self.stand
        return None if self.umrechnung is None else self.umrechnung.betrag

    @property
    def kontostand_in_euro(self) -> Decimal | None:
        """Kontostand der Bank samt Töpfen; ``None``, wenn der Wechselkurs fehlt."""
        if self.stand_mit_toepfen is None:
            return self.stand_in_euro
        if self.umrechnung_mit_toepfen is not None:
            return self.umrechnung_mit_toepfen.betrag
        ohne_kurs = self.waehrung != EURO and self.stand_mit_toepfen
        return None if ohne_kurs else self.stand_mit_toepfen


def konto_sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Bankkonto``: Die Person sieht es (Kap. 11.1, E-68)."""
    return and_(
        Bankkonto.haushalt_id == person.haushalt_id,
        or_(
            Bankkonto.eigentuemer_id == person.benutzer_id,
            and_(
                Bankkonto.sichtbar.is_(True),
                exists().where(
                    Benutzer.id == Bankkonto.eigentuemer_id, Benutzer.deaktiviert_am.is_(None)
                ),
            ),
        ),
    )


def sichtbares_konto(session: Session, person: Person, konto_id: uuid.UUID) -> Bankkonto:
    """Raises:
    UnbekanntError: wenn es das Konto nicht gibt oder die Person es nicht sieht.
    """
    konto = session.scalars(
        select(Bankkonto).where(Bankkonto.id == konto_id, konto_sichtbar(person))
    ).one_or_none()
    if konto is None:
        raise UnbekanntError(str(konto_id))
    return konto


def fremde_waehrungen(session: Session, person: Person, stichtag: date) -> dict[str, date]:
    """Je fremder Währung der sichtbaren Konten der Tag des ältesten Umsatzes, sonst der
    Stichtag."""
    return {
        waehrung: tag or stichtag
        for waehrung, tag in session.execute(
            select(Bankkonto.waehrung, func.min(UmsatzZeile.buchungstag))
            .outerjoin(
                UmsatzZeile,
                and_(
                    UmsatzZeile.bankkonto_id == Bankkonto.id,
                    UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
                ),
            )
            .where(konto_sichtbar(person), Bankkonto.waehrung != EURO)
            .group_by(Bankkonto.waehrung)
        )
    }


def eigenes_konto(session: Session, person: Person, konto_id: uuid.UUID) -> Bankkonto:
    """Eigenes Konto zum Ändern, bis zum Ende der Transaktion gesperrt.

    Die Sperre hält gleichzeitige Importe und Änderungen am selben Konto auseinander.

    Raises:
        UnbekanntError: wenn die Person es nicht sieht.
        KeinRechtError: wenn es ihr nicht gehört.
    """
    konto = sichtbares_konto(session, person, konto_id)
    if konto.eigentuemer_id != person.benutzer_id:
        msg = "Ändern darf nur, wer das Konto angelegt hat. Bitte diese Person darum."
        raise KeinRechtError(msg)
    session.refresh(konto, with_for_update=True)
    return konto


def lege_bankkonto_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Kontoangaben
) -> uuid.UUID:
    """Konto mit seinem bekannten Stand anlegen; es gehört der Person. Liefert die ID.

    Mit dem ersten Konto bekommt sie die Grundausstattung an Kategorien. Ein Topf beginnt mit null
    (Kap. 5.10, Nummer 7).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Hauptkonto nicht ändern darf.
        NichtMoeglichError: siehe ``_pruefe_hauptkonto``.
        EingabeUngueltigError: bei einer Angabe, die ein Topf nicht hat.
    """
    hauptkonto = None
    if angaben.hauptkonto_id is not None:
        hauptkonto = eigenes_konto(session, person, angaben.hauptkonto_id)
        _pruefe_hauptkonto(hauptkonto, topf=angaben.topf)
    art, waehrung = angaben.art, angaben.waehrung or EURO
    if angaben.topf and hauptkonto is not None:
        if angaben.waehrung not in (None, hauptkonto.waehrung):
            msg = "Ein Topf hat die Währung seines Kontos."
            raise EingabeUngueltigError(msg)
        art, waehrung = _topfart(hauptkonto), hauptkonto.waehrung
    konto = Bankkonto(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte, deshalb vor dem Speichern
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        hauptkonto_id=angaben.hauptkonto_id,
        topf=angaben.topf,
        art=art.value,
        sichtbar=angaben.sichtbar if hauptkonto is None else hauptkonto.sichtbar,
        konto_id=lege_ledgerkonto_an(session, person.haushalt_id, art, waehrung),
        anfangsbestand=Decimal(0),
        anfang_am=heute(),
    )
    set_committed_value(konto, "waehrung", waehrung)  # sonst erst nach dem Speichern gelesen
    _setze_texte(konto, bund, angaben)
    session.add(konto)
    session.flush()
    _setze_stand(session, konto, angaben)
    lege_grundausstattung_an(session, person=person, bund=bund)
    return konto.id


OHNE_KONTOSTAND: Final = "Der Kontostand der Bank ist nicht bekannt. Trage ihn zuerst am Konto ein."
OHNE_TOEPFE: Final = (Kontotyp.KREDITKARTE.value, Kontotyp.GELDMARKTFONDS.value)


def _topfart(konto: Bankkonto) -> Kontotyp:
    art = Kontotyp(konto.art)
    return Kontotyp.SPAREN if art is Kontotyp.GIRO else art


def _pruefe_hauptkonto(hauptkonto: Bankkonto, *, topf: bool) -> None:
    """Raises:
    NichtMoeglichError: wenn darunter kein solches Konto stehen kann (Kap. 5.10, Nummern 1
        und 2) oder es geschlossen ist.
    """
    if hauptkonto.topf:
        msg = "Unter einem Topf kann kein weiteres Konto stehen."
    elif topf and hauptkonto.art == Kontotyp.KREDITKARTE:
        msg = "Eine Kreditkarte hat keine Töpfe."
    elif topf and hauptkonto.art == Kontotyp.GELDMARKTFONDS:
        msg = "Ein Geldmarktfonds hat keine Töpfe."
    elif not topf and hauptkonto.hauptkonto_id is not None:
        msg = "Dieses Konto ist selbst ein Unterkonto. Wähle sein Hauptkonto."
    elif hauptkonto.geschlossen_am is not None:
        msg = "Das Hauptkonto ist geschlossen. Öffne es zuerst wieder."
    else:
        return
    raise NichtMoeglichError(msg)


def aendere_bankkonto(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    konto_id: uuid.UUID,
    angaben: Kontoangaben,
) -> None:
    """Alle Angaben eines eigenen Kontos ersetzen. Ein anderer bekannter Stand verschiebt den
    Anfangsbestand (Kap. 5.8).

    An einem Topf lassen sich nur Name und Schließen ändern, alles andere folgt seinem Konto. Ein
    Unterkonto ist sichtbar, wenn das Hauptkonto es ist (Kap. 5.10, Nummer 3).

    Raises:
        UnbekanntError, KeinRechtError: siehe ``eigenes_konto``.
        NichtMoeglichError: wenn aus einer Kreditkarte ein anderes Konto würde oder umgekehrt,
            bei einer anderen Währung, wenn schon Umsätze nach dem Schließen liegen oder das
            Hauptkonto nicht passt.
    """
    sperre_eigene_konten(session, person)
    konto = eigenes_konto(session, person, konto_id)
    if angaben.waehrung not in (None, konto.waehrung):
        msg = "Die Währung eines Kontos steht fest. Lege für eine andere Währung ein neues an."
        raise NichtMoeglichError(msg)
    if angaben.topf != konto.topf or (konto.topf and angaben.hauptkonto_id != konto.hauptkonto_id):
        msg = "Ein Topf bleibt ein Topf seines Kontos. Lege für etwas anderes ein neues Konto an."
        raise NichtMoeglichError(msg)
    if not konto.topf and (konto.art == Kontotyp.KREDITKARTE) != (
        angaben.art is Kontotyp.KREDITKARTE
    ):
        msg = "Eine Kreditkarte bleibt eine Kreditkarte. Lege für ein anderes Konto ein neues an."
        raise NichtMoeglichError(msg)
    gruppe = gruppe_von(session, konto)
    if (
        angaben.art is Kontotyp.GELDMARKTFONDS
        and konto.art != Kontotyp.GELDMARKTFONDS
        and not konto.topf
        and gruppe.toepfe
    ):
        msg = "Ein Geldmarktfonds hat keine Töpfe. Lege für ihn ein neues Konto an."
        raise NichtMoeglichError(msg)
    betroffen = (konto,) if konto.topf else gruppe.alle
    _pruefe_schluss(session, betroffen, angaben.geschlossen_am)
    if konto.topf:
        _pruefe_topfschluss(session, gruppe.konto, konto, angaben.geschlossen_am)
    else:
        _setze_hauptkonto(session, person, konto, angaben)
        konto.art = angaben.art.value
    _setze_texte(konto, bund, angaben)
    session.flush()
    _setze_stand(session, konto, angaben)


def _pruefe_schluss(session: Session, konten: Sequence[Bankkonto], schluss: date | None) -> None:
    letzter = session.scalar(
        select(func.max(UmsatzZeile.buchungstag)).where(
            UmsatzZeile.bankkonto_id.in_([k.id for k in konten]),
            UmsatzZeile.stand != Umsatzstand.STORNIERT.value,
        )
    )
    if schluss is not None and letzter is not None and letzter > schluss:
        msg = (
            f"Der letzte Umsatz ist vom {datum_text(letzter)}. Schließe das Konto zu diesem Tag"
            " oder später."
        )
        raise NichtMoeglichError(msg)


def _pruefe_topfschluss(
    session: Session, uebergeordnet: Bankkonto, topf: Bankkonto, schluss: date | None
) -> None:
    if schluss is None:
        if topf.geschlossen_am is not None and uebergeordnet.geschlossen_am is not None:
            msg = "Das Konto dieses Topfs ist geschlossen. Öffne es zuerst wieder."
            raise NichtMoeglichError(msg)
        return
    if topf.geschlossen_am is None and saldo(session, konto_id=topf.konto_id, stichtag=heute()):
        msg = (
            "In diesem Topf liegt noch Geld oder es fehlt welches. Schließen lässt er sich mit"
            " einem Stand von null."
        )
        raise NichtMoeglichError(msg)


def _setze_hauptkonto(
    session: Session, person: Person, konto: Bankkonto, angaben: Kontoangaben
) -> None:
    """Hauptkonto und Sichtbarkeit; beides gilt auch für alles unter dem Konto."""
    if angaben.hauptkonto_id != konto.hauptkonto_id:
        if angaben.hauptkonto_id is not None:
            _pruefe_hauptkonto(eigenes_konto(session, person, angaben.hauptkonto_id), topf=False)
            if angaben.hauptkonto_id == konto.id or session.scalar(
                select(
                    exists().where(Bankkonto.hauptkonto_id == konto.id, Bankkonto.topf.is_(False))
                )
            ):
                msg = "Dieses Konto ist selbst ein Hauptkonto und lässt sich nicht unterordnen."
                raise NichtMoeglichError(msg)
        konto.hauptkonto_id = angaben.hauptkonto_id
    konto.sichtbar = (
        angaben.sichtbar
        if konto.hauptkonto_id is None
        else session.get_one(Bankkonto, konto.hauptkonto_id).sichtbar
    )
    session.flush()
    for darunter in untergeordnete(session, konto.id):
        darunter.sichtbar = konto.sichtbar


def untergeordnete(session: Session, konto_id: uuid.UUID) -> list[Bankkonto]:
    """Unterkonten und Töpfe eines Kontos und die Töpfe seiner Unterkonten."""
    ergebnis: list[Bankkonto] = []
    ebene = [konto_id]
    while ebene:
        darunter = session.scalars(
            select(Bankkonto).where(Bankkonto.hauptkonto_id.in_(ebene)).order_by(Bankkonto.id)
        ).all()
        ergebnis += darunter
        ebene = [k.id for k in darunter]
    return ergebnis


def _setze_texte(konto: Bankkonto, bund: Schluesselbund, angaben: Kontoangaben) -> None:
    ohne = konto.topf  # Bank und IBAN stehen an seinem Konto.
    setze_texte(
        bund,
        BANKKONTO,
        konto,
        {
            "name": angaben.name,
            "bank": None if ohne else angaben.bank,
            "iban": None if ohne else angaben.iban,
        },
    )


def _setze_stand(session: Session, konto: Bankkonto, angaben: Kontoangaben) -> None:
    schluss = angaben.geschlossen_am
    geschlossen = {konto.id: schluss}
    if not konto.topf:
        if angaben.bekannter_stand is not None:
            geprueft_betrag(angaben.bekannter_stand, konto.waehrung)
        bisher = (konto.bekannter_stand, konto.bekannt_am)
        if bisher != (angaben.bekannter_stand, angaben.bekannt_am):
            neu = None
            if angaben.bekannt_am is not None and angaben.bekannter_stand is not None:
                offen = angaben.bekannt_am == heute()
                neu = Fixpunkt(angaben.bekannt_am, angaben.bekannter_stand, offen)
            setze_fixpunkt(session, konto, neu)
        if schluss is not None:
            geschlossen |= {
                t.id: schluss
                for t in gruppe_von(session, konto).toepfe
                if t.geschlossen_am is None or t.geschlossen_am == konto.geschlossen_am
            }
    ziehe_anfang_nach(session, konto, geschlossen)


def kontenliste(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    stichtag: date,
    nur: uuid.UUID | None = None,
) -> list[Kontodaten]:
    """Alle Konten, die die Person sieht: eigene zuerst, offene vor geschlossenen, nach Anlage.

    Mit ``nur`` fehlen die Summen, weil die Konten darunter nicht gelesen werden.
    """
    auswahl = select(Bankkonto).where(konto_sichtbar(person))
    if nur is not None:
        auswahl = auswahl.where(Bankkonto.id == nur)
    zeilen = session.scalars(auswahl.order_by(Bankkonto.angelegt_am, Bankkonto.id)).all()
    zeilen = sorted(
        zeilen,
        key=lambda k: (k.eigentuemer_id != person.benutzer_id, k.geschlossen_am is not None),
    )
    return _daten(session, person, bund, zeilen, stichtag)


def _daten(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    zeilen: Sequence[Bankkonto],
    stichtag: date,
) -> list[Kontodaten]:
    staende = salden(session, konto_ids=[k.konto_id for k in zeilen], stichtag=stichtag)
    umsatz = {
        konto_id: (dubletten, letzter)
        for konto_id, dubletten, letzter in session.execute(
            select(
                UmsatzZeile.bankkonto_id,
                func.count().filter(UmsatzZeile.stand == Umsatzstand.MOEGLICHE_DUBLETTE.value),
                func.max(UmsatzZeile.buchungstag).filter(
                    UmsatzZeile.stand == Umsatzstand.GEBUCHT.value
                ),
            )
            .where(UmsatzZeile.bankkonto_id.in_([k.id for k in zeilen]))
            .group_by(UmsatzZeile.bankkonto_id)
        )
    }
    kursbuch = lade_kursbuch(session, person.benutzer_id, {k.waehrung: stichtag for k in zeilen})
    ohne_stand = _nur_gegenseite(
        session,
        [k.id for k in zeilen if k.bekannt_am is None and umsatz.get(k.id, (0, None))[1] is None],
    )
    umschichtungen = _umschichtungen(
        session,
        [k.id for k in zeilen if k.id in ohne_stand and k.eigentuemer_id == person.benutzer_id],
    )
    ergebnis: list[Kontodaten] = []
    for konto in zeilen:
        texte = lies_texte(bund, BANKKONTO, konto)
        lesbar = {s: None if t is NICHT_LESBAR else t for s, t in texte.items()}
        dubletten, letzter = umsatz.get(konto.id, (0, None))
        ergebnis.append(
            Kontodaten(
                id=konto.id,
                art=Kontotyp(konto.art),
                waehrung=konto.waehrung,
                name=lesbar["name"],
                bank=lesbar["bank"],
                iban=lesbar["iban"],
                nicht_lesbar=NICHT_LESBAR in texte.values(),
                bekannter_stand=konto.bekannter_stand,
                bekannt_am=konto.bekannt_am,
                bekannt_offen=konto.bekannt_offen,
                anfangsbestand=konto.anfangsbestand,
                anfang_am=konto.anfang_am,
                sichtbar=konto.sichtbar,
                geschlossen_am=konto.geschlossen_am,
                eigen=konto.eigentuemer_id == person.benutzer_id,
                stand=staende[konto.konto_id],
                umrechnung=kursbuch.rechne_um(staende[konto.konto_id], konto.waehrung, stichtag),
                moegliche_dubletten=dubletten,
                letzter_umsatz_am=letzter,
                hauptkonto_id=konto.hauptkonto_id,
                topf=konto.topf,
                stand_fehlt=konto.id in ohne_stand,
                umschichtungen=umschichtungen.get(konto.id, ()),
            )
        )
    return _mit_summen(ergebnis)


def _nur_gegenseite(session: Session, konto_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Welche dieser Konten ohne Stand und Umsatz das Ziel von Umschichtungen sind."""
    if not konto_ids:
        return set()
    return {
        konto_id
        for konto_id in session.scalars(
            select(Gegenseite.bankkonto_id).where(Gegenseite.bankkonto_id.in_(konto_ids))
        )
        if konto_id is not None
    }


def _umschichtungen(
    session: Session, konto_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, tuple[Fluss, ...]]:
    """Was je Zielkonto und Währung hinein- und herausging."""
    if not konto_ids:
        return {}
    je_konto: dict[uuid.UUID, list[tuple[str, Decimal]]] = defaultdict(list)
    for ziel, waehrung, summe in session.execute(
        select(Gegenseite.bankkonto_id, Bankkonto.waehrung, func.sum(UmsatzZeile.betrag))
        .join(UmsatzZeile, UmsatzZeile.gegenseite_id == Gegenseite.id)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(
            Gegenseite.bankkonto_id.in_(konto_ids),
            UmsatzZeile.umgeschichtet.is_(True),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        )
        .group_by(Gegenseite.bankkonto_id, Bankkonto.waehrung, UmsatzZeile.betrag > 0)
    ):
        if ziel is not None:
            je_konto[ziel].append((waehrung, summe))
    return {ziel: fluesse(betraege) for ziel, betraege in je_konto.items()}


def _mit_summen(konten: Sequence[Kontodaten]) -> list[Kontodaten]:
    """Summen an Konten, unter denen andere stehen (Kap. 5.10, Nummern 4 und 8). Wer das
    Hauptkonto sieht, sieht auch alles darunter."""
    darunter: dict[uuid.UUID, list[Kontodaten]] = {}
    for k in konten:
        if k.hauptkonto_id is not None:
            darunter.setdefault(k.hauptkonto_id, []).append(k)

    def alle(konto: Kontodaten) -> list[Kontodaten]:
        return [konto, *(d for k in darunter.get(konto.id, ()) for d in alle(k))]

    reste = {k.id: k.stand for k in konten}
    ergebnis: list[Kontodaten] = []
    for konto in konten:
        if konto.topf:
            rest = None if konto.hauptkonto_id is None else reste.get(konto.hauptkonto_id)
            unklar = (
                rest is not None
                and konto.geschlossen_am is None
                and topf_unvollstaendig(rest, angegeben=konto.bekannt_am is not None)
            )
            ergebnis.append(replace(konto, stand_unklar=unklar))
            continue
        kinder = darunter.get(konto.id, [])
        if not kinder:
            ergebnis.append(konto)
            continue
        toepfe = [k for k in kinder if k.topf]
        ergebnis.append(
            replace(
                konto,
                stand_mit_toepfen=(sum((t.stand for t in toepfe), konto.stand) if toepfe else None),
                umrechnung_mit_toepfen=_umrechnung([konto, *toepfe]) if toepfe else None,
                summe=_summe(alle(konto)),
            )
        )
    return ergebnis


def _umrechnung(konten: Sequence[Kontodaten]) -> Umrechnung | None:
    """Alle haben dieselbe Währung, also auch denselben Kurs."""
    einzeln = [k.umrechnung for k in konten if k.umrechnung is not None]
    if not einzeln:
        return None
    return replace(einzeln[0], betrag=sum((u.betrag for u in einzeln), Decimal(0)))


def _summe(alle: Sequence[Kontodaten]) -> Gruppensumme:
    konten = [k for k in alle if not k.stand_fehlt] or alle
    ohne_stand = sum(k.stand_fehlt for k in alle)
    if len({k.waehrung for k in konten}) == 1:
        return Gruppensumme(
            sum((k.stand for k in konten), Decimal(0)),
            konten[0].waehrung,
            ohne_stand=ohne_stand,
        )
    in_euro = [k.stand_in_euro for k in konten]
    return Gruppensumme(
        sum((b for b in in_euro if b is not None), Decimal(0)),
        EURO,
        umgerechnet=any(k.umrechnung is not None for k in konten),
        unvollstaendig=None in in_euro,
        ohne_stand=ohne_stand,
    )
