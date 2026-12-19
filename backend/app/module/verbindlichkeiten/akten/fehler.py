# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehler beim Speichern und Laden von Akten."""


class AkteUnbekanntError(LookupError):
    """Die Akte gibt es nicht, oder sie gehört zu einem anderen Haushalt."""


class GlaeubigerUnbekanntError(LookupError):
    """Den Gläubiger gibt es nicht, oder er gehört zu einem anderen Haushalt."""


class VertreterUnbekanntError(LookupError):
    """Der Vertreter gehört nicht zum Haushalt oder ist für die Person nicht sichtbar (404)."""


class AktenzeichenUnbekanntError(LookupError):
    """Das Aktenzeichen gehört nicht zur Akte (404)."""


class TitelUnbekanntError(LookupError):
    """Der Titel gehört nicht zur Akte (404)."""


class TitelVerwendetError(Exception):
    """Auf den Titel verweisen noch Ereignisse; er wird nicht gelöscht (409)."""


class EreignisUnbekanntError(LookupError):
    """Das Ereignis gibt es nicht, oder es gehört zu einer anderen Akte."""


class WiedervorlageUnbekanntError(LookupError):
    """Die Wiedervorlage gehört nicht zur Akte oder zum Gläubiger oder ist für die Person nicht
    sichtbar (404)."""


class AkteHatBuchungenError(Exception):
    """Die Akte hat Buchungen; sie wird nicht gelöscht, nur geschlossen (E-45)."""


class AblageFehltError(RuntimeError):
    """Die Akte hat Dokumente, aber es ist keine Ablage eingerichtet."""


class AkteGesperrtError(Exception):
    """Die Akte ist als irrtümlich angelegt geschlossen und nimmt nichts mehr an (E-46)."""


class FestschreibungNichtMoeglichError(Exception):
    """Die Akte lässt sich noch nicht festschreiben (E-65); die Meldung nennt den Grund."""


class IrrtuemlichNichtMoeglichError(Exception):
    """Die Akte lässt sich nicht als irrtümlich angelegt schließen (E-46); die Meldung nennt den
    Grund."""
