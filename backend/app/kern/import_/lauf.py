# SPDX-License-Identifier: AGPL-3.0-or-later
"""Importläufe speichern, Duplikate erkennen, Zeilen als gebucht markieren (Kap. 8).

Ablauf nach Kap. 8: Datei hochladen (``importiere``), Zahlungskandidaten erkennen, Duplikate
erkennen (``kandidaten``), Zuordnungsvorschlag und Bestätigung im Modul. Erst nach der
Bestätigung bucht das Modul je Akte eine Zahlung und meldet die Buchungen mit
``markiere_gebucht`` zurück. ``schliesse_ab`` verwirft danach alle Zeilen ohne Buchung
(Datenminimierung). Ohne Bestätigung wird nichts gebucht; der Kern bucht selbst nie.

Ein offener Lauf gilt ``ABSCHLUSS_NACH`` nach seiner Anlage als abgeschlossen (Entscheidung
vom 29.11.2026). Geprüft wird bei jedem Zugriff auf Läufe des Haushalts und vor jeder
Buchung; einen Hintergrunddienst braucht es dafür nicht.

Keine Funktion committet; das entscheidet der Aufrufer. Meldungen nennen nie Werte aus der
Datei (CLAUDE.md, Datenschutz).
"""

import codecs
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session, aliased

from app.kern.geld import EURO
from app.kern.import_.camt053 import lies_camt053
from app.kern.import_.csv_profil import CsvProfil, lies_csv
from app.kern.import_.modelle import (
    CsvProfilZeile,
    Format,
    ImportLauf,
    ImportZeile,
    ImportZeileBuchung,
    Zeilenstatus,
)
from app.kern.import_.tabelle import Dateiinhalt, oeffne
from app.kern.import_.umsatz import (
    WERTSTELLUNG_VORGABE,
    ImportUngueltigError,
    Umsatz,
    WertstellungAus,
    duplikat_schluessel,
    iban_normiert,
    wertstellung,
)
from app.kern.ledger import EXTERNE_MITTEL, STORNO, Buchung, Konto, Posting
from app.kern.sicherheit.person import Person, aktive_benutzer


class ProfilUnbekanntError(LookupError):
    """Das CSV-Profil gibt es im Haushalt nicht."""


class ProfilUngueltigError(ValueError):
    """Das CSV-Profil ist ungültig."""


class ProfilVorhandenError(ProfilUngueltigError):
    """Ein CSV-Profil mit diesem Namen gibt es im Haushalt schon."""


class LaufUnbekanntError(LookupError):
    """Den Importlauf gibt es im Haushalt nicht."""


class ZeileUnbekanntError(LookupError):
    """Die Importzeile gibt es im Haushalt nicht."""


class LaufAbgeschlossenError(ValueError):
    """Der Importlauf ist abgeschlossen und nimmt keine Buchung mehr an."""


class ZeileNichtBuchbarError(ValueError):
    """Die Zeile lässt sich nicht als gebucht markieren; die Meldung nennt den Grund."""


@dataclass(frozen=True, slots=True)
class Kandidat:
    """Zeile eines Laufs mit dem Ergebnis der Duplikaterkennung (Kap. 8, Schritt 3)."""

    zeile: ImportZeile
    duplikat: bool


# --- CSV-Profile ------------------------------------------------------------------------------


