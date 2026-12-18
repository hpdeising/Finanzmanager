# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsstände speichern und lesen (Fachkonzept Kap. 1.2, 4.5, 10, 11.1; E-54, E-61,
E-62).

Das Modul rechnet nichts: keine Pfändungstabelle, keine Summen, keine Auswertung und kein Bezug
zu Akten (Kap. 1.2). Es speichert nur, was der Nutzer angibt.

Rechte (E-61; Kap. 11.1):

- Ein Stand gehört dem, der ihn anlegt. In ``haushalt_getrennt`` sieht nur er ihn, sonst jeder
  aktive Benutzer des Haushalts.
- Stände einer entfernten Person sieht niemand, in jeder Betriebsart, wie ihre Akten,
  Importläufe und Gläubiger (E-54, Entscheidung vom 14.12.2026).
- Ändern und löschen darf nur der Eigentümer. Einen Stand, den die Person nicht sieht,
  behandeln alle Funktionen wie nicht vorhanden; einen, den sie sieht, aber nicht ändern darf,
  lehnen sie mit ``KeinRechtError`` ab.

Die Notiz ist mit dem DEK verschlüsselt (E-62; angemeldet in ``db.texte``). Eine unveränderte
Notiz, die schon die aktuelle Schlüsselversion trägt, behält beim Ändern ihr Chiffrat; so nennt
das Audit-Log nur, was sich wirklich geändert hat (E-55). Werte und Notiz stehen nie in
Protokollen, Fehlermeldungen oder im Audit-Log.

Alle Funktionen schreiben ohne Commit. Die Meldungen der Fehler sind ein Vorschlag für den
Wortlaut, den Henry entscheidet (M9b).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import psycopg
from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.kern.geld import speicherbar
from app.kern.sicherheit import Benutzer, Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.liquiditaet.db import NOTIZ_LAENGE, QUOTE_HOECHSTENS, Liquiditaetsstand
from app.module.liquiditaet.db.texte import STAND

SPALTE = "notiz"
EINDEUTIG = "uq_liquiditaetsstand_eigentuemer_id"


class EingabeUngueltigError(ValueError):
    """Die Angaben eines Stands sind ungültig; die Meldung nennt keinen Wert."""


class StandUnbekanntError(LookupError):
    """Den Stand gibt es nicht, oder die Person sieht ihn nicht."""


class KeinRechtError(PermissionError):
    """Die Person sieht den Stand, darf ihn aber nicht ändern oder löschen."""


class StichtagBelegtError(ValueError):
    """Die Person hat für diesen Stichtag schon einen Stand."""


@dataclass(frozen=True, slots=True)
class Standangaben:
    """Was der Nutzer an einem Stand angibt (Kap. 4.5, E-61).

    Pfändbares Einkommen je Monat und verfügbare Einmalsumme sind Beträge, nicht negativ, mit
    höchstens vier Nachkommastellen (``NUMERIC(19,4)``). Die Quote eines Insolvenzplans ist ein
    Wert des Nutzers in Prozent von 0 bis 100, ebenfalls mit höchstens vier Nachkommastellen.
    Alle drei und die Notiz sind optional, mindestens eines davon ist angegeben. Eine Notiz nur
    aus Leerraum ist keine; sonst bleibt sie, wie eingegeben. Diese Grenzen sind Annahmen bis
    zur Entscheidung (M9b); das Fachkonzept nennt nur die Felder.

    Raises:
        EingabeUngueltigError: bei einer ungültigen Angabe.
    """

    stichtag: date
    pfaendbares_einkommen: Decimal | None = None
    einmalsumme: Decimal | None = None
    quote_insolvenzplan: Decimal | None = None
    notiz: str | None = None

    def __post_init__(self) -> None:
        for wert, name in (
            (self.pfaendbares_einkommen, "Das pfändbare Einkommen"),
            (self.einmalsumme, "Die Einmalsumme"),
        ):
            if wert is not None:
                _pruefe_wert(wert, name)
                if wert < 0:
                    msg = f"{name} ist nicht negativ."
                    raise EingabeUngueltigError(msg)
        if self.quote_insolvenzplan is not None:
            _pruefe_wert(self.quote_insolvenzplan, "Die Quote")
            if not 0 <= self.quote_insolvenzplan <= QUOTE_HOECHSTENS:
                msg = f"Die Quote liegt zwischen 0 und {QUOTE_HOECHSTENS} Prozent."
                raise EingabeUngueltigError(msg)
        if self.notiz is not None and not self.notiz.strip():
            object.__setattr__(self, "notiz", None)
        elif self.notiz is not None and len(self.notiz) > NOTIZ_LAENGE:
            msg = f"Die Notiz hat höchstens {NOTIZ_LAENGE:_} Zeichen.".replace("_", ".")
            raise EingabeUngueltigError(msg)
        if all(
            wert is None
            for wert in (
                self.pfaendbares_einkommen,
                self.einmalsumme,
                self.quote_insolvenzplan,
                self.notiz,
            )
        ):
            msg = (
                "Ein Stand braucht mindestens einen Wert: pfändbares Einkommen, Einmalsumme,"
                " Quote oder Notiz."
            )
            raise EingabeUngueltigError(msg)


