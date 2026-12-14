# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemerkter Absender der Schreiben (Fachkonzept Kap. 9, E-47).

Auf Wunsch merkt sich das Programm den Absender am Benutzer, verschlüsselt mit dessen DEK
(Kap. 11.1). Die Zusatzdaten der Verschlüsselung nennen Benutzer und Schlüsselversion; ein
Chiffrat, das in die Zeile eines anderen Benutzers kopiert wird, öffnet sich dort nicht.
Lässt sich ein gemerkter Absender nicht öffnen, gilt er als nicht gemerkt: Der Benutzer gibt
ihn neu ein, und das nächste Merken überschreibt ihn. Protokolliert wird nichts vom Inhalt.

Geschrieben wird mit der aktuellen Schlüsselversion des Haushalts. Beim Schlüsselwechsel (E-52)
verschlüsselt ``verschluessele_neu`` alle Absender des Haushalts neu; das Modul meldet die
Funktion dafür beim Kern an.
"""

import json
import uuid
from typing import cast

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.schluesselwechsel import REGISTER
from app.kern.sicherheit import Benutzer, Schluesselbund, schluesselbund_des_benutzers
from app.kern.sicherheit.daten import entschluessele_daten, verschluessele_daten
from app.module.verbindlichkeiten.db import Absender
from app.module.verbindlichkeiten.schreiben.kontext import Postanschrift


def _zweck(benutzer_id: uuid.UUID, version: int) -> str:
    return f"verbindlichkeiten/absender/{benutzer_id}/{version}"


def _als_text(absender: Postanschrift) -> bytes:
    daten = {
        "name": absender.name,
        "zeilen": list(absender.zeilen),
        "plz": absender.plz,
        "ort": absender.ort,
    }
    return json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode()


def _als_anschrift(klartext: bytes) -> Postanschrift | None:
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
    schluessel = schluesselbund_des_benutzers(session, benutzer_id, dek).dek_fuer(
        zeile.schluesselversion
    )
    if schluessel is None:
        return None
    klartext = entschluessele_daten(
        schluessel, _zweck(benutzer_id, zeile.schluesselversion), zeile.inhalt
    )
    return None if klartext is None else _als_anschrift(klartext)


def merke_absender(
    session: Session, *, benutzer_id: uuid.UUID, dek: bytes, absender: Postanschrift
) -> None:
    """Absender merken; ein schon gemerkter wird ersetzt (ohne Commit)."""
    version = schluesselbund_des_benutzers(session, benutzer_id, dek).version
    inhalt = verschluessele_daten(dek, _zweck(benutzer_id, version), _als_text(absender))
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


def verschluessele_neu(session: Session, haushalt_id: uuid.UUID, bund: Schluesselbund) -> None:
    """Absender des Haushalts mit der alten Schlüsselversion mit dem neuen DEK verschlüsseln
    (E-52). Einer, der sich nicht öffnen lässt, bleibt, wie er ist: Er gilt ohnehin als nicht
    gemerkt."""
    if bund.alte_version is None or bund.alter_dek is None:
        return
    zeilen = session.scalars(
        select(Absender)
        .join(Benutzer, Benutzer.id == Absender.benutzer_id)
        .where(Benutzer.haushalt_id == haushalt_id, Absender.schluesselversion == bund.alte_version)
    ).all()
    for zeile in zeilen:
        klartext = entschluessele_daten(
            bund.alter_dek, _zweck(zeile.benutzer_id, bund.alte_version), zeile.inhalt
        )
        if klartext is None:
            continue
        zeile.inhalt = verschluessele_daten(
            bund.dek, _zweck(zeile.benutzer_id, bund.version), klartext
        )
        zeile.schluesselversion = bund.version
    session.flush()


REGISTER.melde_an("verbindlichkeiten.absender", verschluessele_neu)
