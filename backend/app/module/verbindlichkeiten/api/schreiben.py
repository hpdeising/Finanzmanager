# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schreiben V-01 bis V-06 erzeugen und herunterladen (Fachkonzept Kap. 9).

Das Dokument entsteht bei jeder Anfrage neu und wird nicht gespeichert; es erzeugt kein
Ereignis (Entscheidung vom 06.12.2026). Der Absender kommt mit jeder Anfrage und wird nicht
gespeichert. Protokolliert wird nichts vom Inhalt (CLAUDE.md, Sicherheit).
"""

import uuid
from typing import Annotated, Final, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.kern.dokumente import PdfError, fuelle_vorlage
from app.kern.stammdaten import StammdatenError
from app.kern.web import HaushaltId, PdfDienst, Sitzung, StammdatenAbh
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import AkteUnbekanntError, lade_akte
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Glaeubiger
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Ereignistyp
from app.module.verbindlichkeiten.schreiben import (
    SCHREIBEN,
    Aktenangaben,
    Empfaengerart,
    Feldtyp,
    Postanschrift,
    Schreibenart,
    aus_freitext,
    kontext,
    schreibenart,
    vorbelegung,
)
from app.module.verbindlichkeiten.status import status_berechnen
from app.module.verbindlichkeiten.zuordnung import laufende_rate

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten", "schreiben"])

DOCX_TYP: Final = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_ZEILE = Annotated[str, Field(max_length=300)]

Nummer = Annotated[str, Path(pattern=r"^V-0[1-6]$", examples=["V-01"])]


class FeldAusgabe(BaseModel):
    name: str
    beschriftung: str
    typ: Feldtyp
    pflicht: bool


class SchreibenAusgabe(BaseModel):
    nummer: str
    titel: str
    empfaenger: Empfaengerart
    grundlage: str | None
    felder: list[FeldAusgabe]
    mindestens_eins: list[str]
    bestaetigung: str | None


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


class EmpfaengervorschlagAusgabe(BaseModel):
    kennung: str
    anschrift: PostanschriftDaten
    vorausgewaehlt: bool


class VorbelegungAusgabe(BaseModel):
    empfaenger: list[EmpfaengervorschlagAusgabe]
    felder: dict[str, str | bool]


class SchreibenEingabe(BaseModel):
    """Angaben zu einem Schreiben; ``felder`` nach der Liste des Schreibens."""

    absender: PostanschriftDaten
    empfaenger: PostanschriftDaten
    felder: dict[str, str | bool] = Field(default_factory=dict[str, str | bool], max_length=20)
    bestaetigt: bool = False


def _art(nummer: str) -> Schreibenart:
    try:
        return schreibenart(nummer)
    except LookupError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler


def _ausgabe(art: Schreibenart) -> SchreibenAusgabe:
    return SchreibenAusgabe(
        nummer=art.nummer,
        titel=art.titel,
        empfaenger=art.empfaenger,
        grundlage=art.grundlage,
        felder=[
            FeldAusgabe(name=f.name, beschriftung=f.beschriftung, typ=f.typ, pflicht=f.pflicht)
            for f in art.felder
        ],
        mindestens_eins=list(art.mindestens_eins),
        bestaetigung=art.bestaetigung,
    )


@router.get("/schreiben")
def liste_schreiben() -> list[SchreibenAusgabe]:
    """Die Schreiben aus Kap. 9 mit ihren Feldern."""
    return [_ausgabe(art) for art in SCHREIBEN]


@router.get("/akten/{akte_id}/schreiben/{nummer}")
def lies_vorbelegung(
    akte_id: uuid.UUID,
    nummer: Nummer,
    session: Sitzung,
    haushalt_id: HaushaltId,
    stammdaten: StammdatenAbh,
) -> VorbelegungAusgabe:
    """Empfänger zur Auswahl und vorbelegte Felder; alles änderbar."""
    art = _art(nummer)
    try:
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    except AkteUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    anschrift = session.scalars(
        select(Glaeubiger.anschrift).where(Glaeubiger.id == inhalt.kopf.glaeubiger_id)
    ).one()
    tag = heute()
    try:
        ergebnis = berechne(
            inhalt.parameter,
            inhalt.bestandteile,
            inhalt.zahlungen,
            tag,
            stammdaten.basiszinsreihe,
        )
        ausgeglichen_am = status_berechnen(inhalt.ereignisse, tag, ergebnis).ausgeglichen_am
    except (StammdatenError, EingabeUngueltigError):
        ausgeglichen_am = None
    ratenplan = [
        e
        for e in inhalt.ereignisse
        if e.typ in {Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.RATENPLAN_BEENDET}
    ]
    belegung = vorbelegung(
        art,
        glaeubiger=aus_freitext(inhalt.kopf.glaeubiger_name, anschrift),
        ereignisse=inhalt.ereignisse,
        ausgeglichen_am=ausgeglichen_am,
        laufende_rate=laufende_rate(ratenplan, tag),
        haushalt_land=inhalt.haushalt_land,
        gerichte=stammdaten.vollstreckungsgerichte,
        auskunfteien=stammdaten.auskunfteien,
    )
    return VorbelegungAusgabe(
        empfaenger=[
            EmpfaengervorschlagAusgabe(
                kennung=v.kennung,
                anschrift=PostanschriftDaten.von(v.anschrift),
                vorausgewaehlt=v.vorausgewaehlt,
            )
            for v in belegung.empfaenger
        ],
        felder=belegung.felder,
    )


@router.post(
    "/akten/{akte_id}/schreiben/{nummer}",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}, DOCX_TYP: {}},
            "description": "Das Schreiben als PDF oder Word-Dokument zum Herunterladen.",
        }
    },
)
def erzeuge_schreiben(
    akte_id: uuid.UUID,
    nummer: Nummer,
    eingabe: SchreibenEingabe,
    session: Sitzung,
    haushalt_id: HaushaltId,
    pdf: PdfDienst,
    format: Annotated[Literal["pdf", "docx"], Query()] = "pdf",  # noqa: A002
) -> Response:
    """Schreiben als PDF (Voreinstellung) oder Word-Dokument; wird nicht gespeichert."""
    art = _art(nummer)
    try:
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    except AkteUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    try:
        werte = kontext(
            art,
            akte=Aktenangaben(inhalt.kopf.glaeubiger_name, inhalt.kopf.aktenzeichen_glaeubiger),
            absender=eingabe.absender.als_anschrift(),
            empfaenger=eingabe.empfaenger.als_anschrift(),
            felder=eingabe.felder,
            heute=heute(),
            bestaetigt=eingabe.bestaetigt,
        )
    except EingabeUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    if format == "pdf" and pdf is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "PDF ist nicht eingerichtet; das Schreiben gibt es als Word-Dokument.",
        )
    dokument = fuelle_vorlage(art.vorlage.pfad(), werte)
    if format == "pdf" and pdf is not None:
        try:
            dokument = pdf.docx_zu_pdf(dokument)
        except PdfError as fehler:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(fehler)) from fehler
        typ = "application/pdf"
    else:
        typ = DOCX_TYP
    return Response(
        content=dokument,
        media_type=typ,
        headers={
            "Content-Disposition": f'attachment; filename="{art.nummer}.{format}"',
            "Cache-Control": "no-store",
        },
    )