def _pruefe_wert(wert: Decimal, name: str) -> None:
    """Der Wert passt exakt in ``NUMERIC(19,4)``; die Meldung nennt ihn nicht."""
    try:
        speicherbar(wert)
    except (TypeError, ValueError):
        if wert.is_finite() and wert.copy_abs() >= Decimal(10) ** 15:
            msg = f"{name} ist zu groß (höchstens 15 Stellen vor dem Komma)."
        else:
            msg = f"{name} hat höchstens vier Nachkommastellen."
        raise EingabeUngueltigError(msg) from None


@dataclass(frozen=True, slots=True)
class Standwerte:
    """Die Werte eines Stands ohne Notiz; so zeigt ihn auch das Dashboard (Kap. 10)."""

    stichtag: date
    pfaendbares_einkommen: Decimal | None
    einmalsumme: Decimal | None
    quote_insolvenzplan: Decimal | None


@dataclass(frozen=True, slots=True)
class Standdaten:
    """Ein Stand mit entschlüsselter Notiz."""

    id: uuid.UUID
    werte: Standwerte
    notiz: str | None
    notiz_nicht_lesbar: bool
    """Die Notiz lässt sich nicht öffnen (E-62); ``notiz`` ist dann ``None``."""
    eigen: bool
    """Der Stand gehört der Person; nur dann darf sie ihn ändern und löschen."""
    angelegt_am: datetime


def sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Liquiditaetsstand``: Die Person sieht ihn (Kap. 11.1; E-54, E-61).

    Den eigenen immer. Fremde nur außerhalb von ``haushalt_getrennt`` und nur, solange der
    Eigentümer aktiv ist; Stände einer entfernten Person sieht niemand (Entscheidung vom
    14.12.2026).
    """
    bedingungen: list[ColumnElement[bool]] = [
        Liquiditaetsstand.eigentuemer_id == person.benutzer_id
    ]
    if not person.getrennt:
        bedingungen.append(
            exists().where(
                Benutzer.id == Liquiditaetsstand.eigentuemer_id,
                Benutzer.deaktiviert_am.is_(None),
            )
        )
    return and_(Liquiditaetsstand.haushalt_id == person.haushalt_id, or_(*bedingungen))


def _schreibe(zeile: Liquiditaetsstand, bund: Schluesselbund, angaben: Standangaben) -> None:
    zeile.stichtag = angaben.stichtag
    zeile.pfaendbares_einkommen = angaben.pfaendbares_einkommen
    zeile.einmalsumme = angaben.einmalsumme
    zeile.quote_insolvenzplan = angaben.quote_insolvenzplan
    alte_version = zeile.schluesselversion
    if angaben.notiz is None:
        zeile.notiz = None
        zeile.schluesselversion = None
    elif not (
        alte_version is not None
        and alte_version == bund.version
        and lies_text(bund, STAND, SPALTE, zeile.id, alte_version, zeile.notiz) == angaben.notiz
    ):
        zeile.notiz = verschluessele_text(
            bund.dek, STAND, SPALTE, zeile.id, bund.version, angaben.notiz
        )
        zeile.schluesselversion = bund.version


def _stichtag_belegt(fehler: IntegrityError) -> bool:
    ursprung = fehler.orig
    return isinstance(ursprung, psycopg.Error) and ursprung.diag.constraint_name == EINDEUTIG


def _speichere(session: Session, zeile: Liquiditaetsstand) -> None:
    """Schreibt die Zeile; ein belegter Stichtag lässt die übrige Transaktion unberührt."""
    try:
        with session.begin_nested():
            session.add(zeile)
            session.flush()
    except IntegrityError as fehler:
        if _stichtag_belegt(fehler):
            msg = "Für diesen Stichtag gibt es schon einen Stand."
            raise StichtagBelegtError(msg) from None
        raise


def _daten(zeile: Liquiditaetsstand, person: Person, bund: Schluesselbund) -> Standdaten:
    notiz: str | None = None
    nicht_lesbar = False
    if zeile.schluesselversion is not None:
        gelesen = lies_text(bund, STAND, SPALTE, zeile.id, zeile.schluesselversion, zeile.notiz)
        if gelesen is NICHT_LESBAR:
            nicht_lesbar = True
        else:
            notiz = gelesen
    return Standdaten(
        id=zeile.id,
        werte=_werte(zeile),
        notiz=notiz,
        notiz_nicht_lesbar=nicht_lesbar,
        eigen=zeile.eigentuemer_id == person.benutzer_id,
        angelegt_am=zeile.angelegt_am,
    )


def _werte(zeile: Liquiditaetsstand) -> Standwerte:
    return Standwerte(
        stichtag=zeile.stichtag,
        pfaendbares_einkommen=zeile.pfaendbares_einkommen,
        einmalsumme=zeile.einmalsumme,
        quote_insolvenzplan=zeile.quote_insolvenzplan,
    )


def lege_stand_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Standangaben
) -> uuid.UUID:
    """Stand anlegen; er gehört der Person (E-61). Liefert die ID.

    Raises:
        StichtagBelegtError: wenn die Person für den Stichtag schon einen Stand hat.
    """
    zeile = Liquiditaetsstand(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Notiz, deshalb vor dem Speichern
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
    )
    _schreibe(zeile, bund, angaben)
    _speichere(session, zeile)
    return zeile.id


def staende(session: Session, *, person: Person, bund: Schluesselbund) -> list[Standdaten]:
    """Alle Stände, die die Person sieht, der jüngste Stichtag zuerst."""
    zeilen = session.scalars(
        select(Liquiditaetsstand)
        .where(sichtbar(person))
        .order_by(
            Liquiditaetsstand.stichtag.desc(),
            Liquiditaetsstand.angelegt_am,
            Liquiditaetsstand.id,
        )
    )
    return [_daten(zeile, person, bund) for zeile in zeilen]


def _eigener(session: Session, person: Person, stand_id: uuid.UUID) -> Liquiditaetsstand:
    zeile = session.scalars(
        select(Liquiditaetsstand)
        .where(Liquiditaetsstand.id == stand_id, sichtbar(person))
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise StandUnbekanntError(str(stand_id))
    if zeile.eigentuemer_id != person.benutzer_id:
        msg = "Ändern und löschen darf nur, wer den Stand angelegt hat."
        raise KeinRechtError(msg)
    return zeile


def aendere_stand(
    session: Session,
    *,
    person: Person,
    stand_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Standangaben,
) -> None:
    """Alle Angaben eines eigenen Stands ersetzen, auch den Stichtag (E-61).

    Raises:
        StandUnbekanntError: wenn die Person den Stand nicht sieht.
        KeinRechtError: wenn er ihr nicht gehört.
        StichtagBelegtError: wenn sie für den neuen Stichtag schon einen Stand hat.
    """
    zeile = _eigener(session, person, stand_id)
    _schreibe(zeile, bund, angaben)
    _speichere(session, zeile)


def loesche_stand(session: Session, *, person: Person, stand_id: uuid.UUID) -> None:
    """Einen eigenen Stand löschen (E-61).

    Raises:
        StandUnbekanntError: wenn die Person den Stand nicht sieht.
        KeinRechtError: wenn er ihr nicht gehört.
    """
    session.delete(_eigener(session, person, stand_id))
    session.flush()


def juengster_eigener_stand(session: Session, person: Person) -> Standwerte | None:
    """Der eigene Stand mit dem jüngsten Stichtag, ohne Notiz und ohne Auswertung (Kap. 10).

    Das Dashboard braucht dafür den DEK nicht.
    """
    zeile = session.scalars(
        select(Liquiditaetsstand)
        .where(
            Liquiditaetsstand.haushalt_id == person.haushalt_id,
            Liquiditaetsstand.eigentuemer_id == person.benutzer_id,
        )
        .order_by(Liquiditaetsstand.stichtag.desc())
        .limit(1)
    ).one_or_none()
    return None if zeile is None else _werte(zeile)
