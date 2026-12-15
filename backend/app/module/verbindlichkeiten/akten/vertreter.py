# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vertreter anlegen, lesen und ändern (Fachkonzept Kap. 4.5, 11.1; E-59, E-62).

Ein Vertreter schreibt für einen Gläubiger, etwa ein Inkassounternehmen oder ein Rechtsanwalt.
Name, Art, Anschrift und Kontaktangaben sind lesbar; die Notiz ist mit dem DEK verschlüsselt,
angemeldet beim Kern (``db.texte``). Alles sind Angaben des Nutzers; das Programm wertet sie
nicht aus. Welcher Vertreter einer Akte zu einem Tag gilt, folgt aus den Ereignissen
``vertreterwechsel`` (``domain.vertreter_am``).

Leere Angaben und solche nur aus Leerraum sind ``None``. Die Notiz steht nie in Protokollen,
Fehlermeldungen oder im Audit-Log; Meldungen wiederholen auch keine anderen Angaben.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.fehler import VertreterUnbekanntError
from app.module.verbindlichkeiten.akten.glaeubiger import (
    bereinigte_notiz,
    bereinigte_zeile,
    leer_ist_none,
)
from app.module.verbindlichkeiten.db import KONTAKTANGABEN, Vertreter
from app.module.verbindlichkeiten.db.texte import VERTRETER
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Vertreterart


@dataclass(frozen=True, slots=True)
class Vertreterangaben:
    """Was der Nutzer an einem Vertreter angibt; ``None`` ist leer."""

    name: str
    art: Vertreterart
    anschrift: str | None = None
    ansprechpartner: str | None = None
    telefon: str | None = None
    email: str | None = None
    notiz: str | None = None


@dataclass(frozen=True, slots=True)
class Vertreterdaten:
    """Ein Vertreter mit entschlüsselter Notiz."""

    id: uuid.UUID
    angaben: Vertreterangaben
    notiz_nicht_lesbar: bool = False
    """Die Notiz lässt sich nicht öffnen; ``angaben.notiz`` ist dann ``None``."""


def _name(name: str) -> str:
    bereinigt = bereinigte_zeile("name", name)
    if bereinigt is None:
        msg = "Ein Vertreter braucht einen Namen."
        raise EingabeUngueltigError(msg)
    return bereinigt


def _uebernimm(vertreter: Vertreter, angaben: Vertreterangaben, bund: Schluesselbund) -> None:
    """Angaben in die Zeile schreiben; die Notiz nur neu verschlüsseln, wenn sie sich ändert.

    Eine unveränderte Notiz, die schon die aktuelle Schlüsselversion trägt, behält ihr
    Chiffrat; so nennt das Audit-Log nur, was sich wirklich geändert hat (E-55).
    """
    name = _name(angaben.name)
    zeilen = {
        spalte: bereinigte_zeile(spalte, getattr(angaben, spalte)) for spalte in KONTAKTANGABEN
    }
    notiz = bereinigte_notiz(angaben.notiz)
    vertreter.name = name
    vertreter.art = angaben.art.value
    vertreter.anschrift = leer_ist_none(angaben.anschrift)
    for spalte, wert in zeilen.items():
        setattr(vertreter, spalte, wert)
    alte_version = vertreter.schluesselversion
    if notiz is None:
        vertreter.notiz = None
        vertreter.schluesselversion = None
    elif not (
        alte_version is not None
        and alte_version == bund.version
        and lies_text(bund, VERTRETER, "notiz", vertreter.id, alte_version, vertreter.notiz)
        == notiz
    ):
        vertreter.notiz = verschluessele_text(
            bund.dek, VERTRETER, "notiz", vertreter.id, bund.version, notiz
        )
        vertreter.schluesselversion = bund.version


def lege_vertreter_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    angelegt_von: uuid.UUID,
    bund: Schluesselbund,
    angaben: Vertreterangaben,
) -> uuid.UUID:
    """Vertreter anlegen (ohne Commit); die Notiz verschlüsselt mit dem DEK.

    ``angelegt_von`` ist die Person, die ihn anlegt; in ``haushalt_getrennt`` sieht ihn nur
    sie, bis eine Akte ihn nennt, die andere sehen (wie beim Gläubiger).

    Raises:
        EingabeUngueltigError: wenn eine Angabe nicht passt.
    """
    vertreter = Vertreter(id=uuid.uuid4(), haushalt_id=haushalt_id, angelegt_von=angelegt_von)
    _uebernimm(vertreter, angaben, bund)
    session.add(vertreter)
    session.flush()
    return vertreter.id


def lies_vertreter(
    session: Session, *, haushalt_id: uuid.UUID, vertreter_id: uuid.UUID, bund: Schluesselbund
) -> Vertreterdaten:
    """Der Vertreter mit entschlüsselter Notiz.

    Raises:
        VertreterUnbekanntError: wenn der Vertreter nicht zum Haushalt gehört.
    """
    vertreter = session.get(Vertreter, vertreter_id)
    if vertreter is None or vertreter.haushalt_id != haushalt_id:
        raise VertreterUnbekanntError(str(vertreter_id))
    notiz: str | None = None
    nicht_lesbar = False
    if vertreter.schluesselversion is not None:
        gelesen = lies_text(
            bund, VERTRETER, "notiz", vertreter.id, vertreter.schluesselversion, vertreter.notiz
        )
        if gelesen is NICHT_LESBAR:
            nicht_lesbar = True
        else:
            notiz = gelesen
    return Vertreterdaten(
        id=vertreter.id,
        angaben=Vertreterangaben(
            name=vertreter.name,
            art=Vertreterart(vertreter.art),
            anschrift=vertreter.anschrift,
            ansprechpartner=vertreter.ansprechpartner,
            telefon=vertreter.telefon,
            email=vertreter.email,
            notiz=notiz,
        ),
        notiz_nicht_lesbar=nicht_lesbar,
    )


def aendere_vertreter(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    vertreter_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Vertreterangaben,
) -> None:
    """Alle Angaben des Vertreters ersetzen (ohne Commit).

    Eine Notiz, die sich nicht öffnen lässt, wird durch die neue ersetzt.

    Raises:
        VertreterUnbekanntError: wenn der Vertreter nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn eine Angabe nicht passt.
    """
    vertreter = session.scalars(
        select(Vertreter)
        .where(Vertreter.id == vertreter_id, Vertreter.haushalt_id == haushalt_id)
        .with_for_update()
    ).one_or_none()
    if vertreter is None:
        raise VertreterUnbekanntError(str(vertreter_id))
    _uebernimm(vertreter, angaben, bund)
    session.flush()
