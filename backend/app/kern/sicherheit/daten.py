# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kleine Datensätze mit dem DEK verschlüsseln (Fachkonzept 11.1).

Für Angaben, die in der Datenbank liegen, aber nur für Angemeldete lesbar sein sollen, etwa
den Absender der Schreiben (Kap. 9). AES-256-GCM aus ``cryptography``, keine eigene
Kryptografie (CLAUDE.md). Gespeichert werden Nonce (96 Bit, zufällig), Chiffrat und Tag
hintereinander. Die Zusatzdaten nennen den Zweck, also Art und Eigentümer des Datensatzes
samt Schlüsselversion: Ein Chiffrat, das in eine andere Zeile kopiert wird, lässt sich dort
nicht entschlüsseln.
"""

import os
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_LAENGE: Final = 12
TAG_LAENGE: Final = 16


def zusatzdaten(zweck: str) -> bytes:
    return f"finanzmanager/daten/{zweck}".encode()


def verschluessele_daten(dek: bytes, zweck: str, klartext: bytes) -> bytes:
    nonce = os.urandom(NONCE_LAENGE)
    return nonce + AESGCM(dek).encrypt(nonce, klartext, zusatzdaten(zweck))


def entschluessele_daten(dek: bytes, zweck: str, inhalt: bytes) -> bytes | None:
    """Klartext; ``None``, wenn Schlüssel, Zweck oder Inhalt nicht passen."""
    if len(inhalt) < NONCE_LAENGE + TAG_LAENGE:
        return None
    try:
        return AESGCM(dek).decrypt(inhalt[:NONCE_LAENGE], inhalt[NONCE_LAENGE:], zusatzdaten(zweck))
    except InvalidTag:
        return None
