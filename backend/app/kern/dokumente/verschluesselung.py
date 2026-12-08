# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselung der Dokumente mit dem DEK (Fachkonzept 11.1, E-08).

AES-256-GCM aus ``cryptography``, keine eigene Kryptografie (CLAUDE.md). Je Dokument eine
zufällige Nonce mit 96 Bit; gespeichert werden Nonce, Chiffrat und Tag hintereinander. Die
Zusatzdaten nennen ID und Schlüsselversion des Dokuments: Eine Datei, die unter einer anderen
ID liegt oder zu einer anderen Version gehört, lässt sich nicht entschlüsseln.
"""

import os
import uuid
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SCHLUESSELVERSION: Final = 1
"""Version des DEK, mit dem neue Dokumente verschlüsselt werden."""
NONCE_LAENGE: Final = 12
TAG_LAENGE: Final = 16


def zusatzdaten(dokument_id: uuid.UUID, schluesselversion: int) -> bytes:
    return f"finanzmanager/dokument/{dokument_id}/{schluesselversion}".encode()


def verschluessele(
    dek: bytes, dokument_id: uuid.UUID, schluesselversion: int, klartext: bytes
) -> bytes:
    nonce = os.urandom(NONCE_LAENGE)
    return nonce + AESGCM(dek).encrypt(nonce, klartext, zusatzdaten(dokument_id, schluesselversion))


def entschluessele(
    dek: bytes, dokument_id: uuid.UUID, schluesselversion: int, inhalt: bytes
) -> bytes | None:
    """Klartext; ``None``, wenn Schlüssel, ID, Version oder Inhalt nicht passen."""
    if len(inhalt) < NONCE_LAENGE + TAG_LAENGE:
        return None
    try:
        return AESGCM(dek).decrypt(
            inhalt[:NONCE_LAENGE],
            inhalt[NONCE_LAENGE:],
            zusatzdaten(dokument_id, schluesselversion),
        )
    except InvalidTag:
        return None
