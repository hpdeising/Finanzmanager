# SPDX-License-Identifier: AGPL-3.0-or-later
"""Öffentlich-rechtliche Forderungen (Fachkonzept Kap. 5.4, 5.5; E-59, P-26).

Für eine Akte mit diesem Kennzeichen berechnet das Programm bis zur Klärung von P-26 weder die
Fristen aus Kap. 5.4 noch die Verjährung aus Kap. 5.5, sondern zeigt einen Hinweis. Zinsen,
Anrechnung und Restschuld rechnet es wie bei jeder Akte. Eine Norm setzt das nicht um.
"""

from enum import StrEnum
from typing import Final


class OeffentlichRechtlich(StrEnum):
    """P-26: Was gilt für Verjährung und Rechtsbehelfsfristen öffentlich-rechtlicher Forderungen?

    ``nur_hinweis`` (Voreinstellung bis zur Klärung): keine Fristen, keine Verjährung, nur der
    Hinweis. ``wie_jede_akte`` rechnet beides wie bei jeder anderen Akte.
    """

    NUR_HINWEIS = "nur_hinweis"
    WIE_JEDE_AKTE = "wie_jede_akte"


P26: Final = OeffentlichRechtlich.NUR_HINWEIS

# Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
HINWEIS_OEFFENTLICH_RECHTLICH: Final = (
    "Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch"
    " Rechtsbehelfsfristen. Trag Fristen als Wiedervorlage ein."
)


def fristen_berechnen(*, oeffentlich_rechtlich: bool, p26: OeffentlichRechtlich = P26) -> bool:
    """Ob Fristen (Kap. 5.4) und Verjährung (Kap. 5.5) für die Akte berechnet werden (P-26)."""
    return not oeffentlich_rechtlich or p26 is OeffentlichRechtlich.WIE_JEDE_AKTE
