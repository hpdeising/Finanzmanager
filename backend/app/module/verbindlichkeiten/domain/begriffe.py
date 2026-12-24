# SPDX-License-Identifier: AGPL-3.0-or-later
"""Begriffe des Moduls als Aufzählungen, mit den Werten aus Fachkonzept Kap. 4.5.

Was die Berechnung braucht, steht im Rechenwerk (``app/rechenwerk/begriffe.py``, E-70).
"""

from enum import StrEnum


class Glaeubigerart(StrEnum):
    """Art eines Gläubigers (Kap. 4.5, E-57); eine Angabe des Nutzers, keine Rechengröße."""

    ORIGINAERGLAEUBIGER = "originaerglaeubiger"
    INKASSO = "inkasso"
    ERWERBER = "erwerber"
    RECHTSANWALT = "rechtsanwalt"
    SONSTIGE = "sonstige"


class Vertreterart(StrEnum):
    """Art eines Vertreters (Kap. 4.5, E-59); eine Angabe des Nutzers, keine Rechengröße."""

    INKASSO = "inkasso"
    RECHTSANWALT = "rechtsanwalt"
    SONSTIGE = "sonstige"


class Stelle(StrEnum):
    """Wer ein Aktenzeichen einer Akte vergeben hat (Kap. 4.5, E-59)."""

    GLAEUBIGER = "glaeubiger"
    VERTRETER = "vertreter"
    GERICHT = "gericht"
    GERICHTSVOLLZIEHER = "gerichtsvollzieher"
    BEHOERDE = "behoerde"
    SONSTIGE = "sonstige"


class Titelart(StrEnum):
    """Art eines Titels der Akte (Kap. 4.5, E-59); eine Angabe des Nutzers."""

    VOLLSTRECKUNGSBESCHEID = "vollstreckungsbescheid"
    URTEIL = "urteil"
    VERSAEUMNISURTEIL = "versaeumnisurteil"
    KOSTENFESTSETZUNGSBESCHLUSS = "kostenfestsetzungsbeschluss"
    VERGLEICH_GERICHTLICH = "vergleich_gerichtlich"
    VOLLSTRECKBARE_URKUNDE = "vollstreckbare_urkunde"
    VERWALTUNGSAKT = "verwaltungsakt"
    SONSTIGER = "sonstiger"
    UNBEKANNT = "unbekannt"


class Nachweis(StrEnum):
    """Ob ein Titel vorliegt oder der Gläubiger ihn nur behauptet (Kap. 4.5, E-59, P-28)."""

    LIEGT_VOR = "liegt_vor"
    BEHAUPTET = "behauptet"


class Wiedervorlagekategorie(StrEnum):
    """Kategorie einer Wiedervorlage (Kap. 4.5, E-57). Eine Frist aus einem Verfahren, das der
    Katalog in Kap. 5.4 nicht kennt, trägt der Nutzer als ``rechtsbehelf_ausserhalb_katalog``
    ein."""

    WIEDERVORLAGE = "wiedervorlage"
    FRIST_GEGENSEITE = "frist_gegenseite"
    EIGENE_FRIST = "eigene_frist"
    RECHTSBEHELF_AUSSERHALB_KATALOG = "rechtsbehelf_ausserhalb_katalog"
    KONTROLLE = "kontrolle"
