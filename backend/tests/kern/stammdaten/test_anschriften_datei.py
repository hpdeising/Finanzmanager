# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung der Dateien ``vollstreckungsgerichte.yaml`` und ``auskunfteien.yaml`` (Kap. 7, 9).

Geprüft wird, dass die Dateien vollständig und stimmig sind, nicht die Anschriften selbst; die
prüft der Maintainer (``geprueft_von``).
"""

from app.kern.stammdaten import LAENDER, lade_auskunfteien, lade_vollstreckungsgerichte


def test_jedes_land_hat_ein_zentrales_vollstreckungsgericht() -> None:
    gerichte = lade_vollstreckungsgerichte()
    assert {g.land for g in gerichte.alle()} == LAENDER
    assert all(g.quelle.startswith("https://") for g in gerichte.alle())
    assert gerichte.geprueft_von


def test_schleswig_holstein_wie_im_fachkonzept() -> None:
    """Kap. 7: Zentrales Vollstreckungsgericht beim Amtsgericht Schleswig."""
    gericht = lade_vollstreckungsgerichte().fuer_land("SH")
    assert gericht.anschrift.name.startswith("Amtsgericht Schleswig")
    assert gericht.anschrift.ort == "Schleswig"


def test_auskunfteien_fuer_die_datenkopie() -> None:
    auskunfteien = lade_auskunfteien()
    assert [a.kennung for a in auskunfteien.alle()] == ["schufa", "infoscore", "crif"]
    assert all(a.quelle.startswith("https://") for a in auskunfteien.alle())
    assert auskunfteien.geprueft_von
