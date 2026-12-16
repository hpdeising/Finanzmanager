# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schriftverkehr an der Akte speichern und seine Texte lesen (Fachkonzept Kap. 4.5, 11.1;
E-57, E-62).

Ein Schriftverkehr ist ein Ereignis ``schriftverkehr``. Richtung und Art stehen lesbar in den
Details, der Text verschlüsselt mit dem DEK des Haushalts in ``ereignis.text`` (angemeldet beim
Kern in ``db.texte``). Anders als eine Zahlung lässt er sich ändern und löschen (E-57); das
Audit-Log nennt dabei nur Feldnamen (E-55). Gelöscht wird er wie jedes Ereignis ohne Buchung
über ``loesche_ereignis``. Eine als irrtümlich angelegt geschlossene Akte nimmt keinen
Schriftverkehr an (E-46).

Ein unveränderter Text, der schon die aktuelle Schlüsselversion trägt, behält beim Ändern sein
Chiffrat; so nennt das Audit-Log nur die Felder, die sich wirklich geändert haben. Texte stehen
nie in Protokollen, Fehlermeldungen oder im Audit-Log.

Alle Funktionen schreiben ohne Commit.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.anlegen import details
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError, EreignisUnbekanntError
from app.module.verbindlichkeiten.akten.irrtuemlich import pruefe_offen
from app.module.verbindlichkeiten.db import Akte, EreignisZeile
from app.module.verbindlichkeiten.db.texte import EREIGNIS
from app.module.verbindlichkeiten.domain import (
    EingabeUngueltigError,
    Ereignistyp,
    Schriftverkehr,
)

SPALTE = "text"


def _pruefe_akte(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> None:
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))


def neuer_schriftverkehr(
    bund: Schluesselbund, eintrag: Schriftverkehr, **zuordnung: uuid.UUID
) -> EreignisZeile:
    """Neue Zeile eines Schriftverkehrs, an einer Akte oder am Gläubiger (``zuordnung``)."""
    zeile = EreignisZeile(
        id=uuid.uuid4(),  # steht in den Zusatzdaten des Textes, deshalb vor dem Speichern
        typ=Ereignistyp.SCHRIFTVERKEHR.value,
        **zuordnung,
    )
    schreibe_angaben(zeile, bund, eintrag)
    return zeile


def schreibe_angaben(zeile: EreignisZeile, bund: Schluesselbund, eintrag: Schriftverkehr) -> None:
    """Datum, Uhrzeit, Details und Text eines Schriftverkehrs in die Zeile schreiben.

    Ein unveränderter Text, der schon die aktuelle Schlüsselversion trägt, behält sein
    Chiffrat; ein Text, der sich nicht öffnen lässt, wird durch den neuen ersetzt.
    """
    ereignis = eintrag.ereignis
    zeile.datum = ereignis.datum
    zeile.uhrzeit = ereignis.uhrzeit
    zeile.details = details(ereignis)
    unveraendert = (
        zeile.schluesselversion == bund.version
        and zeile.text is not None
        and lies_text(bund, EREIGNIS, SPALTE, zeile.id, bund.version, zeile.text) == eintrag.text
    )
    if not unveraendert:
        zeile.text = verschluessele_text(
            bund.dek, EREIGNIS, SPALTE, zeile.id, bund.version, eintrag.text
        )
        zeile.schluesselversion = bund.version


def lies_schriftverkehr(
    bund: Schluesselbund, ereignis_id: uuid.UUID, version: int, chiffrat: bytes
) -> str | None:
    """Text eines Schriftverkehrs, entschlüsselt; ``None``: nicht lesbar (E-62)."""
    text = lies_text(bund, EREIGNIS, SPALTE, ereignis_id, version, chiffrat)
    return None if text is NICHT_LESBAR or text is None else text


def erfasse_schriftverkehr(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    bund: Schluesselbund,
    eintrag: Schriftverkehr,
) -> uuid.UUID:
    """Schriftverkehr an der Akte erfassen; liefert die ID des Ereignisses.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    pruefe_offen(session, akte_id)
    zeile = neuer_schriftverkehr(bund, eintrag, akte_id=akte_id)
    session.add(zeile)
    session.flush()
    return zeile.id


def aendere_schriftverkehr(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    bund: Schluesselbund,
    eintrag: Schriftverkehr,
) -> None:
    """Alle Angaben eines Schriftverkehrs ersetzen (E-57).

    Ein Text, der sich nicht öffnen lässt, wird durch den neuen ersetzt.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        EingabeUngueltigError: wenn das Ereignis kein Schriftverkehr ist.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    pruefe_offen(session, akte_id)
    zeile = session.scalars(
        select(EreignisZeile)
        .where(EreignisZeile.id == ereignis_id, EreignisZeile.akte_id == akte_id)
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise EreignisUnbekanntError(str(ereignis_id))
    if zeile.typ != Ereignistyp.SCHRIFTVERKEHR.value:
        msg = "Ändern lässt sich nur ein Schriftverkehr; andere Ereignisse werden gelöscht."
        raise EingabeUngueltigError(msg)
    schreibe_angaben(zeile, bund, eintrag)
    session.flush()


def texte_der_akte(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, bund: Schluesselbund
) -> dict[uuid.UUID, str | None]:
    """Die Texte aller Schriftverkehre der Akte, entschlüsselt; ``None``: nicht lesbar (E-62).

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    zeilen = session.execute(
        select(EreignisZeile.id, EreignisZeile.text, EreignisZeile.schluesselversion).where(
            EreignisZeile.akte_id == akte_id, EreignisZeile.text.is_not(None)
        )
    ).all()
    return {
        ereignis_id: lies_schriftverkehr(bund, ereignis_id, version, chiffrat)
        for ereignis_id, chiffrat, version in zeilen
        if version is not None and chiffrat is not None  # durch ck_ereignis_text_version sicher
    }
