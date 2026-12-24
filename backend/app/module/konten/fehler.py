# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fachliche Fehler des Moduls Konten. Keine Meldung nennt Namen, IBANs oder Beträge."""


class EingabeUngueltigError(ValueError):
    """Eine Angabe ist ungültig."""


class UnbekanntError(LookupError):
    """Den Eintrag gibt es nicht, oder die Person sieht ihn nicht."""


class KeinRechtError(PermissionError):
    """Die Person sieht den Eintrag, darf ihn aber nicht ändern (E-68)."""


class NichtMoeglichError(ValueError):
    """Der Eintrag lässt die Änderung in seinem jetzigen Stand nicht zu."""
