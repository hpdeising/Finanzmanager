# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lesende Werkzeuge des Moduls für den MCP-Server (Fachkonzept 11.1, E-64; M9c, PR 4).

``akten``, ``akte``, ``berechnung``, ``chronik``, ``glaeubiger`` und ``wiedervorlagen``. Jedes
Werkzeug ruft dieselbe Funktion wie die Route der API auf, mit denselben Rechten; eine zweite
Logik gibt es nicht. Die Antwort ist die der API als JSON: Beträge als Text, Daten nach ISO 8601.

Inhalte Dritter stehen nicht in ``daten``, sondern in ``inhalte_dritter``, je Entität unter
ihrer ID; der Server kennzeichnet sie als nicht vertrauenswürdige Daten. Das sind der Text des
Schriftverkehrs, die Notizen an Akte, Gläubiger und Wiedervorlage, Rechtsgrund und Einschätzung.

Gelesene Entitäten für das Audit-Log: bei einer Liste jede gelistete Akte oder jeden gelisteten
Gläubiger, bei einer leeren Liste den Haushalt; sonst die Akte oder den Gläubiger, nach dem
gefragt wurde.

Sieht die Person eine Akte oder einen Gläubiger nicht, oder gibt es sie nicht, antwortet das
Werkzeug in beiden Fällen gleich, wie die API mit 404.
"""

import uuid
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.mcp import REGISTER, Aufruf, Ergebnis, Gelesen, NichtGefundenError, Werkzeug
from app.kern.sicherheit import Person
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    AkteUnbekanntError,
    GlaeubigerUnbekanntError,
    akten,
    glaeubiger_sichtbar,
)
from app.module.verbindlichkeiten.api.routen import (
    akte_detail,
    akten_zeilen,
    aktentexte,
    chronik_der_akte,
    chronik_des_glaeubigers,
    glaeubiger_detail,
    glaeubiger_liste,
    wiedervorlagen_akte,
    wiedervorlagen_glaeubiger,
)
from app.module.verbindlichkeiten.api.schemas import ChronikAbfrage
from app.module.verbindlichkeiten.db import Glaeubiger
from app.module.verbindlichkeiten.domain import Schriftrichtung


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AktenEingabe(_Eingabe):
    stichtag: date | None = Field(default=None, description="Stichtag; ohne Angabe heute.")
    auch_irrtuemliche: bool = Field(
        default=False, description="Auch Akten, die als irrtümlich angelegt geschlossen sind."
    )


class AkteAbfrage(_Eingabe):
    akte_id: uuid.UUID
    stichtag: date | None = Field(default=None, description="Stichtag; ohne Angabe heute.")


class _AkteOderGlaeubiger(_Eingabe):
    akte_id: uuid.UUID | None = None
    glaeubiger_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _genau_eins(self) -> Self:
        if (self.akte_id is None) == (self.glaeubiger_id is None):
            msg = "Genau eines von akte_id und glaeubiger_id angeben."
            raise ValueError(msg)
        return self


class ChronikEingabe(_AkteOderGlaeubiger):
    richtungen: list[Schriftrichtung] = Field(
        default_factory=list[Schriftrichtung],
        description="Nur Schriftverkehr in diese Richtungen; leer heißt alle.",
    )
    suche: str = Field(default="", max_length=200, description="Suche in Text und Art.")


class WiedervorlagenEingabe(_AkteOderGlaeubiger):
    pass


class GlaeubigerEingabe(_Eingabe):
    glaeubiger_id: uuid.UUID | None = Field(
        default=None, description="Ohne Angabe die Liste der Gläubiger, mit Angabe einer."
    )


@contextmanager
def _nicht_gefunden() -> Generator[None]:
    try:
        yield
    except (AkteUnbekanntError, GlaeubigerUnbekanntError):
        raise NichtGefundenError from None


def _json(modell: BaseModel) -> dict[str, Any]:
    return modell.model_dump(mode="json")


def _herausnehmen(
    eintraege: Sequence[BaseModel], felder: Sequence[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Felder mit Inhalten Dritter aus jedem Eintrag in ein eigenes Feld, je ID des Eintrags."""
    daten: list[dict[str, Any]] = []
    dritte: dict[str, Any] = {}
    for eintrag in eintraege:
        zeile = _json(eintrag)
        inhalte = {feld: zeile.pop(feld) for feld in felder}
        if any(wert is not None for wert in inhalte.values()):
            dritte[str(zeile["id"])] = inhalte
        daten.append(zeile)
    return daten, dritte


