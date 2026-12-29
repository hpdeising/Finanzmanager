# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursabruf einer Person einrichten, Wertpapiere zuordnen (Fachkonzept Kap. 4.5, 11.1; E-73).

Standardmäßig aus: Es gibt die Zeile nur, solange der Abruf eingeschaltet ist. Jede Person
richtet ihn nur für sich ein. Der API-Schlüssel verlässt dieses Modul nur in ``Quellenzugang``,
für die Dauer eines Abrufs. Keine Funktion hier prüft das Passwort oder committet; das tut der
Aufrufer.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, cast

from sqlalchemy import Table, delete, select
from sqlalchemy.orm import Session

from app.kern.geld import EURO
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.sicherheit.zugangsdaten import REGISTER as ZUGANGSDATEN
from app.kern.texte import NICHT_LESBAR, lies_text, lies_texte, setze_texte, verschluessele_text
from app.kern.wechselkurse import ZUSTIMMUNG_FEHLT, hat_zugestimmt
from app.module.depot.bestand import Wertpapierart
from app.module.depot.db import (
    KURSKENNUNG,
    KURSQUELLE,
    KurskennungZeile,
    KursquelleZeile,
    Quellenart,
)
from app.module.depot.depots import (
    AbgerufeneKurse,
    abgerufene_kurse,
    eigenes_wertpapier,
    entferne_abgerufene_kurse,
)
from app.module.depot.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.depot.kursabruf import eodhd, offen
from app.module.depot.kursabruf.eigene import pruefe_fundstelle, pruefe_vorlage
from app.module.depot.kursabruf.fehler import KursabrufError
from app.module.depot.kursabruf.quelle import Fundstellen, Quellenzugang
from app.module.depot.kursabruf.umrechnung import gepruefte_waehrung

HOECHSTLAENGE_SCHLUESSEL: Final = 4000
HOECHSTLAENGE_KENNUNG: Final = 100
HOECHSTLAENGE_NAME: Final = 300
NICHT_EINGERICHTET: Final = "Der Kursabruf ist nicht eingeschaltet."
SCHLUESSEL_NICHT_LESBAR: Final = (
    "Der gespeicherte Zugang ist nicht lesbar. Entferne den Kursabruf und richte ihn neu ein."
)

ZUGANGSDATEN.melde_an(cast("Table", KursquelleZeile.__table__))


@dataclass(frozen=True, slots=True)
class Quellenangaben:
    """Was die Person beim Einschalten eingibt."""

    quelle: Quellenart
    adresse: str | None = field(default=None, repr=False)
    schluessel: str | None = field(default=None, repr=False)
    fundstellen: Fundstellen | None = None


@dataclass(frozen=True, slots=True)
class Kennungsangaben:
    """Kennung eines Wertpapiers und seine Währung, wie „Kurs testen“ sie gezeigt hat. Die
    Kennung fehlt, wenn eine eigene Adresse mit der ISIN auskommt (E-75)."""

    kennung: str | None = field(repr=False)
    waehrung: str
    name: str | None = field(default=None, repr=False)
    boersenplatz: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.kennung is not None:
            object.__setattr__(self, "kennung", gepruefte_kennung(self.kennung))
        for name in ("name", "boersenplatz"):
            text = " ".join((getattr(self, name) or "").split())[:HOECHSTLAENGE_NAME]
            object.__setattr__(self, name, text or None)
        try:
            object.__setattr__(self, "waehrung", gepruefte_waehrung(self.waehrung))
        except KursabrufError as fehler:
            raise EingabeUngueltigError(str(fehler)) from None


@dataclass(frozen=True, slots=True)
class AntwortZuKursen:
    """Was bei einer geänderten Zuordnung mit den abgerufenen Kursen geschieht (E-81)."""

    entfernen: bool
    kurse: int
    """Ihre Zahl aus der Frage; stimmt sie nicht mehr, gilt die Antwort nicht."""


@dataclass(frozen=True, slots=True)
class Kennung:
    """Gespeicherte Zuordnung; nicht lesbare Texte fehlen."""

    kennung: str | None = field(repr=False)
    name: str | None = field(repr=False)
    boersenplatz: str | None = field(repr=False)
    waehrung: str


