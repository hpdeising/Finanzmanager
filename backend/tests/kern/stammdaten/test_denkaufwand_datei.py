# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung der Datei ``denkaufwand.yaml`` (Fachkonzept Kap. 7, E-66).

Geprüft wird, dass die Datei stimmig ist, nicht die Stufen selbst; die belegt die Quelle.
"""

from app.kern.sprachmodell import ANBIETER
from app.kern.stammdaten import lade_denkaufwand


def test_nur_anbieter_die_ihre_stufen_nicht_selbst_melden() -> None:
    anbieter = {a for a, _ in lade_denkaufwand().eintraege}
    assert anbieter == {"google", "mistral", "openai"}
    assert anbieter < set(ANBIETER)


def test_jeder_eintrag_nennt_quelle_und_pruefdatum() -> None:
    bekannt = lade_denkaufwand()
    seiten = {
        "google": "https://aistudio.google.com/",
        "mistral": "https://docs.mistral.ai/",
        "openai": "https://developers.openai.com/",
    }
    for (anbieter, modell), stufen in bekannt.eintraege.items():
        assert stufen.quelle.startswith(seiten[anbieter]), modell
        assert stufen.geprueft_am <= bekannt.stand, modell
        assert not modell.startswith("models/")
