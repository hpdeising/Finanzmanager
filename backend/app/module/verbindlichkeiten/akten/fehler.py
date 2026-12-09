# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehler beim Speichern und Laden von Akten."""


class AkteUnbekanntError(LookupError):
    """Die Akte gibt es nicht, oder sie gehört zu einem anderen Haushalt."""


class GlaeubigerUnbekanntError(LookupError):
    """Den Gläubiger gibt es nicht, oder er gehört zu einem anderen Haushalt."""


class EreignisUnbekanntError(LookupError):
    """Das Ereignis gibt es nicht, oder es gehört zu einer anderen Akte."""


class AkteHatBuchungenError(Exception):
    """Die Akte hat Buchungen; sie wird nicht gelöscht, nur geschlossen (E-45)."""


class AblageFehltError(RuntimeError):
    """Die Akte hat Dokumente, aber es ist keine Ablage eingerichtet."""


class AkteGesperrtError(Exception):
    """Die Akte ist als irrtümlich angelegt geschlossen und nimmt nichts mehr an (E-46)."""


class IrrtuemlichNichtMoeglichError(Exception):
    """Die Akte lässt sich nicht als irrtümlich angelegt schließen (E-46); die Meldung nennt den
    Grund."""
