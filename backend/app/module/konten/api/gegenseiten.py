# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen der eigenen Konten, die nur als Gegenseite vorkommen, unter ``/api/konten``
(Fachkonzept Kap. 5.10, 8, 11.1; E-80).

Texte und Namen stehen im Inhalt der Anfrage, nie in ihrer URL, damit sie in keinem Protokoll
landen. Vorschläge, Antworten und Namen sieht nur die Person selbst.
"""

import uuid
from dataclasses import asdict
from typing import Final

from fastapi import APIRouter, Depends, status

from app.kern.web.abhaengigkeiten import BlickAbh
from app.module.konten.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.konten.api.gegenseiten_schemas import (
    EigenerNameAngelegt,
    EigenerNameAusgabe,
    EigenerNameEingabe,
    GegenseiteAusgabe,
    GegenseiteBeantwortet,
    GegenseiteEingabe,
    GegenseitenAusgabe,
    GegenseitenvorschlagAusgabe,
    GegenseiteZurueckgenommen,
)
from app.module.konten.gegenseiten import (
    beantworte,
    lies_namen,
    lies_uebersicht,
    loesche_namen,
    nenne_namen,
    nimm_zurueck,
)

PFAD: Final = "/api/konten/gegenseiten"

router = APIRouter(prefix=PFAD, tags=["konten"], dependencies=[Depends(ohne_zwischenspeicher)])


@router.get("")
def liste_gegenseiten(blick: BlickAbh) -> GegenseitenAusgabe:
    """Vermutete eigene Konten in schon eingelesenen Umsätzen, frühere Antworten und eigene
    Namen."""
    uebersicht = lies_uebersicht(blick.session, person=blick.person, bund=blick.bund)
    return GegenseitenAusgabe(
        namen=[EigenerNameAusgabe(**asdict(n)) for n in uebersicht.namen],
        vorschlaege=[GegenseitenvorschlagAusgabe.aus(v) for v in uebersicht.vorschlaege],
        beantwortet=[GegenseiteAusgabe(**asdict(b)) for b in uebersicht.beantwortet],
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def beantworte_eine_gegenseite(
    eingabe: GegenseiteEingabe, blick: BlickAbh
) -> GegenseiteBeantwortet:
    """Einen Vorschlag beantworten; „Später“ braucht keine Anfrage."""
    with fachfehler():
        ergebnis = beantworte(
            blick.session, person=blick.person, bund=blick.bund, antwort=eingabe.als_wahl()
        )
    return GegenseiteBeantwortet(**asdict(ergebnis))


@router.post("/{gegenseite_id}/rueckgaengig")
def nimm_eine_antwort_zurueck(
    gegenseite_id: uuid.UUID, blick: BlickAbh
) -> GegenseiteZurueckgenommen:
    """Für die Umsätze gilt wieder, was vorher galt, und die Person wird wieder gefragt."""
    with fachfehler():
        ergebnis = nimm_zurueck(blick.session, person=blick.person, gegenseite_id=gegenseite_id)
    return GegenseiteZurueckgenommen(**asdict(ergebnis))


@router.get("/namen")
def liste_eigene_namen(blick: BlickAbh) -> list[EigenerNameAusgabe]:
    """Nur die eigenen Namen, für die Vorschau eines Auszugs."""
    namen = lies_namen(blick.session, blick.person, blick.bund)
    return [EigenerNameAusgabe(**asdict(n)) for n in namen]


@router.post("/namen", status_code=status.HTTP_201_CREATED)
def nenne_einen_eigenen_namen(eingabe: EigenerNameEingabe, blick: BlickAbh) -> EigenerNameAngelegt:
    """„Auf diesen Namen laufen meine Konten“, je Schreibweise einmal."""
    with fachfehler():
        neu = nenne_namen(blick.session, person=blick.person, bund=blick.bund, name=eingabe.name)
    return EigenerNameAngelegt(id=neu)


@router.delete("/namen/{name_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_einen_namen(name_id: uuid.UUID, blick: BlickAbh) -> None:
    """Einen Namen vergessen, auch einen aus einem Auszug."""
    with fachfehler():
        loesche_namen(blick.session, person=blick.person, name_id=name_id)
