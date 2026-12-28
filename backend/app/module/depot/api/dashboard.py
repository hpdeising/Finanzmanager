# SPDX-License-Identifier: AGPL-3.0-or-later
"""Widget „Vermögen in deinen Depots“ der Übersicht (Fachkonzept Kap. 5.7, 10; E-83).

Zuerst fragt die Oberfläche die Namen der Depots ab; damit steht fest, wie viel Platz das Widget
braucht, und die Übersicht wartet nicht auf die Rechnung. Keine der Abfragen holt Kurse.
"""

from typing import Final

from fastapi import APIRouter, Depends

from app.kern.austausch import Blick
from app.kern.dashboard import REGISTER, Bereich, Widget
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.depot.api.fehler import ohne_zwischenspeicher
from app.module.depot.api.schemas import DepotnameAusgabe, DepotverlaufAusgabe
from app.module.depot.inhalt import hat_vorgang, offene_depots
from app.module.depot.verlauf import lade_verlauf

PFAD: Final = "/api/depot/dashboard"

router = APIRouter(prefix=PFAD, tags=["depot"], dependencies=[Depends(ohne_zwischenspeicher)])


def _erscheint(blick: Blick) -> bool:
    return hat_vorgang(blick.session, person=blick.person, stichtag=heute())


REGISTER.melde_an(
    Widget(
        "depot.verlauf",
        "Vermögen in deinen Depots",
        f"{PFAD}/verlauf",
        10,
        Bereich.VERLAUF,
        erscheint=_erscheint,
    )
)


@router.get("/depots")
def lies_depotnamen(blick: BlickAbh) -> list[DepotnameAusgabe]:
    """Die offenen eigenen Depots, ohne Beträge."""
    return [
        DepotnameAusgabe.model_validate(d, from_attributes=True)
        for d in offene_depots(blick.session, person=blick.person, bund=blick.bund)
    ]


@router.get("/verlauf")
def lies_verlauf(blick: BlickAbh) -> DepotverlaufAusgabe:
    """Kurswert und Einstand aller eigenen Depots über die Zeit; löst keinen Abruf aus."""
    tag = heute()
    verlauf = lade_verlauf(blick.session, person=blick.person, bund=blick.bund, heute=tag)
    return DepotverlaufAusgabe.model_validate(
        {
            "stichtag": tag,
            "summe": verlauf.heute.summe,
            "je_depot": verlauf.heute.je_depot,
            "ohne_kurs": verlauf.heute.ohne_kurs,
            "alter_kurs": verlauf.heute.alter_kurs,
            "linien": verlauf.linien,
        },
        from_attributes=True,
    )
