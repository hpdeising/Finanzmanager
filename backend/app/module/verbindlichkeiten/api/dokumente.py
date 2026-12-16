# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente einer Akte oder eines Gläubigers und Belege von Ereignissen unter
``/api/verbindlichkeiten``.

Fachkonzept 4.5 und 11.1, Entscheidung vom 08.12.2026: PDF, JPEG und PNG bis 20 MiB, geprüft
am Inhalt; verschlüsselt mit dem DEK der Sitzung; endgültig löschbar. Die Antworten nennen
keine Dateinamen in Fehlermeldungen. Dokumente am Gläubiger belegen Schriftverkehr am Gläubiger
und sind sichtbar wie diese Einträge (E-57).

An jeder Zuordnung steht der Stand des Schriftstücks (E-60): Bezeichnung (mit dem DEK
verschlüsselt, E-62), Datum des Schreibens, versendet am und gegenstandslos. Die Listen der
Dokumente nennen ihn mit entschlüsselter Bezeichnung und landen deshalb in keinem
Zwischenspeicher.
"""

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.kern.dokumente import (
    HOECHSTGROESSE,
    MEDIENTYP,
    Dateiart,
    Dokument,
    DokumentBeschaedigtError,
    DokumentUnbekanntError,
    DokumentUngueltigError,
)
from app.kern.sicherheit import schluesselbund_des_benutzers
from app.kern.web import (
    AngemeldetAbh,
    DateinameAbh,
    DokumentAblage,
    HaushaltId,
    PersonAbh,
    Sitzung,
)
from app.module.verbindlichkeiten.akten import (
    Aktendokument,
    AkteUnbekanntError,
    EreignisUnbekanntError,
    GlaeubigerUnbekanntError,
    KeinRechtError,
    aendere_schriftstueck_am_glaeubiger,
    aendere_schriftstueck_der_akte,
    dokumente_am_glaeubiger,
    dokumente_der_akte,
    entferne_beleg,
    entferne_glaeubigerbeleg,
    fuege_beleg_hinzu,
    fuege_glaeubigerbeleg_hinzu,
    lege_aktendokument_an,
    lege_glaeubigerdokument_an,
    lies_aktendokument,
    lies_glaeubigerdokument,
    loesche_aktendokument,
    loesche_glaeubigerdokument,
    pruefe_recht,
)
from app.module.verbindlichkeiten.domain import (
    BEZEICHNUNG_LAENGE,
    EingabeUngueltigError,
    Schriftstueck,
)

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten", "dokumente"])


class DokumentAusgabe(BaseModel):
    id: uuid.UUID
    art: Dateiart
    dateiname: str
    groesse: int
    angelegt_am: datetime
    belegt: list[uuid.UUID]
    """Ereignisse der Akte oder Einträge am Gläubiger, die dieses Dokument belegt."""
    entwurf: bool
    """Ein abgelegtes Schreiben (Kap. 9), kein hochgeladenes Dokument."""
    bezeichnung: str | None
    """Bezeichnung des Schriftstücks (E-60); ``None`` auch, wenn sie nicht lesbar ist."""
    bezeichnung_nicht_lesbar: bool
    """Die Bezeichnung lässt sich nicht öffnen (E-62)."""
    datum_schreiben: date | None
    versendet_am: date | None
    gegenstandslos: bool
    """Das Schriftstück ist erledigt (E-60); etwas anderes als ``entwurf``."""


class SchriftstueckEingabe(BaseModel):
    """Stand eines Schriftstücks (E-60); alle Angaben werden ersetzt."""

    bezeichnung: str | None = Field(default=None, max_length=BEZEICHNUNG_LAENGE)
    datum_schreiben: date | None = None
    versendet_am: date | None = None
    gegenstandslos: bool = False


class BelegEingabe(BaseModel):
    dokument_id: uuid.UUID


def _ausgabe(eintrag: Aktendokument) -> DokumentAusgabe:
    dokument = eintrag.dokument
    angaben = eintrag.schriftstueck
    return DokumentAusgabe(
        id=dokument.id,
        art=Dateiart(dokument.art),
        dateiname=dokument.dateiname,
        groesse=dokument.groesse,
        angelegt_am=dokument.angelegt_am,
        belegt=list(eintrag.ereignisse),
        entwurf=eintrag.entwurf,
        bezeichnung=angaben.bezeichnung,
        bezeichnung_nicht_lesbar=eintrag.bezeichnung_nicht_lesbar,
        datum_schreiben=angaben.datum_schreiben,
        versendet_am=angaben.versendet_am,
        gegenstandslos=angaben.gegenstandslos,
    )


def _schriftstueck(eingabe: SchriftstueckEingabe) -> Schriftstueck:
    return Schriftstueck(
        bezeichnung=eingabe.bezeichnung,
        datum_schreiben=eingabe.datum_schreiben,
        versendet_am=eingabe.versendet_am,
        gegenstandslos=eingabe.gegenstandslos,
    )


@contextmanager
def _fehler() -> Generator[None]:
    try:
        yield
    except (
        AkteUnbekanntError,
        EreignisUnbekanntError,
        DokumentUnbekanntError,
        GlaeubigerUnbekanntError,
    ) as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except (DokumentUngueltigError, EingabeUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except DokumentBeschaedigtError as fehler:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(fehler)) from fehler


def _herunterladen(dokument: Dokument, inhalt: bytes) -> Response:
    return Response(
        content=inhalt,
        media_type=MEDIENTYP[Dateiart(dokument.art)],
        headers={
            "Content-Disposition": _content_disposition(dokument.dateiname),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _content_disposition(dateiname: str) -> str:
    """``attachment`` mit ASCII-Ersatz und dem vollen Namen nach RFC 6266 und RFC 8187."""
    ersatz = "".join(
        zeichen if 32 <= ord(zeichen) < 127 and zeichen not in '"\\' else "_"
        for zeichen in dateiname
    )
    return f"attachment; filename=\"{ersatz}\"; filename*=UTF-8''{quote(dateiname, safe='')}"


@router.get("/akten/{akte_id}/dokumente")
def liste_dokumente(
    akte_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    antwort: Response,
) -> list[DokumentAusgabe]:
    """Dokumente der Akte mit dem Stand des Schriftstücks (E-60); ab Stufe ``lesen`` (Kap.
    11.1, Rechte). Die Antwort landet in keinem Zwischenspeicher."""
    antwort.headers["Cache-Control"] = "no-store"
    with _fehler():
        pruefe_recht(session, person, akte_id, "lesen")
        return [
            _ausgabe(a)
            for a in dokumente_der_akte(
                session,
                haushalt_id=anmeldung.haushalt_id,
                akte_id=akte_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            )
        ]


@router.post("/akten/{akte_id}/dokumente", status_code=status.HTTP_201_CREATED)
def lade_dokument_hoch(
    akte_id: uuid.UUID,
    daten: Annotated[bytes, Body(media_type="application/octet-stream")],
    dateiname: DateinameAbh,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ablage: DokumentAblage,
    ereignis_id: Annotated[
        uuid.UUID | None, Query(description="Optional: Beleg dieses Ereignisses")
    ] = None,
) -> DokumentAusgabe:
    """Datei als Dokument der Akte ablegen, optional als Beleg eines ihrer Ereignisse.

    Den Dateinamen trägt der Header ``X-Dateiname`` (RFC 8187), nie die URL: Sie steht in den
    Zugriffsprotokollen, und ein Dateiname kann Namen oder Aktenzeichen nennen. Ab Stufe
    ``bearbeiten`` (Kap. 11.1, Rechte).
    """
    if len(daten) > HOECHSTGROESSE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Die Datei ist größer als 20 MiB.")
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        neu = lege_aktendokument_an(
            session,
            ablage,
            haushalt_id=anmeldung.haushalt_id,
            akte_id=akte_id,
            dek=anmeldung.dek,
            dateiname=dateiname,
            daten=daten,
            ereignis_id=ereignis_id,
        )
    return _ausgabe(neu)


@router.put(
    "/akten/{akte_id}/dokumente/{dokument_id}/schriftstueck",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_schriftstueck_der_akte_route(
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    eingabe: SchriftstueckEingabe,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> None:
    """Stand des Schriftstücks ersetzen (E-60); Datei und Inhalt bleiben, wie sie sind. Ab
    Stufe ``bearbeiten``, auch an einer als irrtümlich angelegt geschlossenen Akte."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        aendere_schriftstueck_der_akte(
            session,
            haushalt_id=anmeldung.haushalt_id,
            akte_id=akte_id,
            dokument_id=dokument_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=_schriftstueck(eingabe),
        )