def gepruefte_kennung(eingabe: str) -> str:
    """Raises:
    EingabeUngueltigError: wenn sie leer, zu lang oder nicht druckbar ist.
    """
    kennung = eingabe.strip()
    if not kennung or len(kennung) > HOECHSTLAENGE_KENNUNG or not kennung.isprintable():
        msg = f"Bitte eine Kennung mit höchstens {HOECHSTLAENGE_KENNUNG} Zeichen angeben."
        raise EingabeUngueltigError(msg)
    return kennung


def gepruefter_begriff(eingabe: str) -> str:
    """Suchbegriff: ISIN, Börsenkürzel oder Name (E-81).

    Raises:
        EingabeUngueltigError: wenn er leer, zu lang oder nicht druckbar ist.
    """
    begriff = " ".join(eingabe.split())
    if not begriff or len(begriff) > HOECHSTLAENGE_KENNUNG or not begriff.isprintable():
        msg = f"Bitte höchstens {HOECHSTLAENGE_KENNUNG} Zeichen eingeben, etwa ein Kürzel."
        raise EingabeUngueltigError(msg)
    return begriff


def _gepruefter_schluessel(eingabe: str | None) -> str | None:
    schluessel = (eingabe or "").strip()
    if not schluessel:
        return None
    sichtbar = schluessel.isascii() and schluessel.isprintable() and " " not in schluessel
    if not sichtbar or len(schluessel) > HOECHSTLAENGE_SCHLUESSEL:
        msg = (
            "Der API-Schlüssel enthält Zeichen, die dort nicht vorkommen, oder ist zu lang. "
            "Kopiere ihn noch einmal vom Anbieter."
        )
        raise EingabeUngueltigError(msg)
    return schluessel


def _gepruefte_fundstellen(stellen: Fundstellen | None) -> Fundstellen:
    if stellen is None:
        msg = "Bitte angeben, wo Datum, Kurs und Währung in der Antwort stehen."
        raise EingabeUngueltigError(msg)
    try:
        geprueft = Fundstellen(
            pruefe_fundstelle(stellen.tag, "Datum"),
            pruefe_fundstelle(stellen.kurs, "Kurs"),
            pruefe_fundstelle(stellen.waehrung, "Währung"),
        )
    except ValueError as fehler:
        raise EingabeUngueltigError(str(fehler)) from None
    if ("*" in geprueft.tag.split(".")) != ("*" in geprueft.kurs.split(".")):
        msg = (
            "Datum und Kurs brauchen beide ein * oder beide keines. Passe eine der beiden "
            "Angaben an."
        )
        raise EingabeUngueltigError(msg)
    return geprueft


def _geprueft(angaben: Quellenangaben) -> Quellenangaben:
    schluessel = _gepruefter_schluessel(angaben.schluessel)
    if angaben.quelle is Quellenart.EODHD:
        if angaben.adresse is not None or angaben.fundstellen is not None:
            msg = "Adresse und Fundstellen gehören nur zu „Eigene Adresse“. Lass diese Felder leer."
            raise EingabeUngueltigError(msg)
        if schluessel is None:
            msg = "Bitte den API-Schlüssel eingeben."
            raise EingabeUngueltigError(msg)
        return Quellenangaben(angaben.quelle, schluessel=schluessel)
    try:
        adresse = pruefe_vorlage(angaben.adresse or "")
    except ValueError as fehler:
        raise EingabeUngueltigError(str(fehler)) from None
    if "{schluessel}" in adresse and schluessel is None:
        msg = "Die Adresse enthält {schluessel}; bitte auch den API-Schlüssel eingeben."
        raise EingabeUngueltigError(msg)
    return Quellenangaben(
        angaben.quelle, adresse, schluessel, _gepruefte_fundstellen(angaben.fundstellen)
    )


