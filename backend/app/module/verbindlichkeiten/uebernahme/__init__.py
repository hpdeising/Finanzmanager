# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abschnitte des Moduls im Übernahmepaket (Fachkonzept Kap. 8, E-63).

Der Import meldet die Abschnitte beim Kern an: ``glaeubiger``, ``vertreter``, ``akten`` und
``eintraege_am_glaeubiger``. Akten laufen nach Gläubigern und Vertretern, Einträge am Gläubiger
nach den Gläubigern. Die Einheit ist der einzelne Gläubiger, Vertreter, Eintrag und die Akte.
"""

from collections.abc import Iterator

from app.kern.uebernahme import REGISTER, Abschnitt, Einheit, zeiger
from app.module.verbindlichkeiten.uebernahme.einheiten import (
    akte_einheit,
    eintrag_einheit,
    glaeubiger_einheit,
    vertreter_einheit,
)
from app.module.verbindlichkeiten.uebernahme.modelle import (
    AktenListe,
    EintraegeAmGlaeubiger,
    GlaeubigerListe,
    VertreterListe,
)


def _glaeubiger(liste: GlaeubigerListe) -> Iterator[Einheit]:
    for nummer, eingabe in enumerate(liste.root):
        stelle = zeiger("glaeubiger", nummer)
        yield Einheit(stelle, glaeubiger_einheit(eingabe, stelle), eingabe.herkunft)


def _vertreter(liste: VertreterListe) -> Iterator[Einheit]:
    for nummer, eingabe in enumerate(liste.root):
        stelle = zeiger("vertreter", nummer)
        yield Einheit(stelle, vertreter_einheit(eingabe, stelle), eingabe.herkunft)


def _akten(liste: AktenListe) -> Iterator[Einheit]:
    for nummer, eingabe in enumerate(liste.root):
        stelle = zeiger("akten", nummer)
        yield Einheit(stelle, akte_einheit(eingabe, stelle), eingabe.herkunft)


def _eintraege(liste: EintraegeAmGlaeubiger) -> Iterator[Einheit]:
    for nummer, eingabe in enumerate(liste.root):
        stelle = zeiger("eintraege_am_glaeubiger", nummer)
        yield Einheit(stelle, eintrag_einheit(eingabe, stelle), eingabe.glaeubiger)


GLAEUBIGER = Abschnitt("glaeubiger", GlaeubigerListe, _glaeubiger, pflicht=True)
VERTRETER = Abschnitt("vertreter", VertreterListe, _vertreter)
AKTEN = Abschnitt("akten", AktenListe, _akten, nach=("glaeubiger", "vertreter"), pflicht=True)
EINTRAEGE = Abschnitt(
    "eintraege_am_glaeubiger", EintraegeAmGlaeubiger, _eintraege, nach=("glaeubiger",)
)

for _abschnitt in (GLAEUBIGER, VERTRETER, AKTEN, EINTRAEGE):
    REGISTER.melde_an(_abschnitt)