@router.get(
    "/akten/{akte_id}/dokumente/{dokument_id}/inhalt",
    response_class=Response,
    responses={200: {"content": {typ: {} for typ in MEDIENTYP.values()}}},
)
def lade_dokument_herunter(
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ablage: DokumentAblage,
) -> Response:
    """Entschlüsselter Inhalt zum Herunterladen, nie zum Anzeigen im Browserfenster; ab Stufe
    ``lesen``."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "lesen")
        dokument, inhalt = lies_aktendokument(
            session,
            ablage,
            haushalt_id=anmeldung.haushalt_id,
            akte_id=akte_id,
            dek=anmeldung.dek,
            dokument_id=dokument_id,
        )
    return _herunterladen(dokument, inhalt)


@router.delete("/akten/{akte_id}/dokumente/{dokument_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_dokument(
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    haushalt_id: HaushaltId,
    person: PersonAbh,
    ablage: DokumentAblage,
) -> None:
    """Dokument endgültig löschen; ältere Sicherungen enthalten es bis zu ihrem Ablauf. Ab
    Stufe ``bearbeiten``."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        loesche_aktendokument(
            session, ablage, haushalt_id=haushalt_id, akte_id=akte_id, dokument_id=dokument_id
        )


@router.post(
    "/akten/{akte_id}/ereignisse/{ereignis_id}/belege", status_code=status.HTTP_204_NO_CONTENT
)
def fuege_ereignisbeleg_hinzu(
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    eingabe: BelegEingabe,
    session: Sitzung,
    haushalt_id: HaushaltId,
    person: PersonAbh,
) -> None:
    """Dokument der Akte als weiteren Beleg des Ereignisses; ein Ereignis hat beliebig viele.
    Ab Stufe ``bearbeiten``."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        fuege_beleg_hinzu(
            session,
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            ereignis_id=ereignis_id,
            dokument_id=eingabe.dokument_id,
        )


@router.delete(
    "/akten/{akte_id}/ereignisse/{ereignis_id}/belege/{dokument_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def entferne_ereignisbeleg(
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    haushalt_id: HaushaltId,
    person: PersonAbh,
) -> None:
    """Dokument als Beleg vom Ereignis lösen; das Dokument bleibt an der Akte. Ab Stufe
    ``bearbeiten``."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        entferne_beleg(
            session,
            haushalt_id=haushalt_id,
            akte_id=akte_id,
            ereignis_id=ereignis_id,
            dokument_id=dokument_id,
        )


