# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemerkter Absender der Schreiben (Fachkonzept Kap. 9, E-47).

Auf Wunsch merkt sich das Programm den Absender am Benutzer, verschlüsselt mit dem DEK des
Haushalts als angemeldeter Text des Kerns (Kap. 11.1, E-62). Die Zusatzdaten
nennen Tabelle, Spalte, Benutzer und Schlüsselversion; ein Chiffrat, das in die Zeile eines
anderen Benutzers kopiert wird, öffnet sich dort nicht. Lässt sich ein gemerkter Absender nicht
öffnen, gilt er als nicht gemerkt: Der Benutzer gibt ihn neu ein, und das nächste Merken
überschreibt ihn. Protokolliert wird nichts vom Inhalt.

Geschrieben wird mit der aktuellen Schlüsselversion des Haushalts. Neu verschlüsselt beim
Schlüsselwechsel (E-52) der Kern, weil die Tabelle bei ihm angemeldet ist. Bestand aus der Zeit
vor E-62 trägt Zusatzdaten ohne Spalte; er bleibt lesbar und kommt beim nächsten Merken oder
Schlüsselwechsel ins neue Format.
"""

import json
import uuid
from datetime import datetime
from typing import Final, cast

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    delete,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.kern.db import Basis
from app.kern.dokumente.anschrift import Postanschrift
from app.kern.sicherheit import Benutzer, schluesselbund_des_benutzers
from app.kern.texte import REGISTER, Texttabelle, lies_text, verschluessele_text


class Absender(Basis):
    """Gemerkter Absender der Schreiben eines Benutzers (Kap. 9, E-47, Migration 0015).

    ``inhalt`` ist die Postanschrift, verschlüsselt mit dem DEK des Benutzers (Kap. 11.1).
    Die Spalte ``benutzer_id`` ändert sich nie.
    """

    __tablename__ = "absender"
    __table_args__ = (
        CheckConstraint("octet_length(inhalt) BETWEEN 29 AND 16384", name="inhalt_laenge"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    inhalt: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    geaendert_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


def _absender_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Absender.benutzer_id.in_(select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id))


def _absender_altes_format(zeile: str, version: int) -> str:
    return f"verbindlichkeiten/absender/{zeile}/{version}"


# Kennung und altes Format stehen in den Zusatzdaten gemerkter Absender und bleiben, wie sie
# waren, als die Tabelle noch zum Modul Verbindlichkeiten gehörte.
ABSENDER: Final = Texttabelle(
    kennung="verbindlichkeiten.absender",
    modell=Absender,
    spalten=("inhalt",),
    haushalt=_absender_im_haushalt,
    altes_format=_absender_altes_format,
)
REGISTER.melde_an(ABSENDER)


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
