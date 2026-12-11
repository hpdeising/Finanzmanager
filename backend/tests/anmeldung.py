# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung für Tests der Schnittstelle (Fachkonzept 11.1). Alle Namen sind erfunden.

``GUENSTIG`` hasht mit den kleinsten Parametern von Argon2id, damit nicht jeder Test 64 MiB
und drei Durchläufe aufwendet; die Anwendung selbst nutzt immer ``STANDARD_HASHER``.
"""

import os
from typing import Final

from argon2 import PasswordHasher, profiles
from fastapi.testclient import TestClient

from app.kern.sicherheit import EINMALCODE_VARIABLE
from app.kern.web.abhaengigkeiten import CSRF_HEADER

GUENSTIG: Final = PasswordHasher.from_parameters(profiles.CHEAPEST)
ANMELDENAME: Final = "erika"
PASSWORT: Final = "Kartoffelsalat-42"
# Einmalcode der Einrichtung (Fachkonzept 11.2); tests/conftest.py setzt ihn für jeden Test.
EINMALCODE: Final = "KXRT-4M9P-ZW7Q"


def setze_einmalcode() -> None:
    """Einmalcode wie aus der .env, damit die Einrichtung in Tests wie im Betrieb läuft."""
    os.environ[EINMALCODE_VARIABLE] = EINMALCODE


def richte_ein(
    client: TestClient,
    *,
    bundesland: str = "SH",
    anmeldename: str = ANMELDENAME,
    passwort: str = PASSWORT,
) -> None:
    """Haushalt mit erstem Benutzer einrichten; danach ist der Client angemeldet."""
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": bundesland,
            "anmeldename": anmeldename,
            "passwort": passwort,
            "einmalcode": EINMALCODE,
        },
    )
    assert antwort.status_code == 201, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]


def melde_an(
    client: TestClient, *, anmeldename: str = ANMELDENAME, passwort: str = PASSWORT
) -> None:
    """Anmelden und das CSRF-Token für die folgenden Anfragen setzen."""
    antwort = client.post("/api/anmeldung", json={"anmeldename": anmeldename, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
