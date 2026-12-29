# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wertverlauf aller eigenen Depots für die Seite „Depot“ (Fachkonzept Kap. 5.7, 11.1; E-83).

Ob es etwas zu zeichnen gibt, sagt schon die Liste der Depots (``hat_vorgang``); sie wartet nicht
auf diese Rechnung.
"""

from fastapi import APIRouter, Depends

from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.depot.api.fehler import ohne_zwischenspeicher
from app.module.depot.api.schemas import DepotverlaufAusgabe
from app.module.depot.verlauf import lade_verlauf

router = APIRouter(
    prefix="/api/depot/verlauf", tags=["depot"], dependencies=[Depends(ohne_zwischenspeicher)]
)


@router.get("")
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
