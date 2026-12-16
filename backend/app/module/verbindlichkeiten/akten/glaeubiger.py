# SPDX-License-Identifier: AGPL-3.0-or-later
"""Angaben eines Gläubigers lesen und ändern (Fachkonzept Kap. 4.5, 11.1; E-57, E-62).

Art, Anschrift, IBAN und die Kontaktangaben (Ansprechpartner, Telefon, E-Mail) sind lesbar; die
Notiz ist mit dem DEK verschlüsselt, angemeldet beim Kern (``db.texte``). Alles sind Angaben des
Nutzers; das Programm wertet sie nicht aus.

Wer liest oder ändert, löst vorher für diesen Gläubiger den Übertrag der freien Felder aus der
Zeit vor M9b aus (``db.altangaben``), falls er bei der Anmeldung noch nicht geschehen ist, etwa
weil die Sitzung das Update überdauert hat.

Leere Angaben und solche nur aus Leerraum sind ``None``. Die Notiz steht nie in Protokollen,
Fehlermeldungen oder im Audit-Log; Meldungen wiederholen auch keine anderen Angaben.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.fehler import GlaeubigerUnbekanntError
from app.module.verbindlichkeiten.db import GLAEUBIGERTEXTE, ZEILE, Glaeubiger
from app.module.verbindlichkeiten.db.altangaben import uebertrage_altangaben
from app.module.verbindlichkeiten.db.texte import GLAEUBIGER
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Glaeubigerart

NOTIZ: Final = GLAEUBIGERTEXTE["notiz"]
_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f]")
_NAME: Final[dict[str, str]] = {
    "name": "Der Name",
    "aktenzeichen": "Das Aktenzeichen",
    "stelle": "Die Stelle",
    "ansprechpartner": "Der Ansprechpartner",
    "telefon": "Die Telefonnummer",
    "email": "Die E-Mail-Adresse",
}


@dataclass(frozen=True, slots=True)
class Glaeubigerangaben:
    """Was der Nutzer an einem Gläubiger angibt; ``None`` ist leer."""

    name: str
    art: Glaeubigerart | None = None
    anschrift: str | None = None
    iban: str | None = None
    ansprechpartner: str | None = None
    telefon: str | None = None
    email: str | None = None
    notiz: str | None = None


@dataclass(frozen=True, slots=True)
class Glaeubigerdaten:
    """Ein Gläubiger mit entschlüsselter Notiz."""

    id: uuid.UUID
    angaben: Glaeubigerangaben
    notiz_nicht_lesbar: bool = False
    """Die Notiz lässt sich nicht öffnen; ``angaben.notiz`` ist dann ``None``."""


def bereinigter_name(name: str) -> str:
    """Der Name ohne Rand; ein leerer Name ist ein Eingabefehler."""
    if not name.strip():
        msg = "Ein Gläubiger braucht einen Namen."
        raise EingabeUngueltigError(msg)
    return name.strip()


def bereinigte_zeile(spalte: str, wert: str | None) -> str | None:
    """Einzeilige Angabe ohne Rand; eine Zeile bis ``ZEILE`` Zeichen ohne Steuerzeichen.

    Die Meldung nennt nur das Feld, nie den Wert (CLAUDE.md, Sicherheit).
    """
    if wert is None or not wert.strip():
        return None
    wert = wert.strip()
    if _STEUERZEICHEN.search(wert):
        msg = f"{_NAME[spalte]} steht in einer Zeile, ohne Zeilenumbruch."
        raise EingabeUngueltigError(msg)
    if len(wert) > ZEILE:
        msg = f"{_NAME[spalte]} hat höchstens {ZEILE} Zeichen."
        raise EingabeUngueltigError(msg)
    return wert


def bereinigte_notiz(notiz: str | None) -> str | None:
    if notiz is None or not notiz.strip():
        return None
    if len(notiz) > NOTIZ:
        msg = f"Die Notiz hat höchstens {NOTIZ:_} Zeichen.".replace("_", ".")
        raise EingabeUngueltigError(msg)
    return notiz


def leer_ist_none(wert: str | None) -> str | None:
    return wert if wert is not None and wert.strip() else None


def lies_glaeubiger(
    session: Session, *, haushalt_id: uuid.UUID, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> Glaeubigerdaten:
    """Der Gläubiger mit entschlüsselter Notiz (ohne Commit; der Übertrag ist eine Änderung).

    Raises:
        GlaeubigerUnbekanntError: wenn der Gläubiger nicht zum Haushalt gehört.
    """
    uebertrage_altangaben(
        session, haushalt_id, bund, tabelle=GLAEUBIGER, glaeubiger_id=glaeubiger_id
    )
    glaeubiger = session.get(Glaeubiger, glaeubiger_id)
    if glaeubiger is None or glaeubiger.haushalt_id != haushalt_id:
        raise GlaeubigerUnbekanntError(str(glaeubiger_id))
    notiz: str | None = None
    nicht_lesbar = False
    if glaeubiger.schluesselversion is not None:
        gelesen = lies_text(
            bund, GLAEUBIGER, "notiz", glaeubiger.id, glaeubiger.schluesselversion, glaeubiger.notiz
        )
        if gelesen is NICHT_LESBAR:
            nicht_lesbar = True
        else:
            notiz = gelesen
    return Glaeubigerdaten(
        id=glaeubiger.id,
        angaben=Glaeubigerangaben(
            name=glaeubiger.name,
            art=None if glaeubiger.art is None else Glaeubigerart(glaeubiger.art),
            anschrift=glaeubiger.anschrift,
            iban=glaeubiger.iban,
            ansprechpartner=glaeubiger.ansprechpartner,
            telefon=glaeubiger.telefon,
            email=glaeubiger.email,
            notiz=notiz,
        ),
        notiz_nicht_lesbar=nicht_lesbar,
    )


def aendere_glaeubiger(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    glaeubiger_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Glaeubigerangaben,
) -> None:
    """Alle Angaben des Gläubigers ersetzen (ohne Commit).

    Eine unveränderte Notiz, die schon die aktuelle Schlüsselversion trägt, behält ihr
    Chiffrat; so nennt das Audit-Log nur, was sich wirklich geändert hat (E-55). Eine Notiz, die
    sich nicht öffnen lässt, wird durch die neue ersetzt.

    Raises:
        GlaeubigerUnbekanntError: wenn der Gläubiger nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn eine Angabe nicht passt.
    """
    name = bereinigter_name(angaben.name)
    zeilen = {
        spalte: bereinigte_zeile(spalte, getattr(angaben, spalte))
        for spalte in ("ansprechpartner", "telefon", "email")
    }
    notiz = bereinigte_notiz(angaben.notiz)
    uebertrage_altangaben(
        session, haushalt_id, bund, tabelle=GLAEUBIGER, glaeubiger_id=glaeubiger_id
    )
    glaeubiger = session.scalars(
        select(Glaeubiger)
        .where(Glaeubiger.id == glaeubiger_id, Glaeubiger.haushalt_id == haushalt_id)
        .with_for_update()
    ).one_or_none()
    if glaeubiger is None:
        raise GlaeubigerUnbekanntError(str(glaeubiger_id))
    glaeubiger.name = name
    glaeubiger.art = None if angaben.art is None else angaben.art.value
    glaeubiger.anschrift = leer_ist_none(angaben.anschrift)
    glaeubiger.iban = leer_ist_none(angaben.iban)
    for spalte, wert in zeilen.items():
        setattr(glaeubiger, spalte, wert)
    alte_version = glaeubiger.schluesselversion
    if notiz is None:
        glaeubiger.notiz = None
        glaeubiger.schluesselversion = None
    elif not (
        alte_version is not None
        and alte_version == bund.version
        and lies_text(bund, GLAEUBIGER, "notiz", glaeubiger.id, alte_version, glaeubiger.notiz)
        == notiz
    ):
        glaeubiger.notiz = verschluessele_text(
            bund.dek, GLAEUBIGER, "notiz", glaeubiger.id, bund.version, notiz
        )
        glaeubiger.schluesselversion = bund.version
    session.flush()