def _liste_oder_haushalt(person: Person, typ: str, ids: Sequence[uuid.UUID]) -> list[Gelesen]:
    if not ids:
        return [Gelesen("haushalt", person.haushalt_id)]
    return [Gelesen(typ, i) for i in ids]


# --- Werkzeuge ----------------------------------------------------------------------------------


def lies_akten(session: Session, aufruf: Aufruf, eingabe: AktenEingabe) -> Ergebnis:
    """Akten mit Status und Restschuld zum Stichtag, wie ``GET /akten`` (Kap. 11.1, Rechte)."""
    tag = eingabe.stichtag or heute()
    zeilen = akten_zeilen(
        session,
        aufruf.person,
        aufruf.stammdaten,
        tag,
        auch_irrtuemliche=eingabe.auch_irrtuemliche,
    )
    return Ergebnis(
        daten={"stichtag": tag.isoformat(), "akten": [_json(z) for z in zeilen]},
        gelesen=_liste_oder_haushalt(aufruf.person, "akte", [z.id for z in zeilen]),
    )


def lies_akte(session: Session, aufruf: Aufruf, eingabe: AkteAbfrage) -> Ergebnis:
    """Akte mit Berechnung, Fristen, Verjährung und Status, wie ``GET /akten/{id}``; dazu
    Rechtsgrund, Notiz und Einschätzung wie ``GET /akten/{id}/texte``, als Inhalte Dritter."""
    with _nicht_gefunden():
        detail = akte_detail(
            session,
            aufruf.person,
            aufruf.stammdaten,
            eingabe.akte_id,
            eingabe.stichtag or heute(),
        )
        texte = aktentexte(session, aufruf.person, eingabe.akte_id, aufruf.schluesselbund)
    daten = _json(detail)
    daten["texte_nicht_lesbar"] = list(texte.nicht_lesbar)
    inhalte = {
        "rechtsgrund": texte.rechtsgrund,
        "notiz": texte.notiz,
        "einschaetzung": texte.einschaetzung,
    }
    dritte = {str(eingabe.akte_id): inhalte} if any(w is not None for w in inhalte.values()) else {}
    return Ergebnis(
        daten=daten, gelesen=(Gelesen("akte", eingabe.akte_id),), inhalte_dritter=dritte
    )


def lies_berechnung(session: Session, aufruf: Aufruf, eingabe: AkteAbfrage) -> Ergebnis:
    """Berechnung der Akte zum Stichtag: dieselbe Berechnung wie in ``GET /akten/{id}`` (E-21),
    mit Hauptforderung, Zinsen, Kosten, Restschuld und den Abschnitten der Verzinsung."""
    with _nicht_gefunden():
        detail = akte_detail(
            session,
            aufruf.person,
            aufruf.stammdaten,
            eingabe.akte_id,
            eingabe.stichtag or heute(),
        )
    return Ergebnis(
        daten={
            "akte_id": str(detail.id),
            "stichtag": detail.stichtag.isoformat(),
            "berechnung": None if detail.berechnung is None else _json(detail.berechnung),
            "hinweise": list(detail.hinweise),
        },
        gelesen=(Gelesen("akte", eingabe.akte_id),),
    )


