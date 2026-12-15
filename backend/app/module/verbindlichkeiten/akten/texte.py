# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rechtsgrund, Notiz und Einschätzung einer Akte (Fachkonzept Kap. 4.5, 11.1; E-57, E-62).

Die drei Texte sind Angaben des Nutzers. Das Programm wertet sie nicht aus, auch die
Einschätzung nicht (Kap. 1.2). Sie stehen mit dem DEK des Haushalts verschlüsselt an der
Akte, angemeldet beim Kern (``db.texte``); Schlüsselwechsel und Stichprobe der
Wiederherstellung gehen sie dort durch.

Eine Zeile hat eine Schlüsselversion für alle ihre Texte. Wer einen Text schreibt, schreibt
deshalb alle drei mit der aktuellen Version. Ein unveränderter Text, der schon die aktuelle
Version trägt, behält sein Chiffrat; so nennt das Audit-Log nur die Felder, die sich wirklich
geändert haben (E-55). Ein Text, der sich nicht öffnen lässt, wird durch das ersetzt, was der
Nutzer schreibt.

Ein leerer Text oder einer nur aus Leerraum ist ``NULL``. Texte stehen nie in Protokollen,
Fehlermeldungen oder im Audit-Log.
"""

import uuid
from dataclasses import dataclass
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError
from app.module.verbindlichkeiten.db import AKTENTEXTE, Akte
from app.module.verbindlichkeiten.db.texte import AKTE
from app.module.verbindlichkeiten.domain import EingabeUngueltigError

Aktentext = Literal["rechtsgrund", "notiz", "einschaetzung"]
TEXTE: Final[tuple[Aktentext, ...]] = ("rechtsgrund", "notiz", "einschaetzung")
LAENGE: Final[dict[Aktentext, int]] = {t: AKTENTEXTE[t] for t in TEXTE}
_NAME: Final[dict[Aktentext, str]] = {
    "rechtsgrund": "Der Rechtsgrund",
    "notiz": "Die Notiz",
    "einschaetzung": "Die Einschätzung",
}


@dataclass(frozen=True, slots=True)
class Aktentexte:
    """Die Texte einer Akte; ``None`` ist leer."""

    rechtsgrund: str | None = None
    notiz: str | None = None
    einschaetzung: str | None = None
    nicht_lesbar: tuple[Aktentext, ...] = ()
    """Texte, die sich nicht öffnen lassen; ihr Wert ist ``None``."""


def _zeile(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> Akte:
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))
    return akte


def lies_aktentexte(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, bund: Schluesselbund
) -> Aktentexte:
    """Die Texte der Akte, entschlüsselt.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    akte = _zeile(session, haushalt_id, akte_id)
    version = akte.schluesselversion
    if version is None:
        return Aktentexte()
    gelesen: dict[Aktentext, str | None] = {}
    nicht_lesbar: list[Aktentext] = []
    for spalte in TEXTE:
        text = lies_text(bund, AKTE, spalte, akte_id, version, getattr(akte, spalte))
        if text is NICHT_LESBAR:
            nicht_lesbar.append(spalte)
            gelesen[spalte] = None
        else:
            gelesen[spalte] = text
    return Aktentexte(**gelesen, nicht_lesbar=tuple(nicht_lesbar))


def _bereinigt(spalte: Aktentext, text: str | None) -> str | None:
    if text is None or not text.strip():
        return None
    if len(text) > LAENGE[spalte]:
        msg = f"{_NAME[spalte]} hat höchstens {LAENGE[spalte]:_} Zeichen.".replace("_", ".")
        raise EingabeUngueltigError(msg)
    return text


def schreibe_aktentexte(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    bund: Schluesselbund,
    texte: Aktentexte,
) -> None:
    """Alle drei Texte der Akte ersetzen (ohne Commit).

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn ein Text zu lang ist.
    """
    neu: dict[Aktentext, str | None] = {
        "rechtsgrund": _bereinigt("rechtsgrund", texte.rechtsgrund),
        "notiz": _bereinigt("notiz", texte.notiz),
        "einschaetzung": _bereinigt("einschaetzung", texte.einschaetzung),
    }
    akte = session.scalars(
        select(Akte)
        .where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id)
        .with_for_update(of=Akte)
    ).one_or_none()
    if akte is None:
        raise AkteUnbekanntError(str(akte_id))
    alte_version = akte.schluesselversion
    leer = all(text is None for text in neu.values())
    for spalte, text in neu.items():
        alt = getattr(akte, spalte)
        if text is None:
            setattr(akte, spalte, None)
        elif (
            alte_version is not None
            and alte_version == bund.version
            and alt is not None
            and lies_text(bund, AKTE, spalte, akte_id, alte_version, alt) == text
        ):
            continue
        else:
            setattr(
                akte,
                spalte,
                verschluessele_text(bund.dek, AKTE, spalte, akte_id, bund.version, text),
            )
    akte.schluesselversion = None if leer else bund.version
    session.flush()
