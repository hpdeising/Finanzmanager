# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Konten unter ``/api/konten`` (Fachkonzept Kap. 4.5, 8, 11.1; E-68).

Ein Konto, das die Person nicht sieht, ergibt 404; eines, das sie nur mitliest, beim Ändern 403.
Antworten mit Daten landen in keinem Zwischenspeicher.
"""

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from typing import Annotated, Final

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status

from app.kern.import_ import (
    Format,
    ImportUngueltigError,
    ProfilUnbekanntError,
    lies_datei,
    lies_schlusssaldo,
    profil,
)
from app.kern.ledger import LedgerError
from app.kern.texte import TextNichtLesbarError
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.konten.api.schemas import (
    BankkontoAusgabe,
    BankkontoEingabe,
    Dublettenentscheidung,
    KontoAngelegt,
    KontoimportAusgabe,
    UmsatzAusgabe,
    UmsatzEingabe,
    UmsatzlisteAusgabe,
    UmsatzNotiz,
)
from app.module.konten.db import Umsatzstand
from app.module.konten.einlesen import importe, lies_ein, nimm_zurueck
from app.module.konten.fehler import (
    EingabeUngueltigError,
    KeinRechtError,
    NichtMoeglichError,
    UnbekanntError,
)
from app.module.konten.konten import (
    Kontoangaben,
    aendere_bankkonto,
    kontenliste,
    lege_bankkonto_an,
)
from app.module.konten.umsaetze import (
    SEITE,
    ZAEHLT,
    Umsatzangaben,
    Umsatzfilter,
    aendere_notiz,
    entscheide_dublette,
    erfasse_umsatz,
    korrigiere_umsatz,
    storniere_umsatz,
    umsatzliste,
)

PFAD: Final = "/api/konten"
HOECHSTGROESSE: Final = 10 * 1024 * 1024


def _ohne_zwischenspeicher(antwort: Response) -> None:
    antwort.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix=PFAD, tags=["konten"], dependencies=[Depends(_ohne_zwischenspeicher)])


@contextmanager
def _fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; keine Meldung nennt Namen oder IBANs."""
    try:
        yield
    except UnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except (NichtMoeglichError, TextNichtLesbarError) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except (EingabeUngueltigError, ImportUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except LedgerError as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler


# --- Konten -----------------------------------------------------------------------------------


@router.get("/bankkonten")
def liste_konten(blick: BlickAbh) -> list[BankkontoAusgabe]:
    """Eigene Konten und die anderer, die für alle sichtbar sind, mit ihrem Stand heute."""
    return [
        BankkontoAusgabe.model_validate(asdict(k))
        for k in kontenliste(blick.session, person=blick.person, bund=blick.bund, stichtag=heute())
    ]


@router.post("/bankkonten", status_code=status.HTTP_201_CREATED)
def neues_konto(eingabe: BankkontoEingabe, blick: BlickAbh) -> KontoAngelegt:
    """Konto anlegen; es gehört dem, der es anlegt."""
    with _fachfehler():
        return KontoAngelegt(
            id=lege_bankkonto_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Kontoangaben(**dict(eingabe)),
            )
        )


