# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherungsschlüssel des Haushalts (Fachkonzept 11.1, E-44).

Eine Sicherung soll entstehen können, ohne dass jemand angemeldet ist (tägliche Sicherung ab
M9), sich aber nur mit Passwort oder Wiederherstellungsschlüssel öffnen lassen. Deshalb hat
jeder Haushalt ein Schlüsselpaar für HPKE nach RFC 9180 (KEM X25519, KDF HKDF-SHA256, AEAD
AES-256-GCM):

- Der öffentliche Schlüssel liegt im Klartext in der Datenbank und verschlüsselt den Dump.
- Der private Schlüssel ist mit dem DEK umschlossen, wie ein Umschlag des DEK selbst
  (AES-256-GCM, Zusatzdaten nennen den Haushalt). Der Kopf jeder Sicherung trägt ihn und die
  Umschläge des DEK zum Zeitpunkt der Sicherung.

Angelegt wird das Paar, sobald der DEK in der Hand ist: bei Einrichtung und Anmeldung. Ein
Schlüsselwechsel ersetzt es (E-52).

Nur etablierte Bibliotheken (CLAUDE.md, Sicherheit): HPKE und AES-GCM aus ``cryptography``.
"""

import uuid
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.sicherheit.schluessel import SUITE, oeffne, umschliesse
from app.kern.sicherung.modelle import Sicherungsschluessel


def zusatzdaten(haushalt_id: uuid.UUID) -> bytes:
    return f"finanzmanager/sicherung/{haushalt_id}".encode("ascii")


def neues_schluesselpaar(haushalt_id: uuid.UUID, dek: bytes) -> tuple[bytes, bytes]:
    """Öffentlicher Schlüssel (32 Byte) und mit dem DEK umschlossener privater (60 Byte)."""
    privat = X25519PrivateKey.generate()
    roh = privat.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    oeffentlich = privat.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return oeffentlich, umschliesse(dek, roh, zusatzdaten(haushalt_id))


def oeffne_privat(haushalt_id: uuid.UUID, dek: bytes, umschlag: bytes) -> X25519PrivateKey | None:
    """Privater Schlüssel; ``None``, wenn DEK oder Haushalt nicht passen."""
    roh = oeffne(dek, umschlag, zusatzdaten(haushalt_id))
    return None if roh is None else X25519PrivateKey.from_private_bytes(roh)


def verschluessele(oeffentlich: bytes, klartext: bytes, info: bytes) -> bytes:
    """HPKE im Einmal-Modus (RFC 9180, Base Mode): gekapselter Schlüssel und Chiffrat."""
    return SUITE.encrypt(klartext, X25519PublicKey.from_public_bytes(oeffentlich), info=info)


def entschluessele(privat: X25519PrivateKey, chiffrat: bytes, info: bytes) -> bytes | None:
    """Klartext; ``None``, wenn Schlüssel, Kopf oder Inhalt nicht passen."""
    try:
        return SUITE.decrypt(chiffrat, privat, info=info)
    except InvalidTag:
        return None


def sicherungsschluessel(session: Session, haushalt_id: uuid.UUID) -> Sicherungsschluessel | None:
    return session.scalar(
        select(Sicherungsschluessel).where(Sicherungsschluessel.haushalt_id == haushalt_id)
    )


def stelle_sicherungsschluessel_sicher(
    session: Session, *, haushalt_id: uuid.UUID, dek: bytes
) -> None:
    """Schlüsselpaar anlegen, falls der Haushalt noch keines hat; sonst nichts.

    Zwei gleichzeitige Anmeldungen legen höchstens eines an (``ON CONFLICT DO NOTHING``).
    Committet nicht.
    """
    if sicherungsschluessel(session, haushalt_id) is not None:
        return
    oeffentlich, privat = neues_schluesselpaar(haushalt_id, dek)
    session.execute(
        insert(Sicherungsschluessel)
        .values(haushalt_id=haushalt_id, oeffentlich=oeffentlich, privat=privat)
        .on_conflict_do_nothing(index_elements=[Sicherungsschluessel.haushalt_id])
    )


def ersetze_sicherungsschluessel(
    session: Session, *, haushalt_id: uuid.UUID, dek: bytes, zeitpunkt: datetime
) -> None:
    """Neues Schlüsselpaar der Sicherung beim Schlüsselwechsel (E-52); committet nicht.

    Die entfernte Person kann den alten privaten Schlüssel aus einer älteren Sicherung kennen.
    Neue Sicherungen verschlüsselt deshalb ein neues Paar, dessen privater Schlüssel mit dem
    neuen DEK umschlossen ist. Ältere Sicherungen tragen ihren eigenen Schlüssel im Kopf.
    """
    vorhanden = sicherungsschluessel(session, haushalt_id)
    if vorhanden is None:
        stelle_sicherungsschluessel_sicher(session, haushalt_id=haushalt_id, dek=dek)
        return
    oeffentlich, privat = neues_schluesselpaar(haushalt_id, dek)
    vorhanden.oeffentlich = oeffentlich
    vorhanden.privat = privat
    vorhanden.angelegt_am = zeitpunkt
    session.flush()
