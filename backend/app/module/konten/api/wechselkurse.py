# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wechselkurse für Konten in fremder Währung laden (Fachkonzept Kap. 5.9, Nummern 17 und 18;
E-77).

Geladen wird nur mit Zustimmung der Person und nur, wenn sie ein Konto in fremder Währung sieht.
Während die EZB antwortet, hält die Route keine Datenbankverbindung.
"""

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.sicherheit import jetzt, person, pruefe_sitzung
from app.kern.web.abhaengigkeiten import AngemeldetAbh, Sitzung
from app.kern.web.chat import AusgangAbh
from app.kern.wechselkurse import (
    NICHT_ABRUFBAR,
    ZUSTIMMUNG_FEHLT,
    WechselkursStandZeile,
    hat_zugestimmt,
    hole,
)
from app.kern.zeit import heute
from app.module.konten.api.routen import PFAD
from app.module.konten.api.schemas import WechselkursabrufAusgabe, WechselkursabrufEingabe
from app.module.konten.konten import fremde_waehrungen

router = APIRouter(prefix=f"{PFAD}/wechselkurse", tags=["konten"])


@dataclass(frozen=True, slots=True)
class _Ausfuehrer:
    """Eigene Transaktion je Schritt. Vorher prüft er, dass Sitzung und Zustimmung noch gelten."""

    fabrik: sessionmaker[Session]
    benutzer_id: uuid.UUID
    token: str = field(repr=False)

    async def __call__[T](self, arbeit: Callable[[Session], T]) -> T:
        def lauf() -> T:
            with self.fabrik() as session:
                sitzung = pruefe_sitzung(session, token=self.token, zeitpunkt=jetzt())
                if sitzung is None or sitzung.benutzer_id != self.benutzer_id:
                    session.commit()  # eine veraltete Sitzung bleibt gelöscht
                    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bitte neu anmelden.")
                handle_als(session, self.benutzer_id)
                if not hat_zugestimmt(session, self.benutzer_id):
                    raise HTTPException(status.HTTP_409_CONFLICT, ZUSTIMMUNG_FEHLT)
                ergebnis = arbeit(session)
                session.commit()
                return ergebnis

        return await asyncio.to_thread(lauf)


@router.post("/abruf")
async def lade_wechselkurse(
    eingabe: WechselkursabrufEingabe,
    request: Request,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    ausgang: AusgangAbh,
) -> WechselkursabrufAusgabe:
    """Fehlende Kurse vom ältesten Umsatz in fremder Währung bis heute laden."""
    stichtag = heute()
    bedarf = fremde_waehrungen(session, person(session, anmeldung.benutzer_id), stichtag)
    vorher = _geladen(session)
    session.commit()
    if not bedarf:
        return WechselkursabrufAusgabe(neu=False, meldung=None)
    tue = _Ausfuehrer(request.app.state.sitzungen, anmeldung.benutzer_id, anmeldung.token)
    _, gescheitert = await hole(
        tue,
        ausgang,
        tage={min(bedarf.values()), stichtag},
        waehrungen=bedarf,
        heute=stichtag,
        von_selbst=eingabe.von_selbst,
    )
    return WechselkursabrufAusgabe(
        neu=await tue(_geladen) != vorher, meldung=NICHT_ABRUFBAR if gescheitert else None
    )


def _geladen(session: Session) -> tuple[date | None, date | None]:
    """Von wann bis wann Kurse da sind."""
    stand = session.get(WechselkursStandZeile, 1)
    return (None, None) if stand is None else (stand.von, stand.bis)
