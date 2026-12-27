# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehlende Wechselkurse bei der EZB laden (Fachkonzept Kap. 5.7, 5.9, 11.1; E-75, E-77).

Ein Modul ruft das nur auf, wenn die Person zugestimmt hat und etwas in fremder Währung hat.
Während die EZB antwortet, hält der Abruf keine Datenbankverbindung. Das Protokoll nennt nur Dauer
und Ergebnis.
"""

import logging
import time
from collections.abc import Callable, Collection, Iterable
from datetime import date
from typing import Protocol

from sqlalchemy.orm import Session

from app.kern.sprachmodell import Ausgang
from app.kern.wechselkurse import ezb
from app.kern.wechselkurse.fehler import WechselkursError
from app.kern.wechselkurse.referenz import FRIST, Referenzkurse

_logger = logging.getLogger(__name__)


class Ausfuehrer(Protocol):
    """Führt ``arbeit`` in einer eigenen Transaktion aus. Er prüft vorher, was für das Modul noch
    gelten muss, etwa die Sitzung."""

    async def __call__[T](self, arbeit: Callable[[Session], T]) -> T: ...


async def hole(
    tue: Ausfuehrer,
    ausgang: Ausgang,
    *,
    tage: Collection[date],
    waehrungen: Iterable[str],
    heute: date,
    von_selbst: bool,
) -> tuple[Referenzkurse, bool]:
    """Referenzkurse für diese Tage und Währungen, und ob das Laden gescheitert ist.

    Geladen wird nur, wenn die vorhandenen nicht reichen; von selbst höchstens einmal am Tag je
    Installation.
    """
    gefragt = frozenset(waehrungen)

    def lies(session: Session) -> Referenzkurse:
        return ezb.vorhandene(session, tage, gefragt, heute)

    referenz = await tue(lies)
    fehlend = [t for t in tage if not referenz.genuegt(t)]
    if not fehlend:
        return referenz, False
    if von_selbst and not await tue(lambda session: ezb.belege_versuch(session, heute)):
        return referenz, False
    beginn = time.monotonic_ns()
    ergebnis = "abgebrochen"
    try:
        von, geladen = await ezb.lade(ausgang, min(fehlend) - FRIST, heute)
        await tue(lambda session: ezb.speichere(session, von, geladen, heute))
        ergebnis = "ok"
    except WechselkursError as fehler:
        ergebnis = fehler.art
        return referenz, True
    finally:
        _logger.info(
            "Wechselkurse: Dauer %d ms, Ergebnis %s",
            (time.monotonic_ns() - beginn) // 1_000_000,
            ergebnis,
        )
    return await tue(lies), False
