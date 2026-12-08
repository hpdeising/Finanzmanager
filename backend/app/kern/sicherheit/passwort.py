# SPDX-License-Identifier: AGPL-3.0-or-later
"""Passwörter: Regeln und Hash mit Argon2id (Fachkonzept 11.1; CLAUDE.md, Sicherheit).

Gehasht wird mit ``argon2-cffi``, nie mit eigener Kryptografie. Die Parameter sind die zweite
Empfehlung aus RFC 9106 (Abschnitt 4): Argon2id, 64 MiB Speicher, drei Durchläufe, vier
Lanes. Tests dürfen einen billigeren Hasher übergeben; die Anwendung nutzt immer diesen.

Regeln nach NIST SP 800-63B: mindestens 12 Zeichen, keine Vorgaben zur Zusammensetzung. Die
Obergrenze schützt nur vor übergroßen Eingaben.
"""

from typing import Final

from argon2 import PasswordHasher, profiles

MINDESTLAENGE: Final = 12
HOECHSTLAENGE: Final = 1024

STANDARD_HASHER: Final = PasswordHasher.from_parameters(profiles.RFC_9106_LOW_MEMORY)


class PasswortUngueltigError(ValueError):
    """Das Passwort erfüllt die Regeln nicht; die Meldung nennt nie das Passwort."""


def pruefe_passwortregeln(passwort: str) -> None:
    """Mindestens 12 und höchstens 1024 Zeichen.

    Raises:
        PasswortUngueltigError: wenn eine Regel verletzt ist.
    """
    if len(passwort) < MINDESTLAENGE:
        msg = f"Das Passwort braucht mindestens {MINDESTLAENGE} Zeichen."
        raise PasswortUngueltigError(msg)
    if len(passwort) > HOECHSTLAENGE:
        msg = f"Das Passwort darf höchstens {HOECHSTLAENGE} Zeichen haben."
        raise PasswortUngueltigError(msg)