# --- Dokumente am Gläubiger (Kap. 4.5, 11.1; E-57) ---------------------------------------------


@router.get("/glaeubiger/{glaeubiger_id}/dokumente")
def liste_glaeubigerdokumente(
    glaeubiger_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    antwort: Response,
) -> list[DokumentAusgabe]:
    """Dokumente am Gläubiger, die die Person sieht, mit dem Stand des Schriftstücks (E-60);
    sichtbar wie Einträge am Gläubiger. Die Antwort landet in keinem Zwischenspeicher."""
    antwort.headers["Cache-Control"] = "no-store"
    with _fehler():
        return [
            _ausgabe(a)
            for a in dokumente_am_glaeubiger(
                session,
                person=person,
                glaeubiger_id=glaeubiger_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            )
        ]


@router.post("/glaeubiger/{glaeubiger_id}/dokumente", status_code=status.HTTP_201_CREATED)
def lade_glaeubigerdokument_hoch(
    glaeubiger_id: uuid.UUID,
    daten: Annotated[bytes, Body(media_type="application/octet-stream")],
    dateiname: DateinameAbh,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ablage: DokumentAblage,
    ereignis_id: Annotated[
        uuid.UUID | None, Query(description="Optional: Beleg dieses Eintrags am Gläubiger")
    ] = None,
) -> DokumentAusgabe:
    """Datei als Dokument am Gläubiger ablegen, optional als Beleg eines Schriftverkehrs am
    Gläubiger (E-57). Das Dokument gehört dem, der es anlegt. Den Dateinamen trägt der Header
    ``X-Dateiname``, nie die URL."""
    if len(daten) > HOECHSTGROESSE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Die Datei ist größer als 20 MiB.")
    with _fehler():
        neu = lege_glaeubigerdokument_an(
            session,
            ablage,
            person=person,
            glaeubiger_id=glaeubiger_id,
            dek=anmeldung.dek,
            dateiname=dateiname,
            daten=daten,
            ereignis_id=ereignis_id,
        )
    return _ausgabe(neu)


