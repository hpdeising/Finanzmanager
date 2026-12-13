# SPDX-License-Identifier: AGPL-3.0-or-later
"""AES-256-GCM der Dokumente mit dem DEK (Fachkonzept 11.1)."""

import os
import uuid

from app.kern.dokumente.verschluesselung import entschluessele, verschluessele

SCHLUESSELVERSION = 1

DEK = bytes(range(32))


def test_nur_mit_schluessel_id_und_version() -> None:
    dokument_id = uuid.uuid4()
    inhalt = verschluessele(DEK, dokument_id, SCHLUESSELVERSION, b"Klartext")
    assert b"Klartext" not in inhalt
    assert len(inhalt) == 12 + len(b"Klartext") + 16
    assert entschluessele(DEK, dokument_id, SCHLUESSELVERSION, inhalt) == b"Klartext"
    assert entschluessele(os.urandom(32), dokument_id, SCHLUESSELVERSION, inhalt) is None
    assert entschluessele(DEK, uuid.uuid4(), SCHLUESSELVERSION, inhalt) is None
    assert entschluessele(DEK, dokument_id, SCHLUESSELVERSION + 1, inhalt) is None
    verfaelscht = inhalt[:-1] + bytes([inhalt[-1] ^ 1])
    assert entschluessele(DEK, dokument_id, SCHLUESSELVERSION, verfaelscht) is None
    assert entschluessele(DEK, dokument_id, SCHLUESSELVERSION, inhalt[:27]) is None


def test_jedes_mal_eine_neue_nonce() -> None:
    dokument_id = uuid.uuid4()
    erste = verschluessele(DEK, dokument_id, SCHLUESSELVERSION, b"gleich")
    zweite = verschluessele(DEK, dokument_id, SCHLUESSELVERSION, b"gleich")
    assert erste[:12] != zweite[:12]
