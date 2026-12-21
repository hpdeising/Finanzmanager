# SPDX-License-Identifier: AGPL-3.0-or-later
"""Werkzeug ``liquiditaet`` für den MCP-Server (Fachkonzept 11.1, E-61, E-64; M9c, PR 7).

Die Liquiditätsstände, die die Person sieht, wie ``GET /api/liquiditaet/staende``: Das Werkzeug
ruft dieselbe Funktion wie die Route auf, mit derselben Sichtbarkeit (Kap. 11.1,
Liquiditätsstände). Den eigenen Stand sieht die Person immer, fremde nur außerhalb von
``haushalt_getrennt`` und nur, solange ihr Eigentümer aktiv ist. Eine zweite Logik gibt es nicht.
Gerechnet wird nichts (Kap. 1.2).

Die Notiz eines Stands ist ein Inhalt Dritter. Sie steht nicht in ``daten``, sondern unter der
ID des Stands in ``inhalte_dritter``; der Server kennzeichnet sie als nicht vertrauenswürdige
Daten. Ob sie sich öffnen lässt, steht weiter in ``daten`` (``notiz_nicht_lesbar``).

Gelesene Entitäten für das Audit-Log: jeder gelistete Stand, bei einer leeren Liste der
Haushalt.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Final

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.kern.mcp import REGISTER, Aufruf, Ergebnis, Gelesen, Werkzeug
from app.kern.sicherheit import Person
from app.module.liquiditaet.api.routen import staende_ausgabe

ENTITAET: Final = "liquiditaetsstand"
"""Entität im Audit-Log, wie bei Änderungen über die Schnittstelle (``db.protokoll``)."""


class KeineEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


def lies_staende(session: Session, aufruf: Aufruf, _eingabe: KeineEingabe) -> Ergebnis:
    """Stände wie ``GET /staende``, der jüngste Stichtag zuerst; die Notiz als Inhalt Dritter."""
    staende = staende_ausgabe(session, aufruf.person, aufruf.schluesselbund)
    daten: list[dict[str, Any]] = []
    dritte: dict[str, Any] = {}
    for stand in staende:
        zeile = stand.model_dump(mode="json")
        notiz = zeile.pop("notiz")
        if notiz is not None:
            dritte[str(stand.id)] = {"notiz": notiz}
        daten.append(zeile)
    gelesen = [Gelesen(ENTITAET, stand.id) for stand in staende] or [
        Gelesen("haushalt", aufruf.person.haushalt_id)
    ]
    return Ergebnis(daten={"staende": daten}, gelesen=gelesen, inhalte_dritter=dritte)


def _beispiele(_session: Session, _person: Person) -> Sequence[Mapping[str, Any]]:
    return ({},)


LIQUIDITAET = Werkzeug(
    name="liquiditaet",
    beschreibung=(
        "Liquiditätsstände, die die Person sieht, der jüngste Stichtag zuerst: pfändbares"
        " Einkommen je Monat, verfügbare Einmalsumme und Quote eines Insolvenzplans, wie die"
        " Person sie eingetragen hat; ohne Rechnung und ohne Auswertung. eigen sagt, ob der"
        " Stand der Person gehört. Die Notiz steht als Inhalt Dritter darin."
    ),
    eingabe=KeineEingabe,
    ausfuehren=lies_staende,
    beispiele=_beispiele,
)

REGISTER.melde_an(LIQUIDITAET)
