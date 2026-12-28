# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was alle Routen des Moduls Depot gemeinsam haben: Fehler und Zwischenspeicher."""

from collections.abc import Generator
from contextlib import contextmanager

from fastapi import HTTPException, Response, status

from app.kern.import_ import ImportUngueltigError
from app.kern.ledger import LedgerError
from app.kern.texte import TextNichtLesbarError
from app.module.depot.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError


def ohne_zwischenspeicher(antwort: Response) -> None:
    antwort.headers["Cache-Control"] = "no-store"


@contextmanager
def fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; Beträge nennt keine Meldung,
    einen Namen nur die zu einer schon vergebenen ISIN (E-81)."""
    try:
        yield
    except UnbekanntError as fehler:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Nicht gefunden. Lade die Seite neu.",
        ) from fehler
    except (NichtMoeglichError, TextNichtLesbarError, LedgerError) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except (EingabeUngueltigError, ImportUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
