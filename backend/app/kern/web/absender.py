# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemerkter Absender der Schreiben unter ``/api/absender`` (Fachkonzept Kap. 9, E-47).

Alle Module mit Schreiben nutzen denselben. Protokolliert wird nichts vom Inhalt.
"""

from typing import Annotated

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from app.kern.dokumente import Postanschrift, lies_absender, merke_absender, vergiss_absender
from app.kern.web.abhaengigkeiten import AngemeldetAbh, Sitzung

router = APIRouter(prefix="/api", tags=["schreiben"])

_ZEILE = Annotated[str, Field(max_length=300)]


class PostanschriftDaten(BaseModel):
    name: _ZEILE
    zeilen: list[_ZEILE] = Field(default_factory=list[str], max_length=4)
    plz: Annotated[str, Field(max_length=10)] = ""
    ort: _ZEILE = ""

    def als_anschrift(self) -> Postanschrift:
        return Postanschrift(self.name, tuple(self.zeilen), self.plz, self.ort)

    @classmethod
    def von(cls, anschrift: Postanschrift) -> "PostanschriftDaten":
        return cls(
            name=anschrift.name, zeilen=list(anschrift.zeilen), plz=anschrift.plz, ort=anschrift.ort
        )


class AbsenderAusgabe(BaseModel):
    absender: PostanschriftDaten | None


@router.get("/absender")
def lies_gemerkten_absender(
    session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> AbsenderAusgabe:
    """Der gemerkte Absender des angemeldeten Benutzers, sonst ``null`` (E-47)."""
    antwort.headers["Cache-Control"] = "no-store"
    absender = lies_absender(session, benutzer_id=anmeldung.benutzer_id, dek=anmeldung.dek)
    return AbsenderAusgabe(absender=None if absender is None else PostanschriftDaten.von(absender))


@router.put("/absender", status_code=status.HTTP_204_NO_CONTENT)
def merke_gemerkten_absender(
    eingabe: PostanschriftDaten, session: Sitzung, anmeldung: AngemeldetAbh
) -> None:
    """Absender für die nächsten Schreiben merken, verschlüsselt mit dem DEK (E-47)."""
    merke_absender(
        session,
        benutzer_id=anmeldung.benutzer_id,
        dek=anmeldung.dek,
        absender=eingabe.als_anschrift(),
    )


@router.delete("/absender", status_code=status.HTTP_204_NO_CONTENT)
def vergiss_gemerkten_absender(session: Sitzung, anmeldung: AngemeldetAbh) -> None:
    """Gemerkten Absender löschen; ohne gemerkten Absender ändert sich nichts (E-47)."""
    vergiss_absender(session, benutzer_id=anmeldung.benutzer_id)