def lies_chronik(session: Session, aufruf: Aufruf, eingabe: ChronikEingabe) -> Ergebnis:
    """Chronik der Akte oder Schriftverkehr am Gläubiger, wie ``POST …/chronik`` (E-57)."""
    abfrage = ChronikAbfrage(richtungen=eingabe.richtungen, suche=eingabe.suche)
    with _nicht_gefunden():
        if eingabe.akte_id is not None:
            eintraege = chronik_der_akte(
                session, aufruf.person, eingabe.akte_id, abfrage, aufruf.schluesselbund
            )
            gelesen = Gelesen("akte", eingabe.akte_id)
        elif eingabe.glaeubiger_id is not None:
            eintraege = chronik_des_glaeubigers(
                session, aufruf.person, eingabe.glaeubiger_id, abfrage, aufruf.schluesselbund
            )
            gelesen = Gelesen("glaeubiger", eingabe.glaeubiger_id)
        else:  # die Eingabe verlangt genau eines von beiden
            raise NichtGefundenError
    daten, dritte = _herausnehmen(eintraege, ("text",))
    return Ergebnis(daten={"eintraege": daten}, gelesen=(gelesen,), inhalte_dritter=dritte)


def lies_glaeubiger(session: Session, aufruf: Aufruf, eingabe: GlaeubigerEingabe) -> Ergebnis:
    """Ohne ID die Gläubiger, die die Person sieht, wie ``GET /glaeubiger``; mit ID einer mit
    seinen Angaben, wie ``GET /glaeubiger/{id}``, die Notiz als Inhalt Dritter (E-57)."""
    if eingabe.glaeubiger_id is None:
        liste = glaeubiger_liste(session, aufruf.person)
        return Ergebnis(
            daten={"glaeubiger": [_json(g) for g in liste]},
            gelesen=_liste_oder_haushalt(aufruf.person, "glaeubiger", [g.id for g in liste]),
        )
    with _nicht_gefunden():
        detail = glaeubiger_detail(
            session, aufruf.person, eingabe.glaeubiger_id, aufruf.schluesselbund
        )
    [daten], dritte = _herausnehmen([detail], ("notiz",))
    return Ergebnis(
        daten=daten,
        gelesen=(Gelesen("glaeubiger", eingabe.glaeubiger_id),),
        inhalte_dritter=dritte,
    )


def lies_wiedervorlagen(
    session: Session, aufruf: Aufruf, eingabe: WiedervorlagenEingabe
) -> Ergebnis:
    """Wiedervorlagen der Akte oder am Gläubiger, wie ``GET …/wiedervorlagen`` (E-57); offene
    nach Fälligkeit zuerst. Die Notizen stehen als Inhalte Dritter darin."""
    with _nicht_gefunden():
        if eingabe.akte_id is not None:
            liste = wiedervorlagen_akte(
                session, aufruf.person, eingabe.akte_id, aufruf.schluesselbund
            )
            gelesen = Gelesen("akte", eingabe.akte_id)
        elif eingabe.glaeubiger_id is not None:
            liste = wiedervorlagen_glaeubiger(
                session, aufruf.person, eingabe.glaeubiger_id, aufruf.schluesselbund
            )
            gelesen = Gelesen("glaeubiger", eingabe.glaeubiger_id)
        else:  # die Eingabe verlangt genau eines von beiden
            raise NichtGefundenError
    daten, dritte = _herausnehmen(liste, ("notiz",))
    return Ergebnis(daten={"wiedervorlagen": daten}, gelesen=(gelesen,), inhalte_dritter=dritte)


# --- Beispiele für den Test „nur lesend“ (S4) ----------------------------------------------------


def _erste_akte(session: Session, person: Person) -> uuid.UUID | None:
    kopf = next(iter(akten(session, haushalt_id=person.haushalt_id, person=person)), None)
    return None if kopf is None else kopf.id


def _erster_glaeubiger(session: Session, person: Person) -> uuid.UUID | None:
    return session.scalars(
        select(Glaeubiger.id).where(glaeubiger_sichtbar(person)).order_by(Glaeubiger.name)
    ).first()


Beispiele = Callable[[Session, Person], Sequence[Mapping[str, Any]]]


def _mit_akte(*weitere: Mapping[str, Any]) -> Beispiele:
    def beispiele(session: Session, person: Person) -> Sequence[Mapping[str, Any]]:
        akte_id = _erste_akte(session, person)
        if akte_id is None:
            return ()
        return tuple({"akte_id": str(akte_id), **w} for w in weitere or ({},))

    return beispiele