@router.put(
    "/glaeubiger/{glaeubiger_id}/dokumente/{dokument_id}/schriftstueck",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_schriftstueck_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID,
    dokument_id: uuid.UUID,
    eingabe: SchriftstueckEingabe,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> None:
    """Stand eines Schriftstücks am Gläubiger ersetzen (E-60); wer das Dokument sieht, darf es,
    wie die übrigen Einträge am Gläubiger."""
    with _fehler():
        aendere_schriftstueck_am_glaeubiger(
            session,
            person=person,
            glaeubiger_id=glaeubiger_id,
            dokument_id=dokument_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=_schriftstueck(eingabe),
        )


@router.get(
    "/glaeubiger/{glaeubiger_id}/dokumente/{dokument_id}/inhalt",
    response_class=Response,
    responses={200: {"content": {typ: {} for typ in MEDIENTYP.values()}}},
)
def lade_glaeubigerdokument_herunter(
    glaeubiger_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ablage: DokumentAblage,
) -> Response:
    """Entschlüsselter Inhalt zum Herunterladen, nie zum Anzeigen im Browserfenster."""
    with _fehler():
        dokument, inhalt = lies_glaeubigerdokument(
            session,
            ablage,
            person=person,
            glaeubiger_id=glaeubiger_id,
            dek=anmeldung.dek,
            dokument_id=dokument_id,
        )
    return _herunterladen(dokument, inhalt)


@router.delete(
    "/glaeubiger/{glaeubiger_id}/dokumente/{dokument_id}", status_code=status.HTTP_204_NO_CONTENT
)
def loesche_glaeubigerdokument_route(
    glaeubiger_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    ablage: DokumentAblage,
) -> None:
    """Dokument am Gläubiger endgültig löschen; ältere Sicherungen enthalten es bis zu ihrem
    Ablauf."""
    with _fehler():
        loesche_glaeubigerdokument(
            session, ablage, person=person, glaeubiger_id=glaeubiger_id, dokument_id=dokument_id
        )


@router.post(
    "/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}/belege",
    status_code=status.HTTP_204_NO_CONTENT,
)
def fuege_glaeubigerbeleg_hinzu_route(
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    eingabe: BelegEingabe,
    session: Sitzung,
    person: PersonAbh,
) -> None:
    """Dokument am Gläubiger als weiteren Beleg eines Schriftverkehrs am Gläubiger."""
    with _fehler():
        fuege_glaeubigerbeleg_hinzu(
            session,
            person=person,
            glaeubiger_id=glaeubiger_id,
            ereignis_id=ereignis_id,
            dokument_id=eingabe.dokument_id,
        )


@router.delete(
    "/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}/belege/{dokument_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def entferne_glaeubigerbeleg_route(
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
) -> None:
    """Dokument als Beleg vom Eintrag lösen; das Dokument bleibt am Gläubiger."""
    with _fehler():
        entferne_glaeubigerbeleg(
            session,
            person=person,
            glaeubiger_id=glaeubiger_id,
            ereignis_id=ereignis_id,
            dokument_id=dokument_id,
        )
