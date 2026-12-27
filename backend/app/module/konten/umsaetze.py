# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze eigener Konten erfassen, korrigieren und lesen (Fachkonzept Kap. 4.3, 4.5, 8; E-68).

Tag und Betrag eines Umsatzes ändern sich nie. Ein Fehler wird durch Storno und einen neuen
Umsatz korrigiert; das Storno gilt auch für seine Buchung (CLAUDE.md, Buchungen). Die Notiz ist
frei änderbar, sie berührt keine Buchung.

Texte liegen verschlüsselt; gesucht wird deshalb im Speicher, nach der Auswahl von Konto und
Zeitraum. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.kern.austausch import Blick, Teilzuordnung
from app.kern.import_ import iban_normiert
from app.kern.ledger import storniere
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.kern.zeit import datum_text, heute, zukunftsmeldung
from app.module.konten.buchung import buche_haushalt
from app.module.konten.db import (
    GEGENUEBER_LAENGE,
    NOTIZ_LAENGE,
    UMSATZ,
    ZWECK_LAENGE,
    Bankkonto,
    Herkunft,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import (
    Kategorieteil,
    namen,
    ohne_kategorie,
    ordne_zu,
    regelwerk,
    sperre_eigene_konten,
    teile_der_umsaetze,
    uebernimm_teile,
    umgebucht,
    verknuepft,
    zugeordnet,
)
from app.module.konten.konten import eigenes_konto, geprueft_betrag, konto_sichtbar
from app.module.konten.stand import ziehe_anfang_nach
from app.module.konten.verknuepfung import (
    Zugehoerigkeit,
    loese_zeile,
    verbinde,
    verknuepfe_zeile,
)

SEITE: Final = 100
ZAEHLT: Final = (Umsatzstand.GEBUCHT, Umsatzstand.MOEGLICHE_DUBLETTE)


@dataclass(frozen=True, slots=True)
class Umsatzangaben:
    """Ein Umsatz, wie er auf dem Konto steht; Eingänge positiv, Ausgänge negativ.

    Raises:
        EingabeUngueltigError: bei einer ungültigen Angabe.
    """

    buchungstag: date
    betrag: Decimal = field(repr=False)
    gegenueber: str | None = field(default=None, repr=False)
    gegen_iban: str | None = field(default=None, repr=False)
    verwendungszweck: str | None = field(default=None, repr=False)
    notiz: str | None = field(default=None, repr=False)
    valuta: date | None = None

    def __post_init__(self) -> None:
        if self.betrag == 0:
            msg = "Der Betrag ist null. Gib an, wie viel eingegangen oder abgegangen ist."
            raise EingabeUngueltigError(msg)
        geprueft_betrag(self.betrag)
        for text, name, laenge in (
            (self.gegenueber, "Das Gegenüber", GEGENUEBER_LAENGE),
            (self.gegen_iban, "Die Gegen-IBAN", GEGENUEBER_LAENGE),
            (self.verwendungszweck, "Der Verwendungszweck", ZWECK_LAENGE),
            (self.notiz, "Die Notiz", NOTIZ_LAENGE),
        ):
            if len(text or "") > laenge:
                msg = f"{name} ist zu lang. Erlaubt sind höchstens {laenge:_} Zeichen.".replace(
                    "_", "."
                )
                raise EingabeUngueltigError(msg)

    def texte(self) -> dict[str, str | None]:
        return {
            "gegenueber": self.gegenueber,
            "gegen_iban": iban_normiert(self.gegen_iban),
            "verwendungszweck": self.verwendungszweck,
            "notiz": self.notiz,
        }


@dataclass(frozen=True, slots=True)
class Umsatzteil:
    """Teil eines Umsatzes in einer Kategorie; ``name`` fehlt, wenn er nicht lesbar ist."""

    kategorie_id: uuid.UUID
    name: str | None
    betrag: Decimal


@dataclass(frozen=True, slots=True)
class Kategorievorschlag:
    kategorie_id: uuid.UUID
    name: str | None


@dataclass(frozen=True, slots=True)
class Gleicher:
    """Umsatz, dem eine mögliche oder bestätigte Dublette gleicht (Kap. 8)."""

    id: uuid.UUID
    buchungstag: date
    gegenueber: str | None
    verwendungszweck: str | None
    herkunft: Herkunft
    stand: Umsatzstand
    selbe_datei: bool


@dataclass(frozen=True, slots=True)
class Umsatzdaten:
    id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    valuta: date | None
    betrag: Decimal
    gegenueber: str | None
    gegen_iban: str | None
    verwendungszweck: str | None
    notiz: str | None
    nicht_lesbar: bool
    herkunft: Herkunft
    stand: Umsatzstand
    eigen: bool
    kategorien: tuple[Umsatzteil, ...] = ()
    vorschlag: Kategorievorschlag | None = None
    """Kategorie nach den Regeln der Person; nur an eigenen Umsätzen ohne Kategorie."""
    gleicht: Gleicher | None = None
    """Nur an einer möglichen oder bestätigten Dublette."""


@dataclass(frozen=True, slots=True)
class Umsatzfilter:
    """Auswahl der Liste. Die Suche vergleicht ohne Groß- und Kleinschreibung mit Gegenüber,
    Gegen-IBAN, Verwendungszweck und Notiz."""

    konto_id: uuid.UUID | None = None
    import_id: uuid.UUID | None = None
    von: date | None = None
    bis: date | None = None
    suche: str | None = field(default=None, repr=False)
    staende: Collection[Umsatzstand] = ZAEHLT
    kategorie_id: uuid.UUID | None = None
    ohne_kategorie: bool = False
    zugehoerigkeit: Zugehoerigkeit | None = None


@dataclass(frozen=True, slots=True)
class Umsatzliste:
    """Eine Seite der Umsätze; ``eingaenge`` und ``ausgaenge`` summieren alle gebuchten der
    Auswahl, nicht nur die der Seite."""

    umsaetze: tuple[Umsatzdaten, ...]
    anzahl: int
    eingaenge: Decimal
    ausgaenge: Decimal


# --- Schreiben --------------------------------------------------------------------------------


def neuer_umsatz(
    session: Session,
    *,
    konto: Bankkonto,
    bund: Schluesselbund,
    angaben: Umsatzangaben,
    gleicht_id: uuid.UUID | None = None,
    import_id: uuid.UUID | None = None,
    position: int | None = None,
    nach_stand: bool = False,
) -> UmsatzZeile:
    """Umsatz speichern und buchen; gleicht er einem anderen, wird er nur gespeichert (Kap. 8)."""
    zeile = UmsatzZeile(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte
        haushalt_id=konto.haushalt_id,
        bankkonto_id=konto.id,
        import_id=import_id,
        position=position,
        buchungstag=angaben.buchungstag,
        valuta=angaben.valuta,
        betrag=angaben.betrag,
        herkunft=(Herkunft.HAND if import_id is None else Herkunft.IMPORT).value,
        stand=Umsatzstand.MOEGLICHE_DUBLETTE.value,
        gleicht_id=gleicht_id,
        nach_stand=nach_stand,
    )
    setze_texte(bund, UMSATZ, zeile, angaben.texte())
    if gleicht_id is None:
        _buche(session, konto, zeile)
    session.add(zeile)
    return zeile


def _buche(session: Session, konto: Bankkonto, zeile: UmsatzZeile) -> None:
    zeile.buchung_id = buche_haushalt(session, konto, zeile.buchungstag, zeile.betrag).id
    zeile.stand = Umsatzstand.GEBUCHT.value
    zeile.gleicht_id = None


def erfasse_umsatz(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    konto_id: uuid.UUID,
    angaben: Umsatzangaben,
    im_stand_enthalten: bool | None = None,
) -> uuid.UUID:
    """Umsatz von Hand erfassen. Liefert die ID.

    ``im_stand_enthalten`` ist nur am Tag des bekannten Stands nötig, wenn an ihm noch Umsätze
    folgen konnten (Kap. 5.8, Nummer 6).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn das Konto geschlossen ist.
        EingabeUngueltigError: bei einem Tag in der Zukunft oder ohne nötige Antwort.
    """
    konto = eigenes_konto(session, person, konto_id)
    pruefe_offen(konto)
    if angaben.buchungstag > heute():
        raise EingabeUngueltigError(zukunftsmeldung("Der Buchungstag"))
    nach_stand = False
    if konto.bekannt_offen and angaben.buchungstag == konto.bekannt_am:
        if im_stand_enthalten is None:
            raise EingabeUngueltigError(frage_enthalten(angaben.buchungstag))
        nach_stand = not im_stand_enthalten
    zeile = neuer_umsatz(session, konto=konto, bund=bund, angaben=angaben, nach_stand=nach_stand)
    ziehe_anfang_nach(session, konto)
    return zeile.id


def frage_enthalten(tag: date) -> str:
    """Meldung, wenn die Antwort zum Tag des bekannten Stands fehlt."""
    return (
        f"Dein Kontostand gilt für den {datum_text(tag)}. Gib an, ob Umsätze dieses Tages darin"
        " schon enthalten waren."
    )


def pruefe_offen(konto: Bankkonto) -> None:
    """Raises:
    NichtMoeglichError: wenn das Konto geschlossen ist.
    """
    if konto.geschlossen_am is not None:
        msg = "Das Konto ist geschlossen. Öffne es zuerst wieder."
        raise NichtMoeglichError(msg)


def _eigener(
    session: Session, person: Person, umsatz_id: uuid.UUID
) -> tuple[Bankkonto, UmsatzZeile]:
    """Umsatz eines eigenen Kontos zum Ändern; alle Konten der Person sind gesperrt."""
    konto_id = session.scalar(
        select(UmsatzZeile.bankkonto_id).where(
            UmsatzZeile.id == umsatz_id, UmsatzZeile.haushalt_id == person.haushalt_id
        )
    )
    if konto_id is None:
        raise UnbekanntError(str(umsatz_id))
    sperre_eigene_konten(session, person)
    konto = eigenes_konto(session, person, konto_id)
    zeile = session.get_one(UmsatzZeile, umsatz_id)
    session.refresh(zeile)
    return konto, zeile


def storniere_umsatz(session: Session, *, person: Person, umsatz_id: uuid.UUID) -> None:
    """Umsatz stornieren, zusammen mit seiner Buchung; er bleibt gespeichert.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn er schon storniert ist.
    """
    konto, zeile = _eigener(session, person, umsatz_id)
    storniere_zeile(session, zeile)
    ziehe_anfang_nach(session, konto)


def storniere_zeile(session: Session, zeile: UmsatzZeile) -> None:
    """Eine Verknüpfung oder Umbuchung entfällt; die Zahlung im anderen Modul bleibt, und die
    andere Seite der Umbuchung ist wieder Einnahme oder Ausgabe.

    Der Anfangsbestand ändert sich erst mit ``ziehe_anfang_nach``.

    Eine bestätigte Dublette dieses Umsatzes ist wieder offen: Sonst zählte keiner von beiden,
    und niemand sähe es.
    """
    if zeile.stand == Umsatzstand.STORNIERT.value:
        msg = "Der Umsatz ist schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    loese_zeile(session, zeile, neu_buchen=False)
    if zeile.buchung_id is not None:
        storniere(session, buchung_id=zeile.buchung_id)
        zeile.buchung_id = None
    zeile.stand = Umsatzstand.STORNIERT.value
    for dublette in _gleiche(session, zeile):
        if dublette.stand == Umsatzstand.DUBLETTE.value:
            dublette.stand = Umsatzstand.MOEGLICHE_DUBLETTE.value
    session.flush()


def _gleiche(session: Session, zeile: UmsatzZeile) -> Sequence[UmsatzZeile]:
    """Mögliche und bestätigte Dubletten dieses Umsatzes."""
    return session.scalars(select(UmsatzZeile).where(UmsatzZeile.gleicht_id == zeile.id)).all()


def korrigiere_umsatz(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    umsatz_id: uuid.UUID,
    angaben: Umsatzangaben,
    im_stand_enthalten: bool | None = None,
) -> uuid.UUID:
    """Einen gebuchten Umsatz stornieren und mit neuen Angaben erfassen. Liefert die neue ID.

    Kategorien gehen mit, soweit sie eindeutig bleiben (``uebernimm_teile``), und seine
    Dubletten gleichen jetzt dem neuen Umsatz. Eine Verknüpfung
    oder Umbuchung entfällt, weil sie für den alten Umsatz bestätigt war. Bleibt der Tag gleich,
    gilt ohne ``im_stand_enthalten`` die Antwort des alten Umsatzes.

    Raises:
        NichtMoeglichError: wenn der Umsatz nicht gebucht oder das Konto geschlossen ist.
        UnbekanntError, KeinRechtError, EingabeUngueltigError: siehe ``erfasse_umsatz``.
    """
    konto, zeile = _eigener(session, person, umsatz_id)
    if zeile.stand != Umsatzstand.GEBUCHT.value:
        msg = (
            "Dieser Umsatz ist nicht gebucht und lässt sich nicht korrigieren. Erfasse "
            "stattdessen einen neuen."
        )
        raise NichtMoeglichError(msg)
    dubletten = [(d, d.stand) for d in _gleiche(session, zeile)]
    storniere_zeile(session, zeile)
    if im_stand_enthalten is None and zeile.buchungstag == angaben.buchungstag:
        im_stand_enthalten = not zeile.nach_stand
    neu = erfasse_umsatz(
        session,
        person=person,
        bund=bund,
        konto_id=konto.id,
        angaben=angaben,
        im_stand_enthalten=im_stand_enthalten,
    )
    uebernimm_teile(session, zeile, session.get_one(UmsatzZeile, neu))
    for dublette, stand in dubletten:
        dublette.gleicht_id, dublette.stand = neu, stand
    session.flush()
    return neu


def setze_kategorien(
    session: Session, *, person: Person, umsatz_id: uuid.UUID, teile: Sequence[Kategorieteil]
) -> None:
    """Kategorien eines eigenen Umsatzes ersetzen (E-68). Eine Buchung ändert sich nicht.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person Konto oder Kategorie nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``ordne_zu``.
    """
    _, zeile = _eigener(session, person, umsatz_id)
    ordne_zu(session, person=person, zeile=zeile, teile=teile)


def setze_kategorie_fuer(
    session: Session,
    *,
    person: Person,
    umsatz_ids: Sequence[uuid.UUID],
    kategorie_id: uuid.UUID | None,
) -> None:
    """Mehreren eigenen Umsätzen dieselbe Kategorie geben, ganz oder gar nicht; ``None``
    entfernt ihre Kategorien.

    Raises:
        UnbekanntError, KeinRechtError, NichtMoeglichError, EingabeUngueltigError: siehe
            ``setze_kategorien``.
    """
    for umsatz_id in dict.fromkeys(umsatz_ids):
        _, zeile = _eigener(session, person, umsatz_id)
        teile = [] if kategorie_id is None else [Kategorieteil(kategorie_id, zeile.betrag)]
        ordne_zu(session, person=person, zeile=zeile, teile=teile)


def verknuepfe_umsatz(
    blick: Blick, *, umsatz_id: uuid.UUID, quelle: str, teile: Sequence[Teilzuordnung]
) -> None:
    """Eigenen Umsatz Zahlungen eines anderen Moduls zuordnen, nach Bestätigung (E-68, E-72).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person Konto oder Ziel nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``verknuepfe_zeile``.
    """
    konto, zeile = _eigener(blick.session, blick.person, umsatz_id)
    verknuepfe_zeile(blick, konto, zeile, quelle, teile)


def bilde_umbuchung(
    session: Session, *, person: Person, umsatz_id: uuid.UUID, gegenumsatz_id: uuid.UUID
) -> None:
    """Zwei eigene Umsätze als Umbuchung verknüpfen, nach Bestätigung (E-68).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person eines der Konten nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``verbinde``.
    """
    eins = _eigener(session, person, umsatz_id)
    verbinde(session, eins, _eigener(session, person, gegenumsatz_id))


def loese_zuordnung(session: Session, *, person: Person, umsatz_id: uuid.UUID) -> None:
    """Verknüpfung oder Umbuchung lösen; danach ist der Umsatz wieder Einnahme oder Ausgabe.

    Eine Zahlung im anderen Modul bleibt.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn der Umsatz nicht zugeordnet ist.
    """
    _, zeile = _eigener(session, person, umsatz_id)
    if not loese_zeile(session, zeile, neu_buchen=True):
        msg = "Der Umsatz ist nicht zugeordnet. Lade die Seite neu."
        raise NichtMoeglichError(msg)


def entscheide_dublette(
    session: Session, *, person: Person, umsatz_id: uuid.UUID, ist_dublette: bool
) -> None:
    """Über eine mögliche Dublette entscheiden (Kap. 8). Ist es keine, wird sie gebucht.

    Die Entscheidung „ist eine Dublette“ lässt sich zurücknehmen.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn der Umsatz gebucht oder storniert ist.
    """
    konto, zeile = _eigener(session, person, umsatz_id)
    if zeile.stand not in (Umsatzstand.MOEGLICHE_DUBLETTE.value, Umsatzstand.DUBLETTE.value):
        msg = "Über diesen Umsatz ist schon entschieden. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    if ist_dublette:
        zeile.stand = Umsatzstand.DUBLETTE.value
    else:
        _buche(session, konto, zeile)
        ziehe_anfang_nach(session, konto)
    session.flush()


def aendere_notiz(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    umsatz_id: uuid.UUID,
    notiz: str | None,
) -> None:
    """Notiz eines eigenen Umsatzes ersetzen; leer entfernt sie.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        EingabeUngueltigError: wenn sie zu lang ist.
    """
    if len(notiz or "") > NOTIZ_LAENGE:
        msg = f"Die Notiz ist zu lang. Kürze sie auf höchstens {NOTIZ_LAENGE:_} Zeichen.".replace(
            "_", "."
        )
        raise EingabeUngueltigError(msg)
    _, zeile = _eigener(session, person, umsatz_id)
    setze_texte(bund, UMSATZ, zeile, {"notiz": notiz})
    session.flush()


# --- Lesen ------------------------------------------------------------------------------------


def umsatzliste(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    filter_: Umsatzfilter,
    seite: int = 1,
) -> Umsatzliste:
    """Umsätze aller Konten, die die Person sieht, der jüngste zuerst.

    Am selben Tag gilt die Reihenfolge der Datei; darin steht der jüngste bei den meisten Banken
    oben.
    """
    auswahl = (
        select(UmsatzZeile, Bankkonto.eigentuemer_id)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(konto_sichtbar(person), UmsatzZeile.stand.in_([s.value for s in filter_.staende]))
        .order_by(
            UmsatzZeile.buchungstag.desc(),
            UmsatzZeile.angelegt_am.desc(),
            UmsatzZeile.position,
            UmsatzZeile.id,
        )
    )
    for spalte, wert in (
        (UmsatzZeile.bankkonto_id, filter_.konto_id),
        (UmsatzZeile.import_id, filter_.import_id),
    ):
        if wert is not None:
            auswahl = auswahl.where(spalte == wert)
    if filter_.kategorie_id is not None:
        auswahl = auswahl.where(
            exists().where(
                UmsatzKategorie.umsatz_id == UmsatzZeile.id,
                UmsatzKategorie.kategorie_id == filter_.kategorie_id,
            )
        )
    if filter_.ohne_kategorie:
        auswahl = auswahl.where(ohne_kategorie())
    if filter_.zugehoerigkeit is not None:
        auswahl = auswahl.where(
            {
                Zugehoerigkeit.HAUSHALT: ~zugeordnet(),
                Zugehoerigkeit.UMBUCHUNG: umgebucht(),
                Zugehoerigkeit.VERKNUEPFT: verknuepft(),
            }[filter_.zugehoerigkeit]
        )
    if filter_.von is not None:
        auswahl = auswahl.where(UmsatzZeile.buchungstag >= filter_.von)
    if filter_.bis is not None:
        auswahl = auswahl.where(UmsatzZeile.buchungstag <= filter_.bis)
    zeilen = [(zeile, eigentuemer) for zeile, eigentuemer in session.execute(auswahl)]
    if suche := " ".join((filter_.suche or "").split()).casefold():
        zeilen = [(z, e) for z, e in zeilen if _trifft(bund, z, suche)]
    betraege = [z.betrag for z, _ in zeilen if z.stand == Umsatzstand.GEBUCHT.value]
    ausschnitt = zeilen[(seite - 1) * SEITE : seite * SEITE]
    return Umsatzliste(
        umsaetze=_mit_kategorien(
            session,
            person,
            bund,
            _mit_gleichen(
                session,
                bund,
                [
                    (zeile, umsatzdaten(bund, zeile, eigen=eigentuemer == person.benutzer_id))
                    for zeile, eigentuemer in ausschnitt
                ],
            ),
        ),
        anzahl=len(zeilen),
        eingaenge=sum((b for b in betraege if b > 0), Decimal(0)),
        ausgaenge=sum((b for b in betraege if b < 0), Decimal(0)),
    )


def lies_umsaetze(blick: Blick, umsatz_ids: Sequence[uuid.UUID]) -> tuple[Umsatzdaten, ...]:
    """Umsätze eigener Konten in der genannten Reihenfolge."""
    zeilen = {
        z.id: z
        for z in blick.session.scalars(
            select(UmsatzZeile)
            .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
            .where(
                UmsatzZeile.id.in_(umsatz_ids),
                Bankkonto.eigentuemer_id == blick.person.benutzer_id,
            )
        )
    }
    daten = [umsatzdaten(blick.bund, zeilen[i], eigen=True) for i in umsatz_ids]
    return _mit_kategorien(blick.session, blick.person, blick.bund, daten)


def _mit_gleichen(
    session: Session, bund: Schluesselbund, daten: Sequence[tuple[UmsatzZeile, Umsatzdaten]]
) -> list[Umsatzdaten]:
    """An Dubletten ergänzen, welchem Umsatz sie gleichen; er steht am selben Konto."""
    gesucht = {z.gleicht_id for z, _ in daten if z.gleicht_id is not None}
    andere = {
        z.id: z for z in session.scalars(select(UmsatzZeile).where(UmsatzZeile.id.in_(gesucht)))
    }
    ergebnis: list[Umsatzdaten] = []
    for zeile, d in daten:
        if zeile.gleicht_id is None:
            ergebnis.append(d)
            continue
        anderer = andere[zeile.gleicht_id]
        a = umsatzdaten(bund, anderer, eigen=d.eigen)
        gleicher = Gleicher(
            id=a.id,
            buchungstag=a.buchungstag,
            gegenueber=a.gegenueber,
            verwendungszweck=a.verwendungszweck,
            herkunft=a.herkunft,
            stand=a.stand,
            selbe_datei=anderer.import_id is not None and anderer.import_id == zeile.import_id,
        )
        ergebnis.append(replace(d, gleicht=gleicher))
    return ergebnis


def _mit_kategorien(
    session: Session, person: Person, bund: Schluesselbund, daten: Sequence[Umsatzdaten]
) -> tuple[Umsatzdaten, ...]:
    """Kategorien und, wo keine steht, den Vorschlag nach den Regeln ergänzen."""
    ids = [d.id for d in daten]
    teile = teile_der_umsaetze(session, ids)
    offen = set(
        session.scalars(select(UmsatzZeile.id).where(UmsatzZeile.id.in_(ids), ohne_kategorie()))
    )
    werk = regelwerk(session, person=person, bund=bund)
    vorschlaege = {
        d.id: regel.kategorie_id
        for d in daten
        if d.eigen
        and d.id in offen
        and (
            regel := werk.finde(
                d.betrag, {"gegenueber": d.gegenueber, "verwendungszweck": d.verwendungszweck}
            )
        )
    }
    benannt = {t.kategorie_id for liste in teile.values() for t in liste}
    name = namen(session, bund, benannt | set(vorschlaege.values()))
    return tuple(
        replace(
            d,
            kategorien=tuple(
                Umsatzteil(t.kategorie_id, name.get(t.kategorie_id), t.betrag)
                for t in teile.get(d.id, [])
            ),
            vorschlag=(
                Kategorievorschlag(vorschlaege[d.id], name.get(vorschlaege[d.id]))
                if d.id in vorschlaege
                else None
            ),
        )
        for d in daten
    )


def _trifft(bund: Schluesselbund, zeile: UmsatzZeile, suche: str) -> bool:
    ohne_leerraum = "".join(suche.split())
    for spalte, text in lies_texte(bund, UMSATZ, zeile).items():
        if text is None or text is NICHT_LESBAR:
            continue
        if suche in " ".join(text.split()).casefold():
            return True
        if spalte == "gegen_iban" and ohne_leerraum in text.casefold():
            return True
    return False


def umsatzdaten(bund: Schluesselbund, zeile: UmsatzZeile, *, eigen: bool) -> Umsatzdaten:
    texte = lies_texte(bund, UMSATZ, zeile)
    lesbar = {s: None if t is NICHT_LESBAR else t for s, t in texte.items()}
    return Umsatzdaten(
        id=zeile.id,
        bankkonto_id=zeile.bankkonto_id,
        buchungstag=zeile.buchungstag,
        valuta=zeile.valuta,
        betrag=zeile.betrag,
        gegenueber=lesbar["gegenueber"],
        gegen_iban=lesbar["gegen_iban"],
        verwendungszweck=lesbar["verwendungszweck"],
        notiz=lesbar["notiz"],
        nicht_lesbar=NICHT_LESBAR in texte.values(),
        herkunft=Herkunft(zeile.herkunft),
        stand=Umsatzstand(zeile.stand),
        eigen=eigen,
    )
