# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselmodell für Dokumente (Fachkonzept 11.1, Entscheidung vom 08.12.2026).

Ein Haushaltsschlüssel (DEK, 256 Bit) verschlüsselt später die Dokumente mit AES-256-GCM. Er
wird nie im Klartext gespeichert, sondern je Benutzer zweimal umschlossen:

- mit einem Schlüssel aus dem Passwort (Argon2id mit eigenem Salz, getrennt vom Hash für die
  Anmeldung) und
- mit einem Schlüssel aus dem Wiederherstellungsschlüssel (Recovery-Key), ebenso abgeleitet.

Umschlossen wird mit AES-256-GCM; die zusätzlichen Daten (AAD) nennen Art und Benutzer, sodass
sich ein Umschlag nicht unter einen anderen Benutzer oder eine andere Art legen lässt.

Ab M9a (E-51) umschließen Passwort und Wiederherstellungsschlüssel nicht mehr den DEK, sondern
den privaten Schlüssel eines Schlüsselpaars je Benutzer (X25519). Den DEK hält jeder Benutzer
als HPKE-Umschlag an seinen öffentlichen Schlüssel (RFC 9180, KEM X25519, KDF HKDF-SHA256,
AEAD AES-256-GCM, dieselbe Suite wie die Sicherung); die Kontextinformation nennt Haushalt,
Benutzer und Schlüsselversion. So stellt der Server den DEK zu, ohne Passwörter zu kennen.

Während einer Sitzung liegt der DEK in der Sitzungszeile, umschlossen mit einem Schlüssel, den
HKDF-SHA256 aus dem Sitzungstoken ableitet. Das Token steht nur im Cookie; die Datenbank allein
öffnet den DEK also nicht.

