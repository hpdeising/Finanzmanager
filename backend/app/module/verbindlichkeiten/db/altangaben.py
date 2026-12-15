# SPDX-License-Identifier: AGPL-3.0-or-later
"""Freie Felder des Gläubigers aus der Zeit vor M9b in die Notiz (Fachkonzept Kap. 4.5, E-62).

Bis M9b hatte ein Gläubiger die freien Felder ``vertreter`` und ``kontakt`` im Klartext. Seit
M9b sind Notizen mit dem DEK verschlüsselt; die Migration 0026 kennt den DEK nicht und lässt die
beiden Felder deshalb stehen. Beim nächsten Zugang mit dem DEK (``db.texte``, Nachtrag beim
Kern) kommen sie in die Notiz und werden in derselben Transaktion geleert. Steht schon eine
Notiz da, kommt der alte Text nach einer Leerzeile darunter.

Nichts geht verloren: Lässt sich eine vorhandene Notiz nicht öffnen oder würde die Notiz zu
lang, bleibt die Zeile, wie sie ist, und die Felder bleiben im Klartext. Texte stehen nie in
Protokollen oder Fehlermeldungen.
"""

import uuid
from typing import Final

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.texte import NICHT_LESBAR, Texttabelle, lies_text, verschluessele_text
from app.module.verbindlichkeiten.db.modelle import GLAEUBIGERTEXTE, Glaeubiger

# Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Überschriften der übertragenen
# Felder in der Notiz.
VERTRETER: Final = "Vertreter: "
KONTAKT: Final = "Kontakt: "


def altangaben_als_text(vertreter: str | None, kontakt: str | None) -> str | None:
    """Der Text für die Notiz; ``None``, wenn beide Felder leer sind oder nur Leerraum."""
    teile = [
        kopf + wert.strip()
        for kopf, wert in ((VERTRETER, vertreter), (KONTAKT, kontakt))
        if wert is not None and wert.strip()
    ]
    return "\n".join(teile) or None


def uebertrage_altangaben(
    session: Session,
    haushalt_id: uuid.UUID,
    bund: Schluesselbund,
    *,
    tabelle: Texttabelle,
    glaeubiger_id: uuid.UUID | None = None,
) -> int:
    """Freie Felder der Gläubiger des Haushalts in ihre Notiz übertragen (ohne Commit).

    ``tabelle`` ist die Anmeldung der Gläubiger beim Kern (``db.texte.GLAEUBIGER``); mit
    ``glaeubiger_id`` nur dieser eine Gläubiger. Liefert die Zahl der übertragenen Gläubiger.
    """
    abfrage = select(Glaeubiger).where(
        Glaeubiger.haushalt_id == haushalt_id,
        or_(Glaeubiger.vertreter.is_not(None), Glaeubiger.kontakt.is_not(None)),
    )
    if glaeubiger_id is not None:
        abfrage = abfrage.where(Glaeubiger.id == glaeubiger_id)
    uebertragen = 0
    for glaeubiger in session.scalars(abfrage.with_for_update()):
        notiz: str | None = None
        if glaeubiger.notiz is not None and glaeubiger.schluesselversion is not None:
            gelesen = lies_text(
                bund,
                tabelle,
                "notiz",
                glaeubiger.id,
                glaeubiger.schluesselversion,
                glaeubiger.notiz,
            )
            if gelesen is NICHT_LESBAR:
                continue
            notiz = gelesen
        alt = altangaben_als_text(glaeubiger.vertreter, glaeubiger.kontakt)
        if alt is not None:
            neu = f"{notiz}\n\n{alt}" if notiz else alt
            if len(neu) > GLAEUBIGERTEXTE["notiz"]:
                continue
            glaeubiger.notiz = verschluessele_text(
                bund.dek, tabelle, "notiz", glaeubiger.id, bund.version, neu
            )
            glaeubiger.schluesselversion = bund.version
        glaeubiger.vertreter = None
        glaeubiger.kontakt = None
        uebertragen += 1
    session.flush()
    return uebertragen
