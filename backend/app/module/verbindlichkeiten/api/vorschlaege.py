# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschläge eines Sprachmodells (Fachkonzept 4.5, 11.1; E-64; M9c, PR 6).

Ein Werkzeug des MCP-Servers legt eine Zahlung, ein Ereignis, eine Wiedervorlage oder einen
Schriftverkehr nur als Vorschlag an (S5). Der Inhalt ist die Eingabe, mit der die Oberfläche
dasselbe erfasst, als JSON und mit dem DEK verschlüsselt (E-62). Ein Eintrag am Gläubiger nennt
den Gläubiger im Inhalt (``glaeubiger_id``). Vertreter und Titel eines Ereignisses stehen als
ID darin, nicht als Herkunftsschlüssel wie im Übernahmeformat (E-63): Ein Vorschlag verweist
auf Bestehendes.

Rechte (Kap. 11.1): Vorschläge an einer Akte legt der Zugang nur an, wo die Person bearbeiten
darf; am Gläubiger, wo sie ihn sieht. Ein Vorschlag ist nur für die Person sichtbar, deren
Zugang ihn angelegt hat, und nur, solange sie die Akte bearbeiten darf oder den Gläubiger sieht.

Übernehmen ruft in der Sitzung der Person dieselbe Funktion auf wie die Route des Erfassens,
mit allen Prüfungen und Rechten. Scheitert sie, endet die Anfrage mit deren Meldung; die
Transaktion rollt zurück, und der Vorschlag bleibt offen. Übernehmen und Verwerfen stehen mit
Zugang ``anmeldung`` im Audit-Log (Trigger, Migration 0039).
"""

import json
import uuid
from datetime import datetime
from typing import Any, Final, Literal, cast

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund, jetzt, schluesselbund_des_benutzers
from app.kern.texte import lies_text, verschluessele_text
from app.kern.web import AngemeldetAbh, PersonAbh, Sitzung
from app.kern.web.abhaengigkeiten import Angemeldet
from app.module.verbindlichkeiten.akten import (
    AkteUnbekanntError,
    GlaeubigerUnbekanntError,
    KeinRechtError,
    glaeubiger_sichtbar,
    pruefe_recht,
)
from app.module.verbindlichkeiten.api.routen import (
    neue_wiedervorlage_am_glaeubiger,
    neue_wiedervorlage_der_akte,
    neue_zahlung,
    neuer_schriftverkehr,
    neuer_schriftverkehr_am_glaeubiger,
    neues_ereignis,
)
from app.module.verbindlichkeiten.api.schemas import (
    Angelegt,
    EreignisEingabe,
    SchriftverkehrEingabe,
    WiedervorlageEingabe,
    ZahlungEingabe,
)
from app.module.verbindlichkeiten.db import Akte, Glaeubiger, Vorschlag
from app.module.verbindlichkeiten.db.modelle import VORSCHLAG_INHALT
from app.module.verbindlichkeiten.db.texte import VORSCHLAG
from app.module.verbindlichkeiten.domain import EingabeUngueltigError

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten", "vorschlaege"])

Vorschlagsart = Literal["zahlung", "ereignis", "wiedervorlage", "schriftverkehr"]


class WiedervorlageVorschlag(WiedervorlageEingabe):
    """Wiedervorlage als Vorschlag; am Gläubiger mit seiner ID, an der Akte ohne."""

    glaeubiger_id: uuid.UUID | None = None


class SchriftverkehrVorschlag(SchriftverkehrEingabe):
    """Schriftverkehr als Vorschlag; am Gläubiger mit seiner ID, an der Akte ohne."""

    glaeubiger_id: uuid.UUID | None = None


INHALTE: Final[dict[str, type[BaseModel]]] = {
    "zahlung": ZahlungEingabe,
    "ereignis": EreignisEingabe,
    "wiedervorlage": WiedervorlageVorschlag,
    "schriftverkehr": SchriftverkehrVorschlag,
}
_SPALTE: Final = "inhalt"
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM.
_UEBERHANG: Final = 28


class OffenerVorschlagAusgabe(BaseModel):
    """Ein offener Vorschlag für die Seite „Vorschläge“.

    ``inhalt`` sind die Angaben, wie sie das Erfassen erwartet: Beträge als Text, Daten nach
    ISO 8601. ``null``, wenn er sich nicht lesen lässt; übernehmen lässt er sich dann nicht,
    verwerfen schon.
    """

    id: uuid.UUID
    art: str
    akte_id: uuid.UUID | None
    glaeubiger_id: uuid.UUID | None
    glaeubiger_name: str | None
    angelegt_am: datetime
    inhalt: dict[str, Any] | None


# --- Anlegen (Werkzeuge) ------------------------------------------------------------------------


def _glaeubiger_sichtbar(session: Session, person: Person, glaeubiger_id: uuid.UUID) -> bool:
    gefunden = session.scalar(
        select(Glaeubiger.id).where(Glaeubiger.id == glaeubiger_id, glaeubiger_sichtbar(person))
    )
    return gefunden is not None


def lege_vorschlag_an(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    *,
    art: Vorschlagsart,
    akte_id: uuid.UUID | None,
    inhalt: BaseModel,
) -> uuid.UUID:
    """Vorschlag anlegen; ändert sonst nichts (Kap. 11.1, S5).

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht oder es sie nicht gibt.
        GlaeubigerUnbekanntError: ebenso beim Gläubiger.
        KeinRechtError: wenn sie die Akte nur lesen darf.
        EingabeUngueltigError: wenn Akte und Gläubiger nicht zur Art passen oder der Inhalt
            zu lang ist.
    """
    if not isinstance(inhalt, INHALTE[art]):
        msg = f"Der Inhalt passt nicht zur Art {art}."
        raise TypeError(msg)
    glaeubiger_id: uuid.UUID | None = getattr(inhalt, "glaeubiger_id", None)
    if (akte_id is None) == (glaeubiger_id is None):
        msg = "Genau eines von akte_id und glaeubiger_id angeben."
        raise EingabeUngueltigError(msg)
    if akte_id is not None:
        pruefe_recht(session, person, akte_id, "bearbeiten")
    elif glaeubiger_id is not None and not _glaeubiger_sichtbar(session, person, glaeubiger_id):
        raise GlaeubigerUnbekanntError(str(glaeubiger_id))
    text = inhalt.model_dump_json()
    if len(text.encode()) + _UEBERHANG > VORSCHLAG_INHALT:
        msg = "Der Vorschlag ist zu lang."
        raise EingabeUngueltigError(msg)
    vorschlag_id = uuid.uuid4()
    session.add(
        Vorschlag(
            id=vorschlag_id,
            haushalt_id=person.haushalt_id,
            benutzer_id=person.benutzer_id,
            akte_id=akte_id,
            art=art,
            inhalt=verschluessele_text(
                bund.dek, VORSCHLAG, _SPALTE, vorschlag_id, bund.version, text
            ),
            schluesselversion=bund.version,
            # Uhrzeit des Aufrufs statt der Transaktion: Die Liste ordnet danach.
            angelegt_am=jetzt(),
        )
    )
    session.flush()
    return vorschlag_id


# --- Lesen --------------------------------------------------------------------------------------


def _inhalt(bund: Schluesselbund, zeile: Vorschlag) -> dict[str, Any] | None:
    """Inhalt als JSON-Objekt; ``None``, wenn er sich nicht öffnen oder lesen lässt."""
    text = lies_text(bund, VORSCHLAG, _SPALTE, zeile.id, zeile.schluesselversion, zeile.inhalt)
    if not isinstance(text, str):
        return None
    try:
        daten: object = json.loads(text)
    except ValueError:
        return None
    if not isinstance(daten, dict):
        return None
    return {str(feld): wert for feld, wert in cast("dict[object, Any]", daten).items()}


def _sichtbar(
    session: Session, person: Person, zeile: Vorschlag, inhalt: dict[str, Any] | None
) -> bool:
    """Nur solange die Person die Akte bearbeiten darf oder den Gläubiger sieht (Kap. 11.1)."""
    if zeile.akte_id is not None:
        try:
            pruefe_recht(session, person, zeile.akte_id, "bearbeiten")
        except (AkteUnbekanntError, KeinRechtError):
            return False
        return True
    if inhalt is None:
        # Ohne lesbaren Inhalt ist der Gläubiger unbekannt; der Vorschlag gehört der Person.
        return True
    try:
        glaeubiger_id = uuid.UUID(str(inhalt.get("glaeubiger_id")))
    except ValueError:
        return False
    return _glaeubiger_sichtbar(session, person, glaeubiger_id)


def _eigene_offene(person: Person) -> tuple[ColumnElement[bool], ...]:
    return (
        Vorschlag.haushalt_id == person.haushalt_id,
        Vorschlag.benutzer_id == person.benutzer_id,
        Vorschlag.status == "offen",
    )


def offene_vorschlaege(
    session: Session, person: Person, bund: Schluesselbund
) -> list[OffenerVorschlagAusgabe]:
    """Offene Vorschläge der Person, die sie sehen darf, die ältesten zuerst."""
    zeilen = session.scalars(
        select(Vorschlag)
        .where(*_eigene_offene(person))
        .order_by(Vorschlag.angelegt_am, Vorschlag.id)
    ).all()
    ausgabe: list[OffenerVorschlagAusgabe] = []
    for zeile in zeilen:
        inhalt = _inhalt(bund, zeile)
        if not _sichtbar(session, person, zeile, inhalt):
            continue
        glaeubiger_id = _glaeubiger_von(session, zeile, inhalt)
        name = None if glaeubiger_id is None else session.get(Glaeubiger, glaeubiger_id)
        ausgabe.append(
            OffenerVorschlagAusgabe(
                id=zeile.id,
                art=zeile.art,
                akte_id=zeile.akte_id,
                glaeubiger_id=glaeubiger_id,
                glaeubiger_name=None if name is None else name.name,
                angelegt_am=zeile.angelegt_am,
                inhalt=None if inhalt is None else _ohne_glaeubiger(inhalt),
            )
        )
    return ausgabe


def _glaeubiger_von(
    session: Session, zeile: Vorschlag, inhalt: dict[str, Any] | None
) -> uuid.UUID | None:
    if zeile.akte_id is not None:
        return session.scalar(select(Akte.glaeubiger_id).where(Akte.id == zeile.akte_id))
    if inhalt is None:
        return None
    return uuid.UUID(str(inhalt["glaeubiger_id"]))


def _ohne_glaeubiger(inhalt: dict[str, Any]) -> dict[str, Any]:
    return {feld: wert for feld, wert in inhalt.items() if feld != "glaeubiger_id"}


# --- Routen -------------------------------------------------------------------------------------

_NICHT_GEFUNDEN: Final = "Nicht gefunden."
_NICHT_LESBAR: Final = "Der Vorschlag lässt sich nicht lesen; er kann nur verworfen werden."


@router.get("/vorschlaege")
def liste_vorschlaege(
    session: Sitzung, person: PersonAbh, anmeldung: AngemeldetAbh
) -> list[OffenerVorschlagAusgabe]:
    """Offene Vorschläge der angemeldeten Person (Kap. 11.1); andere sehen sie nicht."""
    bund = schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)
    return offene_vorschlaege(session, person, bund)


def _offener_vorschlag(
    session: Session, person: Person, bund: Schluesselbund, vorschlag_id: uuid.UUID
) -> tuple[Vorschlag, dict[str, Any] | None]:
    """Offener, sichtbarer Vorschlag der Person, gesperrt bis zum Ende der Transaktion."""
    zeile = session.scalars(
        select(Vorschlag)
        .where(*_eigene_offene(person), Vorschlag.id == vorschlag_id)
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NICHT_GEFUNDEN)
    inhalt = _inhalt(bund, zeile)
    if not _sichtbar(session, person, zeile, inhalt):
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NICHT_GEFUNDEN)
    return zeile, inhalt


def _entscheide(zeile: Vorschlag, entscheidung: str) -> None:
    zeile.status = entscheidung
    zeile.entschieden_am = jetzt()


@router.post("/vorschlaege/{vorschlag_id}/uebernehmen", status_code=status.HTTP_201_CREATED)
def uebernimm_vorschlag(
    vorschlag_id: uuid.UUID, session: Sitzung, person: PersonAbh, anmeldung: AngemeldetAbh
) -> Angelegt:
    """Vorschlag übernehmen: dieselbe Logik wie das Erfassen (Kap. 11.1, S5).

    Antwortet mit der ID dessen, was angelegt wurde. Scheitert das Erfassen, kommt seine Meldung
    mit seinem Status zurück, und der Vorschlag bleibt offen.
    """
    bund = schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)
    zeile, inhalt = _offener_vorschlag(session, person, bund, vorschlag_id)
    if inhalt is None or zeile.art not in INHALTE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NICHT_LESBAR)
    try:
        eingabe = INHALTE[zeile.art].model_validate(inhalt)
    except ValidationError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NICHT_LESBAR) from None
    angelegt = _erfasse(session, person, anmeldung, zeile.akte_id, eingabe)
    _entscheide(zeile, "uebernommen")
    session.flush()
    return angelegt


def _erfasse(
    session: Session,
    person: Person,
    anmeldung: Angemeldet,
    akte_id: uuid.UUID | None,
    eingabe: BaseModel,
) -> Angelegt:
    """Die Route des Erfassens zur Art des Vorschlags aufrufen."""
    if isinstance(eingabe, ZahlungEingabe) and akte_id is not None:
        return neue_zahlung(akte_id, eingabe, session, person)
    if isinstance(eingabe, EreignisEingabe) and akte_id is not None:
        return neues_ereignis(akte_id, eingabe, session, person)
    if isinstance(eingabe, WiedervorlageVorschlag):
        angaben = WiedervorlageEingabe.model_validate(eingabe.model_dump(exclude={"glaeubiger_id"}))
        if akte_id is not None:
            return neue_wiedervorlage_der_akte(akte_id, angaben, session, person, anmeldung)
        if eingabe.glaeubiger_id is not None:
            return neue_wiedervorlage_am_glaeubiger(
                eingabe.glaeubiger_id, angaben, session, person, anmeldung
            )
    if isinstance(eingabe, SchriftverkehrVorschlag):
        eintrag = SchriftverkehrEingabe.model_validate(
            eingabe.model_dump(exclude={"glaeubiger_id"})
        )
        if akte_id is not None:
            return neuer_schriftverkehr(akte_id, eintrag, session, person, anmeldung)
        if eingabe.glaeubiger_id is not None:
            return neuer_schriftverkehr_am_glaeubiger(
                eingabe.glaeubiger_id, eintrag, session, person, anmeldung
            )
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NICHT_LESBAR)


@router.post("/vorschlaege/{vorschlag_id}/verwerfen", status_code=status.HTTP_204_NO_CONTENT)
def verwirf_vorschlag(
    vorschlag_id: uuid.UUID, session: Sitzung, person: PersonAbh, anmeldung: AngemeldetAbh
) -> Response:
    """Vorschlag verwerfen; er ändert nichts und verschwindet aus der Liste (Kap. 11.1)."""
    bund = schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)
    zeile, _ = _offener_vorschlag(session, person, bund, vorschlag_id)
    _entscheide(zeile, "verworfen")
    session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
