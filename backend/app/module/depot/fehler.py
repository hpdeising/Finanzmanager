# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fachliche Fehler des Moduls Depot. Keine Meldung nennt Namen, Stückzahlen oder Beträge."""

__all__ = ["EingabeUngueltigError", "NichtMoeglichError", "UnbekanntError"]


class UnbekanntError(LookupError):
    """Den Eintrag gibt es nicht, oder er gehört der Person nicht."""


class NichtMoeglichError(ValueError):
    """Der Eintrag lässt die Änderung in seinem jetzigen Stand nicht zu."""


class EingabeUngueltigError(ValueError):
    """Eine Angabe ist ungültig."""
