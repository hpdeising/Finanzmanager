# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schreiben V-01 bis V-06 erzeugen und herunterladen (Fachkonzept Kap. 9).

Das Dokument entsteht bei jeder Anfrage neu. Gespeichert wird es nur auf Wunsch
(``ablegen``): als PDF bei den Dokumenten der Akte, gekennzeichnet als Entwurf, verschlüsselt
wie jedes Dokument (Entscheidung vom 08.12.2026). Es erzeugt nie ein Ereignis (Entscheidung
vom 06.12.2026). Der Absender kommt mit jeder Anfrage; auf Wunsch merkt ihn sich das Programm
am Benutzer, verschlüsselt mit dessen DEK (E-47). Protokolliert wird nichts vom Inhalt
(CLAUDE.md, Sicherheit).
"""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Final, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import DokumentUngueltigError, PdfError, fuelle_vorlage
from app.kern.sicherheit import Person
from app.kern.stammdaten import StammdatenError
from app.kern.web import (
    AngemeldetAbh,
    OptionaleAblage,
    PdfDienst,
    PersonAbh,
    Sitzung,
    Stammdaten,
    StammdatenAbh,
)
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    Akteninhalt,
    AkteUnbekanntError,
    KeinRechtError,
    Stufe,
    erstes_zeichen,
    lade_akte,
    lege_aktendokument_an,
    pruefe_recht,
)
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Glaeubiger, Vertreter
from app.module.verbindlichkeiten.domain import (
    EingabeUngueltigError,
    Ereignistyp,
    Nachweis,
    Stelle,
    vertreter_am,
)
from app.module.verbindlichkeiten.schreiben import (
    SCHREIBEN,
    Aktenangaben,
    Empfaengerart,
    Feldtyp,
    Postanschrift,
    Schreibenart,
    aus_freitext,
    kontext,
    lies_absender,
    merke_absender,
    schreibenart,
    vergiss_absender,
    vorbelegung,
)
from app.module.verbindlichkeiten.status import status_berechnen
from app.module.verbindlichkeiten.zuordnung import laufende_rate

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten", "schreiben"])

DOCX_TYP: Final = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOKUMENT_HEADER: Final = "X-Dokument-Id"
"""Antwort-Header mit der ID des abgelegten Entwurfs."""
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


class AbsenderAusgabe(BaseModel):
    absender: PostanschriftDaten | None


class EmpfaengervorschlagAusgabe(BaseModel):
    kennung: str
    anschrift: PostanschriftDaten
    vorausgewaehlt: bool
    zeichen: str | None = Field(
        description="Aktenzeichen dieses Empfängers für „Ihr Zeichen“ (E-59); änderbar."
    )


class VorbelegungAusgabe(BaseModel):
    empfaenger: list[EmpfaengervorschlagAusgabe]
    felder: dict[str, str | bool]


class SchreibenEingabe(BaseModel):
    """Angaben zu einem Schreiben; ``felder`` nach der Liste des Schreibens."""

    absender: PostanschriftDaten
    empfaenger: PostanschriftDaten
    felder: dict[str, str | bool] = Field(default_factory=dict[str, str | bool], max_length=20)
    bestaetigt: bool = False
    zeichen: _ZEILE | None = Field(
        default=None,
        description=(
            "„Ihr Zeichen“ im Schreiben; leer heißt keines. Ohne Angabe das Aktenzeichen des "
            "vorausgewählten Empfängers (E-59)."
        ),
    )


@dataclass(frozen=True, slots=True)
class _Partei:
    anschrift: Postanschrift
    zeichen: str | None


def _parteien(session: Sitzung, inhalt: Akteninhalt, tag: date) -> tuple[_Partei, _Partei | None]:
    """Gläubiger und Vertreter der Akte am ``tag``, je mit seinem Aktenzeichen (Kap. 9, E-59).

    Den Vertreter sieht, wer die Akte sieht; ``None`` heißt, der Gläubiger schreibt selbst.
    """
    kopf = inhalt.kopf
    anschrift = session.scalars(
        select(Glaeubiger.anschrift).where(Glaeubiger.id == kopf.glaeubiger_id)
    ).one()
    glaeubiger = _Partei(
        aus_freitext(kopf.glaeubiger_name, anschrift),
        erstes_zeichen(kopf.aktenzeichen, Stelle.GLAEUBIGER),
    )
    vertreter_id = vertreter_am(inhalt.ereignisse, tag)
    if vertreter_id is None:
        return glaeubiger, None
    vertreter = session.get_one(Vertreter, vertreter_id)
    return glaeubiger, _Partei(
        aus_freitext(vertreter.name, vertreter.anschrift),
        erstes_zeichen(kopf.aktenzeichen, Stelle.VERTRETER, vertreter_id),
    )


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


def vorbelegung_der_akte(
    session: Session, person: Person, stammdaten: Stammdaten, akte_id: uuid.UUID, art: Schreibenart
) -> VorbelegungAusgabe:
    """Empfänger zur Auswahl und vorbelegte Felder des Schreibens ``art``; ab Stufe ``lesen``.

    Raises:
        AkteUnbekanntError: wenn es die Akte nicht gibt oder die Person sie nicht sieht.
    """
    pruefe_recht(session, person, akte_id, "lesen")
    inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    tag = heute()
    glaeubiger, vertreter = _parteien(session, inhalt, tag)
    try:
        ergebnis = berechne(
            inhalt.parameter,
            inhalt.bestandteile,
            inhalt.zahlungen,
            tag,
            stammdaten.basiszinsreihe,
            inhalt.erlasse,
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
        glaeubiger=glaeubiger.anschrift,
        glaeubiger_zeichen=glaeubiger.zeichen,
        vertreter=None if vertreter is None else vertreter.anschrift,
        vertreter_zeichen=None if vertreter is None else vertreter.zeichen,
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
                zeichen=v.zeichen,
            )
            for v in belegung.empfaenger
        ],
        felder=belegung.felder,
    )


def schreiben_als_word(
    session: Session,
    person: Person,
    akte_id: uuid.UUID,
    art: Schreibenart,
    eingabe: SchreibenEingabe,
    *,
    stufe: Stufe = "lesen",
) -> bytes:
    """Das Schreiben ``art`` als Word-Dokument, gefüllt mit den Angaben aus ``eingabe``.

    Es entsteht nur im Speicher: ohne Ablage und ohne Ereignis (Kap. 9). ``stufe`` ist die
    Stufe, die die Person an der Akte mindestens braucht.

    Raises:
        AkteUnbekanntError: wenn es die Akte nicht gibt oder die Person sie nicht sieht.
        KeinRechtError: wenn ihre Stufe nicht reicht.
        EingabeUngueltigError: bei fehlender Bestätigung und unbekannten, fehlenden oder
            ungültigen Angaben.
    """
    pruefe_recht(session, person, akte_id, stufe)
    inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    zeichen = eingabe.zeichen
    if zeichen is None:
        glaeubiger, vertreter = _parteien(session, inhalt, heute())
        zeichen = (vertreter or glaeubiger).zeichen
    werte = kontext(
        art,
        akte=Aktenangaben(
            inhalt.kopf.glaeubiger_name,
            zeichen,
            behaupteter_titel=any(t.nachweis is Nachweis.BEHAUPTET for t in inhalt.titel),
        ),
        absender=eingabe.absender.als_anschrift(),
        empfaenger=eingabe.empfaenger.als_anschrift(),
        felder=eingabe.felder,
        heute=heute(),
        bestaetigt=eingabe.bestaetigt,
    )
    return fuelle_vorlage(art.vorlage.pfad(), werte)


@router.get("/akten/{akte_id}/schreiben/{nummer}")
def lies_vorbelegung(
    akte_id: uuid.UUID,
    nummer: Nummer,
    session: Sitzung,
    person: PersonAbh,
    stammdaten: StammdatenAbh,
) -> VorbelegungAusgabe:
    """Empfänger zur Auswahl und vorbelegte Felder; alles änderbar. Ab Stufe ``lesen``."""
    art = _art(nummer)
    try:
        return vorbelegung_der_akte(session, person, stammdaten, akte_id, art)
    except AkteUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler


@router.post(
    "/akten/{akte_id}/schreiben/{nummer}",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}, DOCX_TYP: {}},
            "description": "Das Schreiben als PDF oder Word-Dokument zum Herunterladen.",
            "headers": {
                DOKUMENT_HEADER: {
                    "description": "Nur mit ``ablegen``: ID des abgelegten Entwurfs.",
                    "schema": {"type": "string", "format": "uuid"},
                }
            },
        }
    },
)
def erzeuge_schreiben(
    akte_id: uuid.UUID,
    nummer: Nummer,
    eingabe: SchreibenEingabe,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    pdf: PdfDienst,
    ablage: OptionaleAblage,
    format: Annotated[Literal["pdf", "docx"], Query()] = "pdf",  # noqa: A002
    ablegen: Annotated[
        bool, Query(description="Das PDF als Entwurf bei den Dokumenten der Akte ablegen.")
    ] = False,
) -> Response:
    """Schreiben als PDF (Voreinstellung) oder Word-Dokument; auf Wunsch als Entwurf abgelegt.

    Abgelegt wird nur das PDF, weil Dokumente PDF, JPEG oder PNG sind (E-43). Erzeugen
    erlaubt schon ``lesen``, ablegen erst ``bearbeiten`` (Kap. 11.1, Rechte).
    """
    art = _art(nummer)
    haushalt_id = anmeldung.haushalt_id
    if ablegen and format != "pdf":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Abgelegt wird nur das PDF; das Word-Dokument gibt es nur zum Herunterladen.",
        )
    try:
        dokument = schreiben_als_word(
            session, person, akte_id, art, eingabe, stufe="bearbeiten" if ablegen else "lesen"
        )
    except AkteUnbekanntError as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except EingabeUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    if format == "pdf" and pdf is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "PDF ist nicht eingerichtet; das Schreiben gibt es als Word-Dokument.",
        )
    if ablegen and ablage is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Für Dokumente ist kein Speicherort eingerichtet."
        )
    if format == "pdf" and pdf is not None:
        try:
            dokument = pdf.docx_zu_pdf(dokument)
        except PdfError as fehler:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(fehler)) from fehler
        typ = "application/pdf"
    else:
        typ = DOCX_TYP
    kopf = {
        "Content-Disposition": f'attachment; filename="{art.nummer}.{format}"',
        "Cache-Control": "no-store",
    }
    if ablegen and ablage is not None:
        try:
            abgelegt = lege_aktendokument_an(
                session,
                ablage,
                haushalt_id=haushalt_id,
                akte_id=akte_id,
                dek=anmeldung.dek,
                dateiname=f"{art.nummer} Entwurf {heute().isoformat()}.pdf",
                daten=dokument,
                entwurf=True,
            )
        except DokumentUngueltigError as fehler:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(fehler)) from fehler
        kopf[DOKUMENT_HEADER] = str(abgelegt.dokument.id)
    return Response(content=dokument, media_type=typ, headers=kopf)