def speichere_profil(session: Session, *, haushalt_id: uuid.UUID, profil: CsvProfil) -> uuid.UUID:
    """CSV-Profil für den Haushalt speichern; liefert seine ID.

    Raises:
        ProfilVorhandenError: wenn der Name im Haushalt schon vergeben ist.
        ProfilUngueltigError: bei unbekannter Kodierung oder Trennzeichen, die nicht genau ein
            Zeichen sind.
    """
    _pruefe_profil(profil)
    vorhanden = session.scalar(
        select(CsvProfilZeile.id).where(
            CsvProfilZeile.haushalt_id == haushalt_id, CsvProfilZeile.name == profil.name
        )
    )
    if vorhanden is not None:
        msg = "Ein CSV-Profil mit diesem Namen gibt es schon."
        raise ProfilVorhandenError(msg)
    zeile = CsvProfilZeile(
        haushalt_id=haushalt_id,
        name=profil.name,
        spalte_buchungstag=profil.spalte_buchungstag,
        spalte_betrag=profil.spalte_betrag,
        spalten_verwendungszweck=list(profil.spalten_verwendungszweck),
        spalte_valuta=profil.spalte_valuta,
        spalte_gegen_name=profil.spalte_gegen_name,
        spalte_gegen_iban=profil.spalte_gegen_iban,
        spalte_saldo=profil.spalte_saldo,
        spalte_waehrung=profil.spalte_waehrung,
        spalte_konto=profil.spalte_konto,
        trennzeichen=profil.trennzeichen,
        kodierung=profil.kodierung,
        datumsformat=profil.datumsformat,
        dezimaltrennzeichen=profil.dezimaltrennzeichen,
        tausendertrennzeichen=profil.tausendertrennzeichen,
        kopfzeilen_ueberspringen=profil.kopfzeilen_ueberspringen,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def _pruefe_profil(profil: CsvProfil) -> None:
    if not profil.name.strip():
        msg = "Ein CSV-Profil braucht einen Namen."
        raise ProfilUngueltigError(msg)
    einzeln = [profil.trennzeichen, profil.dezimaltrennzeichen]
    if profil.tausendertrennzeichen is not None:
        einzeln.append(profil.tausendertrennzeichen)
    if any(len(zeichen) != 1 for zeichen in einzeln):
        msg = "Trennzeichen sind genau ein Zeichen."
        raise ProfilUngueltigError(msg)
    if profil.kopfzeilen_ueberspringen < 0:
        msg = "Die Zahl der übersprungenen Kopfzeilen ist nicht negativ."
        raise ProfilUngueltigError(msg)
    try:
        codecs.lookup(profil.kodierung)
    except LookupError as fehler:
        msg = "Unbekannte Kodierung."
        raise ProfilUngueltigError(msg) from fehler


def profile(session: Session, haushalt_id: uuid.UUID) -> list[tuple[uuid.UUID, CsvProfil]]:
    """CSV-Profile des Haushalts mit ihrer ID, nach Namen sortiert."""
    zeilen = session.scalars(
        select(CsvProfilZeile)
        .where(CsvProfilZeile.haushalt_id == haushalt_id)
        .order_by(CsvProfilZeile.name)
    ).all()
    return [(zeile.id, _als_profil(zeile)) for zeile in zeilen]


def profil(session: Session, haushalt_id: uuid.UUID, profil_id: uuid.UUID) -> CsvProfil:
    """Ein CSV-Profil des Haushalts.

    Raises:
        ProfilUnbekanntError: wenn es das Profil im Haushalt nicht gibt.
    """
    zeile = session.get(CsvProfilZeile, profil_id)
    if zeile is None or zeile.haushalt_id != haushalt_id:
        raise ProfilUnbekanntError(str(profil_id))
    return _als_profil(zeile)


def loesche_profil(session: Session, haushalt_id: uuid.UUID, profil_id: uuid.UUID) -> None:
    """CSV-Profil löschen; Läufe behalten den Namen des Profils.

    Raises:
        ProfilUnbekanntError: wenn es das Profil im Haushalt nicht gibt.
    """
    zeile = session.get(CsvProfilZeile, profil_id)
    if zeile is None or zeile.haushalt_id != haushalt_id:
        raise ProfilUnbekanntError(str(profil_id))
    session.delete(zeile)
    session.flush()


def _als_profil(zeile: CsvProfilZeile) -> CsvProfil:
    return CsvProfil(
        name=zeile.name,
        spalte_buchungstag=zeile.spalte_buchungstag,
        spalte_betrag=zeile.spalte_betrag,
        spalten_verwendungszweck=tuple(zeile.spalten_verwendungszweck),
        spalte_valuta=zeile.spalte_valuta,
        spalte_gegen_name=zeile.spalte_gegen_name,
        spalte_gegen_iban=zeile.spalte_gegen_iban,
        spalte_saldo=zeile.spalte_saldo,
        spalte_waehrung=zeile.spalte_waehrung,
        spalte_konto=zeile.spalte_konto,
        trennzeichen=zeile.trennzeichen,
        kodierung=zeile.kodierung,
        datumsformat=zeile.datumsformat,
        dezimaltrennzeichen=zeile.dezimaltrennzeichen,
        tausendertrennzeichen=zeile.tausendertrennzeichen,
        kopfzeilen_ueberspringen=zeile.kopfzeilen_ueberspringen,
    )


# --- Läufe ------------------------------------------------------------------------------------


def lies_datei(daten: Dateiinhalt, dateiformat: Format, profil: CsvProfil | None) -> list[Umsatz]:
    """Umsätze einer Datei; CSV und Excel brauchen ein Profil, CAMT.053 keins.

    Raises:
        ImportUngueltigError: wenn sich die Datei nicht lesen lässt oder das Profil nicht passt.
    """
    if dateiformat is Format.CSV:
        if profil is None:
            msg = "Ein CSV-Import braucht ein Profil."
            raise ImportUngueltigError(msg)
        return lies_csv(daten, profil)
    datei = oeffne(daten)
    if datei.mappe is not None:
        msg = "Das ist eine Excel-Datei. Wähle als Format „CSV oder Excel“ und ein CSV-Profil."
        raise ImportUngueltigError(msg)
    if profil is not None:
        msg = "Ein CAMT.053-Import nutzt kein CSV-Profil."
        raise ImportUngueltigError(msg)
    return lies_camt053(datei.daten)


def importiere(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    benutzer_id: uuid.UUID,
    umsaetze: Sequence[Umsatz],
    dateiformat: Format,
    profil_name: str | None,
    wertstellung_aus: WertstellungAus = WERTSTELLUNG_VORGABE,
) -> ImportLauf:
    """Lauf anlegen und seine Zahlungskandidaten speichern (Kap. 8, Schritte 1 bis 3).

    Gespeichert werden nur Kandidaten, also Belastungen, die keine Rückbuchung sind;
    Gutschriften und Rückbuchungen nie (Datenminimierung). Die Wertstellung folgt der
    Einstellung; Voreinstellung ist der Buchungstag (E-39).

    Raises:
        ImportUngueltigError: wenn bei einem Kandidaten das gewählte Datum fehlt oder ein Umsatz
            nicht in Euro ist (E-77). Dann wird nichts gespeichert und nichts geschätzt (E-39).
    """
    if (dateiformat is Format.CSV) != (profil_name is not None):
        msg = "Den Namen eines Profils hat genau ein CSV-Import."
        raise ImportUngueltigError(msg)
    if any(umsatz.waehrung not in (None, EURO) for umsatz in umsaetze):
        msg = (
            "Die Datei enthält Umsätze in fremder Währung. Zahlungen auf Akten gibt es nur in"
            " Euro. Lies die Datei in ein eigenes Konto ein."
        )
        raise ImportUngueltigError(msg)
    kandidaten = [umsatz for umsatz in umsaetze if umsatz.ist_kandidat]
    daten: list[date] = []
    for nummer, umsatz in enumerate(kandidaten, start=1):
        try:
            daten.append(wertstellung(umsatz, wertstellung_aus))
        except ImportUngueltigError as fehler:
            msg = f"Belastung Nr. {nummer}: {fehler}"
            raise ImportUngueltigError(msg) from fehler
    lauf = ImportLauf(
        haushalt_id=haushalt_id,
        benutzer_id=benutzer_id,
        format=dateiformat.value,
        profil_name=profil_name,
        wertstellung_aus=wertstellung_aus.value,
        umsaetze_gelesen=len(umsaetze),
    )
    session.add(lauf)
    session.flush()
    for position, (umsatz, datum) in enumerate(zip(kandidaten, daten, strict=True), start=1):
        session.add(
            ImportZeile(
                lauf_id=lauf.id,
                haushalt_id=haushalt_id,
                position=position,
                datum=datum,
                buchungstag=umsatz.buchungstag,
                valuta=umsatz.valuta,
                betrag=umsatz.betrag,
                gegen_name=umsatz.gegen_name,
                gegen_iban=iban_normiert(umsatz.gegen_iban),
                verwendungszweck=umsatz.verwendungszweck,
                schluessel=duplikat_schluessel(umsatz, datum),
            )
        )
    session.flush()
    return lauf


# Produkteinstellung (Entscheidung vom 29.11.2026), keine Rechtsfrist und kein Stammdatum.
ABSCHLUSS_NACH: Final = timedelta(days=7)


def schliesse_abgelaufene_ab(session: Session, haushalt_id: uuid.UUID) -> None:
    """Offene Läufe des Haushalts abschließen, die ``ABSCHLUSS_NACH`` alt sind (Kap. 8).

    Wie beim ausdrücklichen Abschluss werden ihre offenen Zeilen verworfen. Als Zeitpunkt des
    Abschlusses gilt ``angelegt_am + ABSCHLUSS_NACH``, unabhängig davon, wann geprüft wird.
    Ein neuer Lauf schließt ältere nicht ab.
    """
    abgelaufen = list(
        session.scalars(
            select(ImportLauf.id)
            .where(
                ImportLauf.haushalt_id == haushalt_id,
                ImportLauf.abgeschlossen_am.is_(None),
                ImportLauf.angelegt_am + ABSCHLUSS_NACH <= func.now(),
            )
            .with_for_update()
        )
    )
    if not abgelaufen:
        return
    session.execute(
        delete(ImportZeile).where(
            ImportZeile.lauf_id.in_(abgelaufen), ImportZeile.status == Zeilenstatus.OFFEN.value
        )
    )
    session.execute(
        update(ImportLauf)
        .where(ImportLauf.id.in_(abgelaufen))
        .values(abgeschlossen_am=ImportLauf.angelegt_am + ABSCHLUSS_NACH)
        .execution_options(synchronize_session="fetch")
    )


def laeufe(session: Session, haushalt_id: uuid.UUID) -> list[ImportLauf]:
    """Läufe des Haushalts, der neueste zuerst."""
    schliesse_abgelaufene_ab(session, haushalt_id)
    return list(
        session.scalars(
            select(ImportLauf)
            .where(ImportLauf.haushalt_id == haushalt_id)
            .order_by(ImportLauf.angelegt_am.desc(), ImportLauf.id)
        ).all()
    )


def lauf(session: Session, haushalt_id: uuid.UUID, lauf_id: uuid.UUID) -> ImportLauf:
    """Ein Lauf des Haushalts.

    Raises:
        LaufUnbekanntError: wenn es den Lauf im Haushalt nicht gibt.
    """
    schliesse_abgelaufene_ab(session, haushalt_id)
    gefunden = session.get(ImportLauf, lauf_id)
    if gefunden is None or gefunden.haushalt_id != haushalt_id:
        raise LaufUnbekanntError(str(lauf_id))
    return gefunden


def _sieht(session: Session, person: Person, benutzer_id: uuid.UUID) -> bool:
    aktiv = benutzer_id in aktive_benutzer(session, person.haushalt_id)
    return person.sieht_angelegtes(benutzer_id, angelegt_von_aktiv=aktiv)


def sichtbare_laeufe(session: Session, person: Person) -> list[ImportLauf]:
    """Läufe, die die Person sieht: eigene; fremde nur außerhalb von ``haushalt_getrennt`` und
    nur von aktiven Benutzern (Kap. 11.1, Rechte; Entscheidung vom 14.12.2026, E-54)."""
    aktive = aktive_benutzer(session, person.haushalt_id)
    return [
        g
        for g in laeufe(session, person.haushalt_id)
        if person.sieht_angelegtes(g.benutzer_id, angelegt_von_aktiv=g.benutzer_id in aktive)
    ]


def sichtbarer_lauf(session: Session, person: Person, lauf_id: uuid.UUID) -> ImportLauf:
    """Ein Lauf, den die Person sieht; einen fremden meldet er wie einen fehlenden.

    Raises:
        LaufUnbekanntError: wenn es den Lauf nicht gibt oder die Person ihn nicht sieht.
    """
    gefunden = lauf(session, person.haushalt_id, lauf_id)
    if not _sieht(session, person, gefunden.benutzer_id):
        raise LaufUnbekanntError(str(lauf_id))
    return gefunden


def sichtbare_zeile(session: Session, person: Person, zeile_id: uuid.UUID) -> ImportZeile:
    """Eine Zeile aus einem Lauf, den die Person sieht.

    Raises:
        ZeileUnbekanntError: wenn es die Zeile nicht gibt oder die Person ihren Lauf nicht sieht.
    """
    gefunden = session.get(ImportZeile, zeile_id)
    if gefunden is None or gefunden.haushalt_id != person.haushalt_id:
        raise ZeileUnbekanntError(str(zeile_id))
    eigner = session.scalar(select(ImportLauf.benutzer_id).where(ImportLauf.id == gefunden.lauf_id))
    if eigner is None or not _sieht(session, person, eigner):
        raise ZeileUnbekanntError(str(zeile_id))
    return gefunden


def kandidaten(session: Session, lauf: ImportLauf) -> list[Kandidat]:
    """Zeilen eines Laufs in der Reihenfolge der Datei, mit Duplikaterkennung (Kap. 8).

    Eine offene Zeile ist ein Duplikat, wenn ihr Schlüssel im Haushalt schon gebucht ist oder
    eine frühere Zeile desselben Laufs denselben Schlüssel hat. Das Ergebnis wird berechnet,
    nicht gespeichert: Es ändert sich, sobald eine andere Zeile gebucht wird. Ein Duplikat
    wird nur markiert, nie verworfen; ob es gebucht wird, entscheidet der Nutzer, denn zwei
    gleiche Raten am selben Tag an denselben Gläubiger sind möglich (Entscheidung vom
    26.11.2026).
    """
    andere = aliased(ImportZeile)
    gebucht = exists().where(
        andere.haushalt_id == ImportZeile.haushalt_id,
        andere.schluessel == ImportZeile.schluessel,
        andere.status == Zeilenstatus.GEBUCHT.value,
    )
    frueher = exists().where(
        andere.lauf_id == ImportZeile.lauf_id,
        andere.schluessel == ImportZeile.schluessel,
        andere.position < ImportZeile.position,
    )
    zeilen = session.execute(
        select(ImportZeile, ImportZeile.status == Zeilenstatus.OFFEN.value, gebucht | frueher)
        .where(ImportZeile.lauf_id == lauf.id)
        .order_by(ImportZeile.position)
    ).all()
    return [Kandidat(zeile, offen and doppelt) for zeile, offen, doppelt in zeilen]


def schliesse_ab(session: Session, haushalt_id: uuid.UUID, lauf_id: uuid.UUID) -> ImportLauf:
    """Lauf abschließen: Zeilen ohne Buchung verwerfen (Kap. 8, Datenminimierung).

    Ein schon abgeschlossener Lauf bleibt unverändert.

    Raises:
        LaufUnbekanntError: wenn es den Lauf im Haushalt nicht gibt.
    """
    gesperrt = _gesperrter_lauf(session, haushalt_id, lauf_id)
    if gesperrt.abgeschlossen_am is not None:
        return gesperrt
    session.execute(
        delete(ImportZeile).where(
            ImportZeile.lauf_id == lauf_id, ImportZeile.status == Zeilenstatus.OFFEN.value
        )
    )
    session.execute(
        update(ImportLauf).where(ImportLauf.id == lauf_id).values(abgeschlossen_am=func.now())
    )
    session.refresh(gesperrt)
    return gesperrt


def _gesperrter_lauf(session: Session, haushalt_id: uuid.UUID, lauf_id: uuid.UUID) -> ImportLauf:
    schliesse_abgelaufene_ab(session, haushalt_id)
    gefunden = session.scalars(
        select(ImportLauf)
        .where(ImportLauf.id == lauf_id, ImportLauf.haushalt_id == haushalt_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if gefunden is None:
        raise LaufUnbekanntError(str(lauf_id))
    return gefunden


# --- Buchungen einer Zeile --------------------------------------------------------------------


def markiere_gebucht(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    zeile_id: uuid.UUID,
    buchung_ids: Sequence[uuid.UUID],
    duplikat_bestaetigt: bool = False,
) -> None:
    """Zeile als gebucht markieren und mit ihren Buchungen verknüpfen (Kap. 8, Schritt 6).

    Das Modul bucht nach der Bestätigung je Akte eine Zahlung und ruft dann diese Funktion
    auf. Der Kern prüft, dass die Buchungen zur Zeile passen: gleicher Haushalt, Wertstellung
    gleich dem Datum der Zeile, keine Stornos, nicht storniert, nicht schon mit einer Zeile
    verknüpft, und zusammen fließt genau der Betrag der Zeile aus den externen Mitteln ab
    (Kap. 4.3). Ein Duplikat bucht er nur, wenn der Nutzer es ausdrücklich bestätigt hat
    (``duplikat_bestaetigt``; Entscheidung vom 26.11.2026).

    Raises:
        ZeileUnbekanntError: wenn es die Zeile im Haushalt nicht gibt.
        LaufAbgeschlossenError: wenn ihr Lauf abgeschlossen ist.
        ZeileNichtBuchbarError: wenn die Zeile gebucht ist, ein unbestätigtes Duplikat ist
            oder die Buchungen nicht zu ihr passen.
    """
    zeile = session.get(ImportZeile, zeile_id)
    if zeile is None or zeile.haushalt_id != haushalt_id:
        raise ZeileUnbekanntError(str(zeile_id))
    lauf_der_zeile = _gesperrter_lauf(session, haushalt_id, zeile.lauf_id)
    if lauf_der_zeile.abgeschlossen_am is not None:
        msg = "Der Importlauf ist abgeschlossen."
        raise LaufAbgeschlossenError(msg)
    zeile = session.scalars(
        select(ImportZeile)
        .where(ImportZeile.id == zeile_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    if zeile.status != Zeilenstatus.OFFEN.value:
        msg = "Die Zeile ist schon gebucht."
        raise ZeileNichtBuchbarError(msg)
    if not duplikat_bestaetigt and next(
        k.duplikat for k in kandidaten(session, lauf_der_zeile) if k.zeile.id == zeile.id
    ):
        msg = "Die Zeile ist ein Duplikat (Fachkonzept 8, Schritt 3); buchen nur nach Bestätigung."
        raise ZeileNichtBuchbarError(msg)
    _pruefe_buchungen(session, zeile, buchung_ids)
    zeile.status = Zeilenstatus.GEBUCHT.value
    session.add_all(
        ImportZeileBuchung(zeile_id=zeile.id, buchung_id=buchung_id) for buchung_id in buchung_ids
    )
    session.flush()


def _pruefe_buchungen(
    session: Session, zeile: ImportZeile, buchung_ids: Sequence[uuid.UUID]
) -> None:
    if not buchung_ids:
        msg = "Eine gebuchte Zeile hat mindestens eine Buchung."
        raise ZeileNichtBuchbarError(msg)
    if len(set(buchung_ids)) != len(buchung_ids):
        msg = "Eine Buchung ist mehrfach genannt."
        raise ZeileNichtBuchbarError(msg)
    buchungen = session.scalars(select(Buchung).where(Buchung.id.in_(buchung_ids))).all()
    if len(buchungen) != len(buchung_ids) or any(
        b.haushalt_id != zeile.haushalt_id for b in buchungen
    ):
        msg = "Eine Buchung gibt es im Haushalt nicht."
        raise ZeileNichtBuchbarError(msg)
    if any(b.art == STORNO for b in buchungen):
        msg = "Ein Storno stammt nie aus einem Import."
        raise ZeileNichtBuchbarError(msg)
    if any(b.wertstellung != zeile.datum for b in buchungen):
        msg = "Die Wertstellung einer Buchung weicht vom Datum der Zeile ab."
        raise ZeileNichtBuchbarError(msg)
    storno = aliased(Buchung)
    if session.scalar(select(exists().where(storno.storno_von.in_(buchung_ids)))):
        msg = "Eine Buchung ist storniert."
        raise ZeileNichtBuchbarError(msg)
    if session.scalar(select(exists().where(ImportZeileBuchung.buchung_id.in_(buchung_ids)))):
        msg = "Eine Buchung stammt schon aus einer anderen Zeile."
        raise ZeileNichtBuchbarError(msg)
    abfluss = session.scalar(
        select(func.coalesce(func.sum(Posting.betrag), Decimal(0)))
        .join(Konto, Konto.id == Posting.konto_id)
        .where(Posting.buchung_id.in_(buchung_ids), Konto.rolle == EXTERNE_MITTEL)
    )
    if abfluss != -zeile.betrag:
        msg = "Die Buchungen bewegen nicht genau den Betrag der Zeile aus den externen Mitteln."
        raise ZeileNichtBuchbarError(msg)
