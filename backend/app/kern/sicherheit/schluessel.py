# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselmodell für Dokumente (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

Ein Haushaltsschlüssel (DEK, 256 Bit) verschlüsselt später die Dokumente mit AES-256-GCM. Er
wird nie im Klartext gespeichert, sondern je Benutzer zweimal umschlossen:

- mit einem Schlüssel aus dem Passwort (Argon2id mit eigenem Salz, getrennt vom Hash für die
  Anmeldung) und
- mit einem Schlüssel aus dem Wiederherstellungsschlüssel (Recovery-Key), ebenso abgeleitet.

Umschlossen wird mit AES-256-GCM; die zusätzlichen Daten (AAD) nennen Art und Benutzer, sodass
sich ein Umschlag nicht unter einen anderen Benutzer oder eine andere Art legen lässt.

Während einer Sitzung liegt der DEK in der Sitzungszeile, umschlossen mit einem Schlüssel, den
HKDF-SHA256 aus dem Sitzungstoken ableitet. Das Token steht nur im Cookie; die Datenbank allein
öffnet den DEK also nicht.

Nur etablierte Bibliotheken (CLAUDE.md, Sicherheit): ``cryptography`` für AES-GCM und HKDF,
``argon2-cffi`` für Argon2id. Keine Funktion hier schreibt Schlüssel, Passwörter oder Tokens in
Logs oder Meldungen.
"""

import base64
import os
import re
import secrets
import uuid
from dataclasses import dataclass
from typing import Final, Literal

from argon2 import PasswordHasher, Type
from argon2.low_level import hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DEK_LAENGE: Final = 32
SALZ_LAENGE: Final = 16
NONCE_LAENGE: Final = 12
TAG_LAENGE: Final = 16
UMSCHLAG_LAENGE: Final = NONCE_LAENGE + DEK_LAENGE + TAG_LAENGE

WIEDERHERSTELLUNG_BYTES: Final = 20  # 160 Bit, 32 Zeichen Base32
_GRUPPE: Final = 4
_BASE32: Final = re.compile(r"[A-Z2-7]{32}")
# Base32 nach RFC 4648 kennt 0, 1 und 8 nicht; beim Abschreiben werden sie oft mit O, I und B
# verwechselt.
_VERWECHSLUNGEN: Final = str.maketrans({"0": "O", "1": "I", "8": "B"})
_TRENNER: Final = re.compile(r"[\s\-]+")

_SITZUNG_INFO: Final = b"finanzmanager/sitzung/dek"

Art = Literal["passwort", "wiederherstellung"]


@dataclass(frozen=True, slots=True)
class KdfParameter:
    """Parameter von Argon2id für die Ableitung eines Schlüssels; je Umschlag gespeichert."""

    speicher: int
    durchlaeufe: int
    parallel: int


def kdf_parameter(hasher: PasswordHasher) -> KdfParameter:
    """Dieselben Parameter wie für den Passwort-Hash (RFC 9106; Tests: billiger)."""
    return KdfParameter(
        speicher=hasher.memory_cost, durchlaeufe=hasher.time_cost, parallel=hasher.parallelism
    )


def neuer_dek() -> bytes:
    """Neuer Haushaltsschlüssel mit 256 Bit."""
    return AESGCM.generate_key(bit_length=8 * DEK_LAENGE)


def neues_salz() -> bytes:
    return secrets.token_bytes(SALZ_LAENGE)


def leite_ab(geheimnis: str, salz: bytes, parameter: KdfParameter) -> bytes:
    """Schlüssel mit 256 Bit aus Passwort oder Wiederherstellungsschlüssel (Argon2id)."""
    return hash_secret_raw(
        secret=geheimnis.encode("utf-8"),
        salt=salz,
        time_cost=parameter.durchlaeufe,
        memory_cost=parameter.speicher,
        parallelism=parameter.parallel,
        hash_len=DEK_LAENGE,
        type=Type.ID,
    )


def zusatzdaten(art: Art, benutzer_id: uuid.UUID) -> bytes:
    return f"finanzmanager/dek/{art}/{benutzer_id}".encode("ascii")


def umschliesse(schluessel: bytes, dek: bytes, zusatz: bytes) -> bytes:
    """DEK mit AES-256-GCM umschließen; Ergebnis: Nonce, Chiffrat und Tag."""
    nonce = os.urandom(NONCE_LAENGE)
    return nonce + AESGCM(schluessel).encrypt(nonce, dek, zusatz)


def oeffne(schluessel: bytes, umschlag: bytes, zusatz: bytes) -> bytes | None:
    """DEK aus dem Umschlag; ``None``, wenn Schlüssel oder Zusatzdaten nicht passen."""
    if len(umschlag) != UMSCHLAG_LAENGE:
        return None
    try:
        return AESGCM(schluessel).decrypt(umschlag[:NONCE_LAENGE], umschlag[NONCE_LAENGE:], zusatz)
    except InvalidTag:
        return None


# --- Wiederherstellungsschlüssel ----------------------------------------------------------------


def neuer_wiederherstellungsschluessel() -> str:
    """160 Bit, Base32 in acht Gruppen zu vier Zeichen, etwa ``ABCD-EFGH-…``."""
    zeichen = base64.b32encode(secrets.token_bytes(WIEDERHERSTELLUNG_BYTES)).decode("ascii")
    return "-".join(zeichen[i : i + _GRUPPE] for i in range(0, len(zeichen), _GRUPPE))


def normalisiere_wiederherstellungsschluessel(eingabe: str) -> str | None:
    """Kanonische Form einer Eingabe (ohne Trenner, groß); ``None`` bei falschem Format.

    Leerzeichen und Bindestriche zählen nicht, Kleinbuchstaben gelten als groß, und 0, 1, 8
    werden als O, I, B gelesen.
    """
    zeichen = _TRENNER.sub("", eingabe).upper().translate(_VERWECHSLUNGEN)
    return zeichen if _BASE32.fullmatch(zeichen) else None


# --- Sitzung ------------------------------------------------------------------------------------


def _sitzungsschluessel(token: str) -> bytes:
    hkdf = HKDF(algorithm=SHA256(), length=DEK_LAENGE, salt=None, info=_SITZUNG_INFO)
    return hkdf.derive(bytes.fromhex(token))


def umschliesse_fuer_sitzung(token: str, token_hash: str, dek: bytes) -> bytes:
    """DEK für die Sitzungszeile; nur mit dem Token aus dem Cookie wieder zu öffnen."""
    return umschliesse(_sitzungsschluessel(token), dek, token_hash.encode("ascii"))


def oeffne_aus_sitzung(token: str, token_hash: str, umschlag: bytes) -> bytes | None:
    return oeffne(_sitzungsschluessel(token), umschlag, token_hash.encode("ascii"))
