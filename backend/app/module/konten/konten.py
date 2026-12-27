# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten anlegen, ändern und lesen (Fachkonzept Kap. 4.2, 4.5, 11.1; E-68).

Rechte: Ein Konto sieht nur, wer es anlegt, in jeder Betriebsart. Ist es „Für alle im Haushalt
sichtbar“, lesen die anderen mit; ändern darf weiter nur der Eigentümer. Konten einer entfernten
Person sieht niemand (E-54). Was die Person nicht sieht, gibt es für sie nicht.

Der Stand eines Kontos ist der Saldo seines Kontos im Buchungskern (Kap. 4.1). Fester Punkt ist
der Stand, den die Person angibt; den Anfangsbestand rechnet ``stand`` daraus (Kap. 5.8, E-76).
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.kern.geld import EURO, betrag_in, ist_waehrung, speicherbar
from app.kern.import_ import iban_normiert
from app.kern.ledger import salden
from app.kern.sicherheit import Benutzer, Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.kern.wechselkurse import Umrechnung, lade_kursbuch
from app.kern.zeit import datum_text, heute, zukunftsmeldung
from app.module.konten.buchung import lege_ledgerkonto_an
from app.module.konten.db import (
    BANKKONTO,
    NAME_LAENGE,
    Bankkonto,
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
from app.module.konten.kategorien import lege_grundausstattung_an
from app.module.konten.stand import Fixpunkt, schliesse_am, setze_fixpunkt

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
        if self.waehrung is not None and not ist_waehrung(self.waehrung):
            msg = "Diese Währung kennt das Programm nicht. Wähle eine aus der Liste."
            raise EingabeUngueltigError(msg)
        for tag, name in ((self.bekannt_am, "Stand vom"), (self.geschlossen_am, "Geschlossen am")):
            if tag is not None and tag > heute():
                raise EingabeUngueltigError(zukunftsmeldung(f"Der Tag bei „{name}“"))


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

    @property
    def stand_in_euro(self) -> Decimal | None:
        """``None``, wenn der Wechselkurs fehlt."""
        if self.waehrung == EURO or not self.stand:
            return self.stand
        return None if self.umrechnung is None else self.umrechnung.betrag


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

    Mit dem ersten Konto bekommt sie die Grundausstattung an Kategorien.
    """
    waehrung = angaben.waehrung or EURO
    konto = Bankkonto(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte, deshalb vor dem Speichern
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        konto_id=lege_ledgerkonto_an(session, person.haushalt_id, angaben.art, waehrung),
        anfangsbestand=Decimal(0),
        anfang_am=heute(),
    )
    set_committed_value(konto, "waehrung", waehrung)  # sonst erst nach dem Speichern gelesen
    _setze_angaben(konto, bund, angaben)
    _setze_stand(session, konto, angaben)
    session.add(konto)
    session.flush()
    lege_grundausstattung_an(session, person=person, bund=bund)
    return konto.id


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

    Raises:
        UnbekanntError, KeinRechtError: siehe ``eigenes_konto``.
        NichtMoeglichError: wenn aus einer Kreditkarte ein anderes Konto würde oder umgekehrt,
            bei einer anderen Währung oder wenn schon Umsätze nach dem Schließen liegen.
    """
    konto = eigenes_konto(session, person, konto_id)
    if angaben.waehrung not in (None, konto.waehrung):
        msg = "Die Währung eines Kontos steht fest. Lege für eine andere Währung ein neues an."
        raise NichtMoeglichError(msg)
    if (konto.art == Kontotyp.KREDITKARTE) != (angaben.art is Kontotyp.KREDITKARTE):
        msg = "Eine Kreditkarte bleibt eine Kreditkarte. Lege für ein anderes Konto ein neues an."
        raise NichtMoeglichError(msg)
    letzter = session.scalar(
        select(func.max(UmsatzZeile.buchungstag)).where(
            UmsatzZeile.bankkonto_id == konto.id,
            UmsatzZeile.stand != Umsatzstand.STORNIERT.value,
        )
    )
    schluss = angaben.geschlossen_am
    if schluss is not None and letzter is not None and letzter > schluss:
        msg = (
            f"Der letzte Umsatz ist vom {datum_text(letzter)}. Schließe das Konto zu diesem Tag"
            " oder später."
        )
        raise NichtMoeglichError(msg)
    _setze_angaben(konto, bund, angaben)
    _setze_stand(session, konto, angaben)


def _setze_angaben(konto: Bankkonto, bund: Schluesselbund, angaben: Kontoangaben) -> None:
    konto.art = angaben.art.value
    konto.sichtbar = angaben.sichtbar
    setze_texte(
        bund,
        BANKKONTO,
        konto,
        {"name": angaben.name, "bank": angaben.bank, "iban": angaben.iban},
    )


def _setze_stand(session: Session, konto: Bankkonto, angaben: Kontoangaben) -> None:
    if angaben.bekannter_stand is not None:
        geprueft_betrag(angaben.bekannter_stand, konto.waehrung)
    if (konto.bekannter_stand, konto.bekannt_am) != (angaben.bekannter_stand, angaben.bekannt_am):
        neu = None
        if angaben.bekannt_am is not None and angaben.bekannter_stand is not None:
            offen = angaben.bekannt_am == heute()
            neu = Fixpunkt(angaben.bekannt_am, angaben.bekannter_stand, offen)
        setze_fixpunkt(session, konto, neu)
    schliesse_am(session, konto, angaben.geschlossen_am)


def kontenliste(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    stichtag: date,
    nur: uuid.UUID | None = None,
) -> list[Kontodaten]:
    """Alle Konten, die die Person sieht: eigene zuerst, offene vor geschlossenen, nach Anlage."""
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
            )
        )
    return ergebnis