def schalte_ein(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Quellenangaben,
    zeitpunkt: datetime,
) -> KursquelleZeile:
    """Kursabruf einschalten oder Quelle, Adresse und Schlüssel ersetzen.

    Der Stand des letzten Abrufs beginnt neu, damit die neue Quelle noch heute gefragt wird.

    Raises:
        EingabeUngueltigError: wenn eine Angabe fehlt oder nicht passt.
    """
    geprueft = _geprueft(angaben)
    zeile = session.get(KursquelleZeile, benutzer_id)
    if zeile is None:
        zeile = KursquelleZeile(benutzer_id=benutzer_id, angelegt_am=zeitpunkt)
        session.add(zeile)
    zeile.quelle = geprueft.quelle.value
    zeile.schluesselversion = bund.version
    zeile.adresse = _verschluesselt(bund, "adresse", benutzer_id, geprueft.adresse)
    zeile.schluessel = _verschluesselt(bund, "schluessel", benutzer_id, geprueft.schluessel)
    _setze_fundstellen(zeile, geprueft.fundstellen)
    zeile.abruf_tag = zeile.abruf_am = zeile.abruf_ergebnis = None
    zeile.abruf_offen = 0
    zeile.geaendert_am = zeitpunkt
    session.flush()
    return zeile


def _verschluesselt(
    bund: Schluesselbund, spalte: str, benutzer_id: uuid.UUID, text: str | None
) -> bytes | None:
    if text is None:
        return None
    return verschluessele_text(bund.dek, KURSQUELLE, spalte, benutzer_id, bund.version, text)


def _setze_fundstellen(zeile: KursquelleZeile, stellen: Fundstellen | None) -> None:
    zeile.pfad_tag = None if stellen is None else stellen.tag
    zeile.pfad_kurs = None if stellen is None else stellen.kurs
    zeile.pfad_waehrung = None if stellen is None else stellen.waehrung


def aendere_fundstellen(
    session: Session, *, benutzer_id: uuid.UUID, fundstellen: Fundstellen, zeitpunkt: datetime
) -> KursquelleZeile:
    """Raises:
    NichtMoeglichError: ohne eingeschalteten Abruf von einer eigenen Adresse.
    EingabeUngueltigError: wenn eine Fundstelle nicht passt.
    """
    zeile = session.get(KursquelleZeile, benutzer_id)
    if zeile is None or zeile.quelle != Quellenart.EIGENE.value:
        msg = "Fundstellen gibt es nur bei „Eigene Adresse“. Lass diese Felder leer."
        raise NichtMoeglichError(msg)
    _setze_fundstellen(zeile, _gepruefte_fundstellen(fundstellen))
    zeile.geaendert_am = zeitpunkt
    session.flush()
    return zeile


def entferne(session: Session, benutzer_id: uuid.UUID) -> None:
    """Schlüssel und Einstellungen löschen; Kurse und Kennungen bleiben."""
    session.execute(delete(KursquelleZeile).where(KursquelleZeile.benutzer_id == benutzer_id))


def zugang_der_person(
    session: Session, benutzer_id: uuid.UUID, bund: Schluesselbund
) -> Quellenzugang:
    """Wohin und womit der Kursabruf der Person geht.

    Raises:
        NichtMoeglichError: wenn er nicht eingeschaltet ist oder sich nicht öffnen lässt.
    """
    zeile = session.get(KursquelleZeile, benutzer_id)
    if zeile is None:
        raise NichtMoeglichError(NICHT_EINGERICHTET)
    adresse, schluessel = (
        lies_text(bund, KURSQUELLE, spalte, benutzer_id, zeile.schluesselversion, inhalt)
        for spalte, inhalt in (("adresse", zeile.adresse), ("schluessel", zeile.schluessel))
    )
    if adresse is NICHT_LESBAR or schluessel is NICHT_LESBAR:
        raise NichtMoeglichError(SCHLUESSEL_NICHT_LESBAR)
    return Quellenzugang(
        quelle=Quellenart(zeile.quelle),
        adresse=adresse or eodhd.ADRESSE,
        schluessel=schluessel,
        fundstellen=fundstellen_von(zeile),
        ezb=hat_zugestimmt(session, benutzer_id),
    )


def fundstellen_von(zeile: KursquelleZeile) -> Fundstellen | None:
    if zeile.pfad_tag is None or zeile.pfad_kurs is None or zeile.pfad_waehrung is None:
        return None
    return Fundstellen(zeile.pfad_tag, zeile.pfad_kurs, zeile.pfad_waehrung)


# --- Kennungen ----------------------------------------------------------------------------------


