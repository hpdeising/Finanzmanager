# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fachliche Fehler des Moduls Konten. Keine Meldung nennt Namen, IBANs oder Beträge."""

from collections.abc import Sequence

from app.kern.geld import waehrungsname


class EingabeUngueltigError(ValueError):
    """Eine Angabe ist ungültig."""


class UnbekanntError(LookupError):
    """Den Eintrag gibt es nicht, oder die Person sieht ihn nicht."""


class KeinRechtError(PermissionError):
    """Die Person sieht den Eintrag, darf ihn aber nicht ändern (E-68)."""


class NichtMoeglichError(ValueError):
    """Der Eintrag lässt die Änderung in seinem jetzigen Stand nicht zu."""


class WaehrungPasstNichtError(NichtMoeglichError):
    """Die Datei nennt eine andere Währung als die des Kontos oder mehrere (Kap. 8, E-77)."""

    def __init__(self, waehrung: str, der_datei: Sequence[str]) -> None:
        namen = " und ".join(waehrungsname(w) for w in der_datei)
        if len(der_datei) > 1:
            msg = (
                f"Die Datei enthält mehrere Währungen: {namen}. Exportiere bei deiner Bank für"
                " jede Währung eine eigene Datei."
            )
        else:
            msg = (
                f"Die Datei ist in {namen}, dieses Konto in {waehrungsname(waehrung)}. Lies sie in"
                " ein Konto mit der passenden Währung ein."
            )
        super().__init__(msg)
        self.waehrungen = tuple(der_datei)
