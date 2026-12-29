# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze eigener Konten erfassen, korrigieren und lesen (Fachkonzept Kap. 4.3, 4.5, 8; E-68).

Tag und Betrag eines Umsatzes ändern sich nie. Ein Fehler wird durch Storno und einen neuen
Umsatz korrigiert; das Storno gilt auch für seine Buchung (CLAUDE.md, Buchungen). Die Notiz ist
frei änderbar, sie berührt keine Buchung.

Texte liegen verschlüsselt; gesucht wird deshalb im Speicher, nach der Auswahl von Konto und
Zeitraum. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from app.kern.austausch import Blick, Teilzuordnung
from app.kern.geld import EURO
from app.kern.import_ import iban_normiert
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.kern.wechselkurse import (
    Eurosumme,
    Kursbuch,
    Umrechnung,
    aelteste_tage,
    lade_kursbuch,
)
from app.kern.zeit import datum_text, heute, zukunftsmeldung
from app.module.konten.db import (
    GEGENUEBER_LAENGE,
    NOTIZ_LAENGE,
    UMSATZ,
    ZWECK_LAENGE,
    Bankkonto,
    Herkunft,
    Kategorierichtung,
    Kontotyp,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import (
    Kategorieteil,
    eigene_kategorie,
    mit_gebuehr_in,
    namen,
    ohne_kategorie,
    ordne_zu,
    regelwerk,
    schichte_um,
    sperre_eigene_konten,
    teile_der_umsaetze,
    uebernimm_teile,
    umgebucht,
    verknuepft,
    zugeordnet,
)
from app.module.konten.konten import eigenes_konto, geprueft_betrag, konto_sichtbar
from app.module.konten.stand import gruppe_von, ziehe_anfang_nach
from app.module.konten.verknuepfung import (
    Gebuehr,
    Zugehoerigkeit,
    pruefe_frei,
    verbinde,
    verknuepfe_zeile,
)
from app.module.konten.zeilen import (
    Buchungsauftrag,
    buche_zeilen,
    loese_zeilen,
    storniere_zeilen,
)

SEITE: Final = 100
ZAEHLT: Final = (Umsatzstand.GEBUCHT, Umsatzstand.MOEGLICHE_DUBLETTE)


@dataclass(frozen=True, slots=True)
class Umsatzangaben:
    """Ein Umsatz, wie er auf dem Konto steht; Eingänge positiv, Ausgänge negativ. Ob der Betrag
    zur Währung passt, prüft ``geprueft_betrag``, sobald das Konto feststeht.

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
    begonnen_am: date | None = None
    """Tag des Beginns laut Vorlage, wenn die Bank später gebucht hat (E-78)."""
    gebuehr: Decimal | None = field(default=None, repr=False)
    """Laut Vorlage; im Betrag schon enthalten."""
    merkmal: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.betrag == 0:
            msg = "Der Betrag ist null. Gib an, wie viel eingegangen oder abgegangen ist."
            raise EingabeUngueltigError(msg)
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
            "merkmal": self.merkmal,
        }


@dataclass(frozen=True, slots=True)
class Umsatzteil:
    """Teil eines Umsatzes in einer Kategorie; ``name`` fehlt, wenn er nicht lesbar ist."""

    kategorie_id: uuid.UUID
    name: str | None
    betrag: Decimal


@dataclass(frozen=True, slots=True)
class Kategorievorschlag:
    """Ohne ``kategorie_id`` ist es eine Umschichtung."""

    kategorie_id: uuid.UUID | None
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
    waehrung: str
    gegenueber: str | None
    gegen_iban: str | None
    verwendungszweck: str | None
    notiz: str | None
    nicht_lesbar: bool
    herkunft: Herkunft
    stand: Umsatzstand
    eigen: bool
    umrechnung: Umrechnung | None = None
    """Betrag in Euro zum Kurs des Buchungstags; ``None`` bei einem Konto in Euro und ohne Kurs."""
    kategorien: tuple[Umsatzteil, ...] = ()
    vorschlag: Kategorievorschlag | None = None
    """Kategorie nach den Regeln der Person; nur an eigenen Umsätzen ohne Kategorie."""
    gleicht: Gleicher | None = None
    """Nur an einer möglichen oder bestätigten Dublette."""
    begonnen_am: date | None = None
    gebuehr: Decimal | None = None
    vor_gebuehr: Decimal | None = None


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
class OhneKurs:
    """Was in einer Währung ohne Wechselkurs in den Summen der Liste fehlt."""

    waehrung: str
    eingaenge: Decimal
    ausgaenge: Decimal


@dataclass(frozen=True, slots=True)
class Zinsmonat:
    """Tägliche Zinsen eines Geldmarktfonds in einem Monat (Kap. 5.11, E-84)."""

    umsatz_ids: tuple[uuid.UUID, ...]
    betrag: Decimal
    gebuehren: Decimal


@dataclass(frozen=True, slots=True)
class Umsatzliste:
    """Eine Seite der Umsätze; ``eingaenge`` und ``ausgaenge`` summieren alle gebuchten der
    Auswahl, nicht nur die der Seite.

    Die Summen stehen in ``waehrung``: der des Kontos, wenn nur eines gewählt ist, sonst in Euro
    zum Kurs des Buchungstags (Kap. 5.9).
    """

    umsaetze: tuple[Umsatzdaten, ...]
    zinsmonate: tuple[Zinsmonat, ...]
    anzahl: int
    eintraege: int
    """Zeilen der Liste; danach richten sich die Seiten."""
    waehrung: str
    eingaenge: Decimal
    ausgaenge: Decimal
    umgerechnet: bool
    ohne_kurs: tuple[OhneKurs, ...]


# --- Schreiben --------------------------------------------------------------------------------


def neue_zeile(
    *,
    konto: Bankkonto,
    bund: Schluesselbund,
    angaben: Umsatzangaben,
    gleicht_id: uuid.UUID | None = None,
    import_id: uuid.UUID | None = None,
    position: int | None = None,
    nach_stand: bool = False,
) -> UmsatzZeile:
    """Umsatz ohne Buchung und noch nicht gespeichert; gebucht wird er mit ``buche_zeilen``. Gleicht
    er einem anderen, bleibt er so (Kap. 8)."""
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
        begonnen_am=angaben.begonnen_am,
        gebuehr=angaben.gebuehr,
    )
    setze_texte(bund, UMSATZ, zeile, angaben.texte())
    return zeile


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
    geprueft_betrag(angaben.betrag, konto.waehrung)
    if angaben.buchungstag > heute():
        raise EingabeUngueltigError(zukunftsmeldung("Der Buchungstag"))
    nach_stand = False
    genannt = gruppe_von(session, konto).konto  # Den Stand nennt die Bank für alle zusammen.
    if genannt.bekannt_offen and angaben.buchungstag == genannt.bekannt_am:
        if im_stand_enthalten is None:
            raise EingabeUngueltigError(frage_enthalten(angaben.buchungstag))
        nach_stand = not im_stand_enthalten
    zeile = neue_zeile(konto=konto, bund=bund, angaben=angaben, nach_stand=nach_stand)
    buche_zeilen(session, [Buchungsauftrag(konto, zeile)])
    session.add(zeile)
    session.flush()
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
    storniere_zeilen(session, [zeile])
    ziehe_anfang_nach(session, konto)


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
    storniere_zeilen(session, [zeile])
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
    neue = session.get_one(UmsatzZeile, neu)
    uebernimm_teile(session, zeile, neue)
    merkmal = lies_texte(bund, UMSATZ, zeile)["merkmal"]
    if isinstance(merkmal, str):  # Sonst käme die Zeile mit dem nächsten Auszug noch einmal.
        setze_texte(bund, UMSATZ, neue, {"merkmal": merkmal})
        neue.begonnen_am = zeile.begonnen_am
        neue.gebuehr = zeile.gebuehr if neue.betrag == zeile.betrag else None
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
    konto, zeile = _eigener(session, person, umsatz_id)
    for teil in teile:
        geprueft_betrag(teil.betrag, konto.waehrung)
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
    blick: Blick,
    *,
    umsatz_id: uuid.UUID,
    quelle: str,
    teile: Sequence[Teilzuordnung],
    euro_betrag: Decimal | None = None,
) -> None:
    """Eigenen Umsatz Zahlungen eines anderen Moduls zuordnen, nach Bestätigung (E-68, E-72).

    ``euro_betrag`` ist bei einem Konto in fremder Währung der Betrag laut Abrechnung (E-77).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person Konto oder Ziel nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``verknuepfe_zeile``.
    """
    konto, zeile = _eigener(blick.session, blick.person, umsatz_id)
    verknuepfe_zeile(blick, konto, zeile, quelle, teile, euro_betrag)


def bilde_umbuchung(
    session: Session,
    *,
    person: Person,
    umsatz_id: uuid.UUID,
    gegenumsatz_id: uuid.UUID,
    gebuehr: Gebuehr | None = None,
) -> None:
    """Zwei eigene Umsätze als Umbuchung verknüpfen, nach Bestätigung (E-68); bei verschiedenen
    Währungen als Umtausch, auf Wunsch mit Gebühr (E-77).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person eines der Konten nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``verbinde``.
    """
    eins = _eigener(session, person, umsatz_id)
    if gebuehr is not None:
        kategorie = eigene_kategorie(session, person, gebuehr.kategorie_id)
        if kategorie.richtung != Kategorierichtung.AUSGABE.value:
            msg = "Eine Gebühr ist eine Ausgabe. Wähle eine Kategorie für Ausgaben."
            raise EingabeUngueltigError(msg)
    verbinde(session, eins, _eigener(session, person, gegenumsatz_id), gebuehr)


def loese_zuordnung(session: Session, *, person: Person, umsatz_id: uuid.UUID) -> None:
    """Verknüpfung, Umbuchung oder Umschichtung lösen; danach ist der Umsatz wieder Einnahme oder
    Ausgabe.

    Eine Zahlung im anderen Modul bleibt.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn der Umsatz nicht zugeordnet ist.
    """
    _, zeile = _eigener(session, person, umsatz_id)
    if not loese_zeilen(session, [zeile], neu_buchen=True):
        msg = "Der Umsatz ist nicht zugeordnet. Lade die Seite neu."
        raise NichtMoeglichError(msg)


def ordne_als_umschichtung_ein(
    session: Session, *, person: Person, umsatz_ids: Sequence[uuid.UUID]
) -> None:
    """Eigene Umsätze als Umschichtung einordnen, alle oder keinen (Kap. 5.10, Nummer 15). Ihre
    Kategorien entfallen.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person ein Konto nicht ändern darf.
        NichtMoeglichError: wenn einer nicht gebucht oder schon zugeordnet ist.
    """
    zeilen: list[UmsatzZeile] = []
    for umsatz_id in dict.fromkeys(umsatz_ids):
        _, zeile = _eigener(session, person, umsatz_id)
        pruefe_frei(session, zeile)
        zeilen.append(zeile)
    schichte_um(session, zeilen)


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
        buche_zeilen(session, [Buchungsauftrag(konto, zeile)])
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
    zins = and_(
        Bankkonto.art == Kontotyp.GELDMARKTFONDS.value,
        UmsatzZeile.merkmal.is_not(None),
        UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        ~zugeordnet(),
    )
    auswahl = (
        select(UmsatzZeile, Bankkonto.eigentuemer_id, Bankkonto.waehrung, zins)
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
            or_(
                exists().where(
                    UmsatzKategorie.umsatz_id == UmsatzZeile.id,
                    UmsatzKategorie.kategorie_id == filter_.kategorie_id,
                ),
                mit_gebuehr_in(filter_.kategorie_id),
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
                Zugehoerigkeit.UMSCHICHTUNG: UmsatzZeile.umgeschichtet.is_(True),
            }[filter_.zugehoerigkeit]
        )
    if filter_.von is not None:
        auswahl = auswahl.where(UmsatzZeile.buchungstag >= filter_.von)
    if filter_.bis is not None:
        auswahl = auswahl.where(UmsatzZeile.buchungstag <= filter_.bis)
    gefunden = list(session.execute(auswahl))
    zinsen = {z.id for z, _, _, ist_zins in gefunden if ist_zins}
    zeilen = [(z, eigentuemer, w) for z, eigentuemer, w, _ in gefunden]
    if suche := " ".join((filter_.suche or "").split()).casefold():
        zeilen = [zeile for zeile in zeilen if _trifft(bund, zeile[0], suche)]
    kursbuch = _kursbuch(session, person, ((z, w) for z, _, w in zeilen))
    summen = _summen(
        kursbuch,
        [(z, w) for z, _, w in zeilen if z.stand == Umsatzstand.GEBUCHT.value],
        None
        if filter_.konto_id is None
        else session.scalar(
            select(Bankkonto.waehrung).where(
                Bankkonto.id == filter_.konto_id, konto_sichtbar(person)
            )
        ),
    )
    eintraege = _eintraege(zeilen, zinsen)
    gezeigt = eintraege[(seite - 1) * SEITE : seite * SEITE]
    ausschnitt = [zeile for eintrag in gezeigt for zeile in eintrag]
    return Umsatzliste(
        umsaetze=_mit_kategorien(
            session,
            person,
            bund,
            _mit_gleichen(
                session,
                bund,
                [
                    (
                        zeile,
                        umsatzdaten(
                            bund,
                            zeile,
                            eigen=eigentuemer == person.benutzer_id,
                            waehrung=waehrung,
                            kursbuch=kursbuch,
                        ),
                    )
                    for zeile, eigentuemer, waehrung in ausschnitt
                ],
            ),
        ),
        zinsmonate=tuple(
            Zinsmonat(
                umsatz_ids=tuple(z.id for z, _, _ in eintrag),
                betrag=sum((z.betrag for z, _, _ in eintrag), Decimal(0)),
                gebuehren=sum((z.gebuehr or Decimal(0) for z, _, _ in eintrag), Decimal(0)),
            )
            for eintrag in gezeigt
            if len(eintrag) > 1
        ),
        anzahl=len(zeilen),
        eintraege=len(eintraege),
        waehrung=summen.waehrung,
        eingaenge=summen.eingaenge,
        ausgaenge=summen.ausgaenge,
        umgerechnet=summen.umgerechnet,
        ohne_kurs=summen.ohne_kurs,
    )


_Zeile = tuple[UmsatzZeile, uuid.UUID, str]


def _eintraege(zeilen: Sequence[_Zeile], zinsen: Collection[uuid.UUID]) -> list[list[_Zeile]]:
    """Zeilen der Liste: jeder Umsatz für sich, nur die Zinsen eines Geldmarktfonds je Monat
    zusammen, an der Stelle des jüngsten (Kap. 5.11, E-84). Eine Seite zerreißt keinen Monat."""
    ergebnis: list[list[_Zeile]] = []
    monate: dict[tuple[uuid.UUID, date], list[_Zeile]] = {}
    for zeile in zeilen:
        umsatz = zeile[0]
        monat = (umsatz.bankkonto_id, umsatz.buchungstag.replace(day=1))
        if umsatz.id in zinsen and monat in monate:
            monate[monat].append(zeile)
            continue
        ergebnis.append([zeile])
        if umsatz.id in zinsen:
            monate[monat] = ergebnis[-1]
    return ergebnis


def _kursbuch(
    session: Session, person: Person, zeilen: Iterable[tuple[UmsatzZeile, str]]
) -> Kursbuch:
    return lade_kursbuch(
        session, person.benutzer_id, aelteste_tage((w, z.buchungstag) for z, w in zeilen)
    )


@dataclass(frozen=True, slots=True)
class _Summen:
    waehrung: str
    eingaenge: Decimal
    ausgaenge: Decimal
    umgerechnet: bool = False
    ohne_kurs: tuple[OhneKurs, ...] = ()


def _summen(
    kursbuch: Kursbuch, zeilen: Sequence[tuple[UmsatzZeile, str]], des_kontos: str | None
) -> _Summen:
    """Eingänge und Ausgänge in der Währung des Kontos, wenn nur eines gewählt ist, sonst in
    Euro."""
    if des_kontos is not None:
        betraege = [z.betrag for z, _ in zeilen]
        return _Summen(
            des_kontos,
            sum((b for b in betraege if b > 0), Decimal(0)),
            sum((b for b in betraege if b < 0), Decimal(0)),
        )
    ein, aus = Eurosumme(kursbuch), Eurosumme(kursbuch)
    for zeile, waehrung in zeilen:
        (ein if zeile.betrag > 0 else aus).nimm(zeile.betrag, waehrung, zeile.buchungstag)
    return _Summen(
        EURO,
        ein.betrag,
        aus.betrag,
        ein.umgerechnet or aus.umgerechnet,
        tuple(
            OhneKurs(w, ein.ohne_kurs.get(w, Decimal(0)), aus.ohne_kurs.get(w, Decimal(0)))
            for w in sorted(ein.ohne_kurs.keys() | aus.ohne_kurs.keys())
        ),
    )


def lies_umsaetze(blick: Blick, umsatz_ids: Sequence[uuid.UUID]) -> tuple[Umsatzdaten, ...]:
    """Umsätze eigener Konten in der genannten Reihenfolge."""
    zeilen = {
        z.id: (z, w)
        for z, w in blick.session.execute(
            select(UmsatzZeile, Bankkonto.waehrung)
            .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
            .where(
                UmsatzZeile.id.in_(umsatz_ids),
                Bankkonto.eigentuemer_id == blick.person.benutzer_id,
            )
        )
    }
    kursbuch = _kursbuch(blick.session, blick.person, zeilen.values())
    daten = [
        umsatzdaten(blick.bund, z, eigen=True, waehrung=w, kursbuch=kursbuch)
        for z, w in (zeilen[i] for i in umsatz_ids)
    ]
    return _mit_kategorien(blick.session, blick.person, blick.bund, daten)


def _mit_gleichen(
    session: Session, bund: Schluesselbund, daten: Sequence[tuple[UmsatzZeile, Umsatzdaten]]
) -> list[Umsatzdaten]:
    """An Dubletten ergänzen, welchem Umsatz sie gleichen; er steht am selben Konto oder in einem
    seiner Töpfe."""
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
        a = umsatzdaten(bund, anderer, eigen=d.eigen, waehrung=d.waehrung)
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
    vorgeschlagen = {k for k in vorschlaege.values() if k is not None}
    name = namen(session, bund, benannt | vorgeschlagen)
    return tuple(
        replace(
            d,
            kategorien=tuple(
                Umsatzteil(t.kategorie_id, name.get(t.kategorie_id), t.betrag)
                for t in teile.get(d.id, [])
            ),
            vorschlag=(_als_vorschlag(vorschlaege[d.id], name) if d.id in vorschlaege else None),
        )
        for d in daten
    )


def _als_vorschlag(
    kategorie_id: uuid.UUID | None, name: Mapping[uuid.UUID, str | None]
) -> Kategorievorschlag:
    return Kategorievorschlag(
        kategorie_id, None if kategorie_id is None else name.get(kategorie_id)
    )


def _trifft(bund: Schluesselbund, zeile: UmsatzZeile, suche: str) -> bool:
    ohne_leerraum = "".join(suche.split())
    for spalte, text in lies_texte(bund, UMSATZ, zeile).items():
        if spalte == "merkmal" or text is None or text is NICHT_LESBAR:
            continue
        if suche in " ".join(text.split()).casefold():
            return True
        if spalte == "gegen_iban" and ohne_leerraum in text.casefold():
            return True
    return False


def umsatzdaten(
    bund: Schluesselbund,
    zeile: UmsatzZeile,
    *,
    eigen: bool,
    waehrung: str,
    kursbuch: Kursbuch | None = None,
) -> Umsatzdaten:
    """``waehrung`` ist die des Kontos; ohne ``kursbuch`` fehlt der Betrag in Euro."""
    texte = lies_texte(bund, UMSATZ, zeile)
    lesbar = {s: None if t is NICHT_LESBAR else t for s, t in texte.items()}
    return Umsatzdaten(
        id=zeile.id,
        bankkonto_id=zeile.bankkonto_id,
        buchungstag=zeile.buchungstag,
        valuta=zeile.valuta,
        betrag=zeile.betrag,
        waehrung=waehrung,
        umrechnung=(
            None
            if kursbuch is None
            else kursbuch.rechne_um(zeile.betrag, waehrung, zeile.buchungstag)
        ),
        gegenueber=lesbar["gegenueber"],
        gegen_iban=lesbar["gegen_iban"],
        verwendungszweck=lesbar["verwendungszweck"],
        notiz=lesbar["notiz"],
        nicht_lesbar=NICHT_LESBAR in texte.values(),
        herkunft=Herkunft(zeile.herkunft),
        stand=Umsatzstand(zeile.stand),
        eigen=eigen,
        begonnen_am=zeile.begonnen_am,
        gebuehr=zeile.gebuehr,
        vor_gebuehr=None if zeile.gebuehr is None else zeile.betrag + zeile.gebuehr,
    )