def _kennungszeile(
    session: Session, wertpapier_id: uuid.UUID, quelle: Quellenart
) -> KurskennungZeile | None:
    return session.scalars(
        select(KurskennungZeile).where(
            KurskennungZeile.wertpapier_id == wertpapier_id,
            KurskennungZeile.quelle == quelle.value,
        )
    ).one_or_none()


def ordne_zu(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    wertpapier_id: uuid.UUID,
    quelle: Quellenart,
    angaben: Kennungsangaben,
    antwort: AntwortZuKursen | None = None,
) -> AbgerufeneKurse | None:
    """Kennung eines eigenen Wertpapiers bei der Quelle setzen; eine vorhandene wird ersetzt.

    Ändern sich Kennung, Währung oder Quelle, gehören abgerufene Kurse vielleicht zu einem anderen
    Papier (Kap. 5.7, E-81). Gibt es welche und passt ``antwort`` nicht zu ihrer Zahl, speichert
    die Funktion nichts und liefert Zahl und Zeitraum, sonst ``None``.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
        NichtMoeglichError: bei einer Anleihe und bei fremder Währung ohne Zustimmung zu den
            Wechselkursen.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id, sperren=True)
    if papier.art == Wertpapierart.ANLEIHE.value:
        msg = (
            "Für Anleihen gibt es keinen Kursabruf, weil dort Kurse in Prozent gelten. Trage den "
            "Kurs von Hand ein."
        )
        raise NichtMoeglichError(msg)
    if angaben.waehrung != EURO and not hat_zugestimmt(session, person.benutzer_id):
        raise NichtMoeglichError(ZUSTIMMUNG_FEHLT)
    zeile = _kennungszeile(session, papier.id, quelle)
    gleich = (
        zeile is not None
        and zeile.waehrung == angaben.waehrung
        and lies_texte(bund, KURSKENNUNG, zeile)["kennung"] == angaben.kennung
    )
    vorhanden = abgerufene_kurse(session, papier.id)
    if vorhanden.kurse and not (gleich and antwort is None):
        if antwort is None or antwort.kurse != vorhanden.kurse:
            return vorhanden
        if antwort.entfernen:
            entferne_abgerufene_kurse(session, papier.id)
    if zeile is None:
        zeile = KurskennungZeile(id=uuid.uuid4(), wertpapier_id=papier.id, quelle=quelle.value)
        session.add(zeile)
    texte = {
        "kennung": angaben.kennung,
        "name": angaben.name,
        "boersenplatz": angaben.boersenplatz,
    }
    setze_texte(bund, KURSKENNUNG, zeile, texte)
    zeile.schluesselversion = bund.version  # auch ohne Texte, wenn nur die Währung gespeichert ist
    zeile.waehrung = angaben.waehrung
    session.flush()
    return None


def loesche_zuordnung(
    session: Session, *, person: Person, wertpapier_id: uuid.UUID, quelle: Quellenart
) -> None:
    """Raises:
    UnbekanntError: wenn es das Wertpapier oder die Zuordnung nicht gibt.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    zeile = _kennungszeile(session, papier.id, quelle)
    if zeile is None:
        raise UnbekanntError(str(wertpapier_id))
    offen.verwirf(session, papier.id)
    session.delete(zeile)
    session.flush()


def kennungen(
    session: Session,
    *,
    bund: Schluesselbund,
    quelle: Quellenart,
    wertpapier_ids: Iterable[uuid.UUID],
) -> dict[uuid.UUID, Kennung]:
    """Zuordnungen zu den genannten eigenen Wertpapieren."""
    ergebnis: dict[uuid.UUID, Kennung] = {}
    for zeile in session.scalars(
        select(KurskennungZeile).where(
            KurskennungZeile.quelle == quelle.value,
            KurskennungZeile.wertpapier_id.in_(list(wertpapier_ids)),
        )
    ):
        texte = lies_texte(bund, KURSKENNUNG, zeile)
        kennung, name, platz = (
            None if texte[s] is NICHT_LESBAR else cast("str | None", texte[s])
            for s in ("kennung", "name", "boersenplatz")
        )
        ergebnis[zeile.wertpapier_id] = Kennung(kennung, name, platz, zeile.waehrung)
    return ergebnis