@router.put("/bankkonten/{konto_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_ein_konto(konto_id: uuid.UUID, eingabe: BankkontoEingabe, blick: BlickAbh) -> None:
    """Alle Angaben ersetzen. Mit ``geschlossen_am`` schließt das Konto, ohne öffnet es wieder."""
    with _fachfehler():
        aendere_bankkonto(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            konto_id=konto_id,
            angaben=Kontoangaben(**dict(eingabe)),
        )


# --- Umsätze ----------------------------------------------------------------------------------


@router.get("/umsaetze")
def liste_umsaetze(
    blick: BlickAbh,
    konto_id: Annotated[uuid.UUID | None, Query()] = None,
    import_id: Annotated[uuid.UUID | None, Query()] = None,
    von: Annotated[date | None, Query()] = None,
    bis: Annotated[date | None, Query()] = None,
    suche: Annotated[str | None, Query(max_length=200)] = None,
    stand: Annotated[list[Umsatzstand] | None, Query(description="Vorgabe: was zählt")] = None,
    seite: Annotated[int, Query(ge=1)] = 1,
) -> UmsatzlisteAusgabe:
    """Umsätze aller sichtbaren Konten, der jüngste zuerst, ohne stornierte und Dubletten."""
    liste = umsatzliste(
        blick.session,
        person=blick.person,
        bund=blick.bund,
        filter_=Umsatzfilter(
            konto_id=konto_id,
            import_id=import_id,
            von=von,
            bis=bis,
            suche=suche,
            staende=stand or ZAEHLT,
        ),
        seite=seite,
    )
    return UmsatzlisteAusgabe(
        umsaetze=[UmsatzAusgabe.model_validate(asdict(u)) for u in liste.umsaetze],
        anzahl=liste.anzahl,
        je_seite=SEITE,
        eingaenge=liste.eingaenge,
        ausgaenge=liste.ausgaenge,
    )


@router.post("/bankkonten/{konto_id}/umsaetze", status_code=status.HTTP_201_CREATED)
def neuer_umsatz_von_hand(
    konto_id: uuid.UUID, eingabe: UmsatzEingabe, blick: BlickAbh
) -> KontoAngelegt:
    """Umsatz erfassen und als Einnahme oder Ausgabe buchen."""
    with _fachfehler():
        return KontoAngelegt(
            id=erfasse_umsatz(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                konto_id=konto_id,
                angaben=Umsatzangaben(**dict(eingabe)),
            )
        )


@router.post("/umsaetze/{umsatz_id}/korrektur", status_code=status.HTTP_201_CREATED)
def korrigiere_einen_umsatz(
    umsatz_id: uuid.UUID, eingabe: UmsatzEingabe, blick: BlickAbh
) -> KontoAngelegt:
    """Umsatz stornieren und mit den neuen Angaben erfassen; liefert die neue ID."""
    with _fachfehler():
        return KontoAngelegt(
            id=korrigiere_umsatz(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                umsatz_id=umsatz_id,
                angaben=Umsatzangaben(**dict(eingabe)),
            )
        )


@router.post("/umsaetze/{umsatz_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def storniere_einen_umsatz(umsatz_id: uuid.UUID, blick: BlickAbh) -> None:
    with _fachfehler():
        storniere_umsatz(blick.session, person=blick.person, umsatz_id=umsatz_id)


@router.post("/umsaetze/{umsatz_id}/dublette", status_code=status.HTTP_204_NO_CONTENT)
def entscheide_eine_dublette(
    umsatz_id: uuid.UUID, eingabe: Dublettenentscheidung, blick: BlickAbh
) -> None:
    """Mögliche Dublette bestätigen oder als eigenen Umsatz buchen (Kap. 8)."""
    with _fachfehler():
        entscheide_dublette(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            ist_dublette=eingabe.ist_dublette,
        )


@router.put("/umsaetze/{umsatz_id}/notiz", status_code=status.HTTP_204_NO_CONTENT)
def setze_notiz(umsatz_id: uuid.UUID, eingabe: UmsatzNotiz, blick: BlickAbh) -> None:
    with _fachfehler():
        aendere_notiz(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            umsatz_id=umsatz_id,
            notiz=eingabe.notiz,
        )


# --- Importe ----------------------------------------------------------------------------------


@router.post("/bankkonten/{konto_id}/importe", status_code=status.HTTP_201_CREATED)
def importiere_auszug(
    konto_id: uuid.UUID,
    daten: Annotated[bytes, Body(media_type="application/octet-stream")],
    blick: BlickAbh,
    dateiformat: Annotated[Format, Query()],
    profil_id: Annotated[uuid.UUID | None, Query(description="Nur bei CSV")] = None,
) -> KontoAngelegt:
    """Kontoauszug einlesen: Alle Zeilen werden Umsätze, die Datei wird nicht aufbewahrt."""
    if len(daten) > HOECHSTGROESSE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Die Datei ist größer als 10 MiB.")
    if (dateiformat is Format.CSV) != (profil_id is not None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Ein CSV-Profil gehört genau zu CSV."
        )
    gewaehlt = None
    if profil_id is not None:
        try:
            gewaehlt = profil(blick.session, blick.person.haushalt_id, profil_id)
        except ProfilUnbekanntError as fehler:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "CSV-Profil unbekannt.") from fehler
    with _fachfehler():
        return KontoAngelegt(
            id=lies_ein(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                konto_id=konto_id,
                umsaetze=lies_datei(daten, dateiformat, gewaehlt),
                dateiformat=dateiformat,
                schlusssaldo=lies_schlusssaldo(daten) if dateiformat is Format.CAMT053 else None,
            )
        )


@router.get("/bankkonten/{konto_id}/importe")
def liste_importe(konto_id: uuid.UUID, blick: BlickAbh) -> list[KontoimportAusgabe]:
    """Importe des Kontos mit dem Vergleich von Schlusssaldo und berechnetem Stand."""
    with _fachfehler():
        return [
            KontoimportAusgabe.model_validate(asdict(i))
            for i in importe(blick.session, person=blick.person, konto_id=konto_id)
        ]


@router.post("/importe/{import_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def nimm_einen_import_zurueck(import_id: uuid.UUID, blick: BlickAbh) -> None:
    """Alle Umsätze eines Imports stornieren."""
    with _fachfehler():
        nimm_zurueck(blick.session, person=blick.person, import_id=import_id)
