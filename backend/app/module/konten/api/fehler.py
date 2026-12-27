# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fachliche Fehler des Moduls Konten als HTTP-Antworten (Fachkonzept Kap. 11.1)."""

from collections.abc import Generator
from contextlib import contextmanager

from fastapi import HTTPException, Response, status

from app.kern.import_ import ImportUngueltigError
from app.kern.ledger import LedgerError
from app.kern.texte import TextNichtLesbarError
from app.module.konten.fehler import (
    EingabeUngueltigError,
    KeinRechtError,
    NichtMoeglichError,
    UnbekanntError,
)


def ohne_zwischenspeicher(antwort: Response) -> None:
    antwort.headers["Cache-Control"] = "no-store"


@contextmanager
def fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; keine Meldung nennt Namen oder IBANs."""
    try:
        yield
    except UnbekanntError as fehler:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Nicht gefunden. Lade die Seite neu.",
        ) from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except (NichtMoeglichError, TextNichtLesbarError) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except (EingabeUngueltigError, ImportUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except LedgerError as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