Nur etablierte Bibliotheken (CLAUDE.md, Sicherheit): ``cryptography`` für AES-GCM, HKDF und HPKE,
``argon2-cffi`` für Argon2id. Keine Funktion hier schreibt Schlüssel, Passwörter oder Tokens in
Logs oder Meldungen.
"""

import base64
import hashlib
import os
import re
import secrets
import uuid
from dataclasses import dataclass
from typing import Final, Literal

from argon2 import PasswordHasher, Type
from argon2.low_level import hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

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

# Suite von HPKE für DEK und Sicherung (RFC 9180): KEM X25519, KDF HKDF-SHA256, AEAD AES-256-GCM.
SUITE: Final = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
SCHLUESSEL_LAENGE: Final = 32  # X25519, roh
DEK_UMSCHLAG_LAENGE: Final = SCHLUESSEL_LAENGE + DEK_LAENGE + TAG_LAENGE
ERSTE_SCHLUESSELVERSION: Final = 1

Art = Literal["passwort", "wiederherstellung"]
"""Arten eines Umschlags, die mit Argon2id abgeleitet sind."""
UmschlagArt = Literal["passwort", "wiederherstellung", "sprachmodell"]
"""Alle Arten eines Umschlags; ``sprachmodell`` ab M9c, abgeleitet mit HKDF-SHA256 (E-64)."""
Inhalt = Literal["dek", "privat"]
"""Was ein Umschlag umschließt: den DEK (bis M9) oder den privaten Schlüssel (ab M9a)."""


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


def zusatzdaten(art: UmschlagArt, benutzer_id: uuid.UUID, inhalt: Inhalt = "dek") -> bytes:
    """Zusatzdaten eines Umschlags: Inhalt, Art und Benutzer.

    Ein Umschlag des DEK gilt so nicht als Umschlag des privaten Schlüssels und umgekehrt.
    """
    zweck = "dek" if inhalt == "dek" else "benutzerschluessel"
    return f"finanzmanager/{zweck}/{art}/{benutzer_id}".encode("ascii")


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


# --- Schlüsselpaar je Benutzer und HPKE-Umschlag des DEK (E-51) -----------------------------


def neues_benutzerschluesselpaar() -> tuple[bytes, bytes]:
    """Privater und öffentlicher Schlüssel (X25519, je 32 Byte roh)."""
    privat = X25519PrivateKey.generate()
    return (
        privat.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()),
        privat.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
    )


def dek_info(haushalt_id: uuid.UUID, benutzer_id: uuid.UUID, schluesselversion: int) -> bytes:
    """Kontextinformation des HPKE-Umschlags: Haushalt, Benutzer und Schlüsselversion.

    HPKE bindet sie in den Schlüsselplan (RFC 9180, Abschnitt 5.1); in einer anderen Zeile
    öffnet der Umschlag nicht.
    """
    return f"finanzmanager/dek/{haushalt_id}/{benutzer_id}/{schluesselversion}".encode("ascii")


def umschliesse_dek_fuer(oeffentlich: bytes, dek: bytes, info: bytes) -> bytes:
    """DEK an einen öffentlichen Schlüssel (HPKE, Base Mode): gekapselter Schlüssel, Chiffrat."""
    return SUITE.encrypt(dek, X25519PublicKey.from_public_bytes(oeffentlich), info=info)


def oeffne_dek_mit(privat: bytes, umschlag: bytes, info: bytes) -> bytes | None:
    """DEK aus dem HPKE-Umschlag; ``None``, wenn Schlüssel, Kontext oder Inhalt nicht passen."""
    if len(privat) != SCHLUESSEL_LAENGE or len(umschlag) != DEK_UMSCHLAG_LAENGE:
        return None
    try:
        return SUITE.decrypt(umschlag, X25519PrivateKey.from_private_bytes(privat), info=info)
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


# --- Zugangstoken eines Sprachmodells (M9c, E-64) -----------------------------------------------

ZUGANGSTOKEN_BYTES: Final = 32  # 256 Bit, 52 Zeichen Base32
_ZUGANGSTOKEN: Final = re.compile(r"[A-Z2-7]{52}")
_ZUGANGSTOKEN_INFO: Final = b"finanzmanager/sprachmodell/benutzerschluessel"


def neues_zugangstoken() -> str:
    """256 Bit Zufall, Base32 in Gruppen zu vier Zeichen wie der Wiederherstellungsschlüssel."""
    zeichen = base64.b32encode(secrets.token_bytes(ZUGANGSTOKEN_BYTES)).decode("ascii")
    zeichen = zeichen.rstrip("=")
    return "-".join(zeichen[i : i + _GRUPPE] for i in range(0, len(zeichen), _GRUPPE))


def normalisiere_zugangstoken(eingabe: str) -> str | None:
    """Kanonische Form eines Zugangstokens (ohne Trenner, groß); ``None`` bei falschem Format.

    Wie beim Wiederherstellungsschlüssel zählen Leerzeichen und Bindestriche nicht, und 0, 1, 8
    werden als O, I, B gelesen.
    """
    zeichen = _TRENNER.sub("", eingabe).upper().translate(_VERWECHSLUNGEN)
    return zeichen if _ZUGANGSTOKEN.fullmatch(zeichen) else None


def zugangstoken_hash(kanonisch: str) -> str:
    """SHA-256 der kanonischen Form, hexadezimal; nur er wird gespeichert, nie das Token."""
    return hashlib.sha256(kanonisch.encode("ascii")).hexdigest()


def leite_aus_zugangstoken_ab(kanonisch: str, salz: bytes) -> bytes:
    """Schlüssel mit 256 Bit aus dem Zugangstoken (HKDF-SHA256 mit eigenem Salz).

    Das Token ist schon 256 Bit Zufall; eine Dehnung mit Argon2id wie beim Passwort bringt
    nichts (Fachkonzept 11.1, technische Festlegung im Rahmen von E-64).
    """
    roh = base64.b32decode(kanonisch + "=" * (-len(kanonisch) % 8))
    hkdf = HKDF(algorithm=SHA256(), length=DEK_LAENGE, salt=salz, info=_ZUGANGSTOKEN_INFO)
    return hkdf.derive(roh)


# --- Sitzung ------------------------------------------------------------------------------------


def _sitzungsschluessel(token: str) -> bytes:
    hkdf = HKDF(algorithm=SHA256(), length=DEK_LAENGE, salt=None, info=_SITZUNG_INFO)
    return hkdf.derive(bytes.fromhex(token))


def umschliesse_fuer_sitzung(token: str, token_hash: str, dek: bytes) -> bytes:
    """DEK für die Sitzungszeile; nur mit dem Token aus dem Cookie wieder zu öffnen."""
    return umschliesse(_sitzungsschluessel(token), dek, token_hash.encode("ascii"))


def oeffne_aus_sitzung(token: str, token_hash: str, umschlag: bytes) -> bytes | None:
    return oeffne(_sitzungsschluessel(token), umschlag, token_hash.encode("ascii"))
