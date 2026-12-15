# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemerkter Absender der Schreiben (Fachkonzept Kap. 9, E-47).

Auf Wunsch merkt sich das Programm den Absender am Benutzer, verschlüsselt mit dem DEK des
Haushalts als angemeldeter Text des Kerns (Kap. 11.1, E-62; ``db.texte``). Die Zusatzdaten
nennen Tabelle, Spalte, Benutzer und Schlüsselversion; ein Chiffrat, das in die Zeile eines
anderen Benutzers kopiert wird, öffnet sich dort nicht. Lässt sich ein gemerkter Absender nicht
öffnen, gilt er als nicht gemerkt: Der Benutzer gibt ihn neu ein, und das nächste Merken
überschreibt ihn. Protokolliert wird nichts vom Inhalt.

Geschrieben wird mit der aktuellen Schlüsselversion des Haushalts. Neu verschlüsselt beim
Schlüsselwechsel (E-52) der Kern, weil die Tabelle bei ihm angemeldet ist.
"""

import json
import uuid
from typing import cast

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.sicherheit import schluesselbund_des_benutzers
from app.kern.texte import lies_text, verschluessele_text
from app.module.verbindlichkeiten.db import Absender
from app.module.verbindlichkeiten.db.texte import ABSENDER
from app.module.verbindlichkeiten.schreiben.kontext import Postanschrift


def _als_text(absender: Postanschrift) -> str:
    daten = {
        "name": absender.name,
        "zeilen": list(absender.zeilen),
        "plz": absender.plz,
        "ort": absender.ort,
    }
    return json.dumps(daten, ensure_ascii=False, separators=(",", ":"))


def _als_anschrift(klartext: str) -> Postanschrift | None:
    try:
        daten: object = json.loads(klartext)
    except ValueError:
        return None
    if not isinstance(daten, dict):
        return None
    felder = cast("dict[str, object]", daten)
    name, zeilen, plz, ort = (felder.get(k) for k in ("name", "zeilen", "plz", "ort"))
    if not (isinstance(name, str) and isinstance(plz, str) and isinstance(ort, str)):
        return None
    if not isinstance(zeilen, list):
        return None
    liste = cast("list[object]", zeilen)
    texte = tuple(z for z in liste if isinstance(z, str))
    if len(texte) != len(liste):
        return None
    return Postanschrift(name, texte, plz, ort)


def lies_absender(session: Session, *, benutzer_id: uuid.UUID, dek: bytes) -> Postanschrift | None:
    """Gemerkter Absender; ``None``, wenn keiner gemerkt ist oder er sich nicht öffnet."""
    zeile = session.execute(
        select(Absender.inhalt, Absender.schluesselversion).where(
            Absender.benutzer_id == benutzer_id
        )
    ).one_or_none()
    if zeile is None:
        return None
    text = lies_text(
        schluesselbund_des_benutzers(session, benutzer_id, dek),
        ABSENDER,
        "inhalt",
        benutzer_id,
        zeile.schluesselversion,
        zeile.inhalt,
    )
    return _als_anschrift(text) if isinstance(text, str) else None


def merke_absender(
    session: Session, *, benutzer_id: uuid.UUID, dek: bytes, absender: Postanschrift
) -> None:
    """Absender merken; ein schon gemerkter wird ersetzt (ohne Commit)."""
    version = schluesselbund_des_benutzers(session, benutzer_id, dek).version
    inhalt = verschluessele_text(dek, ABSENDER, "inhalt", benutzer_id, version, _als_text(absender))
    anweisung = insert(Absender).values(
        benutzer_id=benutzer_id, inhalt=inhalt, schluesselversion=version
    )
    session.execute(
        anweisung.on_conflict_do_update(
            index_elements=[Absender.benutzer_id],
            set_={
                "inhalt": anweisung.excluded.inhalt,
                "schluesselversion": anweisung.excluded.schluesselversion,
                "geaendert_am": func.now(),
            },
        )
    )


def vergiss_absender(session: Session, *, benutzer_id: uuid.UUID) -> bool:
    """Gemerkten Absender löschen (ohne Commit); ``True``, wenn einer gemerkt war."""
    geloescht = session.execute(
        delete(Absender).where(Absender.benutzer_id == benutzer_id).returning(Absender.benutzer_id)
    ).all()
    return bool(geloescht)