def _akte_oder_glaeubiger(session: Session, person: Person) -> Sequence[Mapping[str, Any]]:
    beispiele: list[Mapping[str, Any]] = []
    if (akte_id := _erste_akte(session, person)) is not None:
        beispiele.append({"akte_id": str(akte_id)})
    if (glaeubiger_id := _erster_glaeubiger(session, person)) is not None:
        beispiele.append({"glaeubiger_id": str(glaeubiger_id)})
    return beispiele


def _beispiele_akten(_session: Session, _person: Person) -> Sequence[Mapping[str, Any]]:
    return ({}, {"auch_irrtuemliche": True, "stichtag": "2025-08-31"})


def _beispiele_glaeubiger(session: Session, person: Person) -> Sequence[Mapping[str, Any]]:
    glaeubiger_id = _erster_glaeubiger(session, person)
    return ({},) if glaeubiger_id is None else ({}, {"glaeubiger_id": str(glaeubiger_id)})


AKTEN = Werkzeug(
    name="akten",
    beschreibung=(
        "Akten, die die Person sieht, mit Gläubiger, Status und Restschuld zum Stichtag (ohne"
        " Angabe heute). Ruhende Akten stehen am Ende."
    ),
    eingabe=AktenEingabe,
    ausfuehren=lies_akten,
    beispiele=_beispiele_akten,
)
AKTE = Werkzeug(
    name="akte",
    beschreibung=(
        "Eine Akte mit Bestandteilen, Ereignissen, Titeln, Aktenzeichen, Berechnung, Fristen,"
        " Verjährung und Status zum Stichtag; Rechtsgrund, Notiz und Einschätzung als Inhalte"
        " Dritter."
    ),
    eingabe=AkteAbfrage,
    ausfuehren=lies_akte,
    beispiele=_mit_akte(),
)
BERECHNUNG = Werkzeug(
    name="berechnung",
    beschreibung=(
        "Berechnung einer Akte zum Stichtag: Hauptforderung, Zinsen, Kosten, Nebenforderung,"
        " Restschuld, Überzahlung und die Abschnitte der Verzinsung."
    ),
    eingabe=AkteAbfrage,
    ausfuehren=lies_berechnung,
    beispiele=_mit_akte({}, {"stichtag": "2025-08-31"}),
)
CHRONIK = Werkzeug(
    name="chronik",
    beschreibung=(
        "Ereignisse einer Akte nach Datum, oder der Schriftverkehr an einem Gläubiger; filterbar"
        " nach Richtung und mit Suche im Schriftverkehr. Die Texte stehen als Inhalte Dritter"
        " darin."
    ),
    eingabe=ChronikEingabe,
    ausfuehren=lies_chronik,
    beispiele=_akte_oder_glaeubiger,
)
GLAEUBIGER = Werkzeug(
    name="glaeubiger",
    beschreibung=(
        "Ohne glaeubiger_id die Gläubiger, die die Person sieht; mit glaeubiger_id einer mit"
        " Art, Anschrift und Kontakt, die Notiz als Inhalt Dritter."
    ),
    eingabe=GlaeubigerEingabe,
    ausfuehren=lies_glaeubiger,
    beispiele=_beispiele_glaeubiger,
)
WIEDERVORLAGEN = Werkzeug(
    name="wiedervorlagen",
    beschreibung=(
        "Wiedervorlagen einer Akte oder an einem Gläubiger mit Fälligkeit und Stand; offene"
        " zuerst. Die Notizen stehen als Inhalte Dritter darin."
    ),
    eingabe=WiedervorlagenEingabe,
    ausfuehren=lies_wiedervorlagen,
    beispiele=_akte_oder_glaeubiger,
)

for _werkzeug in (AKTEN, AKTE, BERECHNUNG, CHRONIK, GLAEUBIGER, WIEDERVORLAGEN):
    REGISTER.melde_an(_werkzeug)
