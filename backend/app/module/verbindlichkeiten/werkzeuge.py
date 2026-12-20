# SPDX-License-Identifier: AGPL-3.0-or-later
"""Werkzeuge des Moduls für den MCP-Server (Fachkonzept 11.1, E-64; M9c, PR 4 und 5).

Lesend: ``akten``, ``akte``, ``berechnung``, ``chronik``, ``glaeubiger`` und
``wiedervorlagen``. Dazu ``schreiben_entwerfen``: ein Schreiben aus Kap. 9 als Text, wie mit der
Stufe „lesen“, ohne Ablage und ohne Ereignis. Jedes Werkzeug ruft dieselbe Funktion wie die
Route der API auf, mit denselben Rechten; eine zweite Logik gibt es nicht. Die Antwort ist die
der API als JSON: Beträge als Text, Daten nach ISO 8601.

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
from typing import Any, Final, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import text_aus_word
from app.kern.mcp import (
    REGISTER,
    Aufruf,
    EingabeAbgelehntError,
    Ergebnis,
    Gelesen,
    NichtGefundenError,
    Werkzeug,
)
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
from app.module.verbindlichkeiten.api.schreiben import (
    EmpfaengervorschlagAusgabe,
    PostanschriftDaten,
    SchreibenEingabe,
    schreiben_als_word,
    vorbelegung_der_akte,
)
from app.module.verbindlichkeiten.db import Glaeubiger
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Schriftrichtung
from app.module.verbindlichkeiten.schreiben import (
    SCHREIBEN,
    Empfaengerart,
    Feldtyp,
    Schreibenart,
    lies_absender,
    schreibenart,
)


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


class AnschriftEingabe(PostanschriftDaten):
    model_config = ConfigDict(extra="forbid")


class SchreibenEntwurfEingabe(_Eingabe):
    akte_id: uuid.UUID
    nummer: str = Field(
        pattern=r"^V-0[1-6]$",
        description="Das Schreiben: "
        + "; ".join(f"{art.nummer} {art.titel}" for art in SCHREIBEN)
        + ".",
    )
    empfaenger: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "Kennung eines vorgeschlagenen Empfängers aus empfaenger_vorschlaege der Antwort;"
            " ohne Angabe der vorausgewählte."
        ),
    )
    empfaenger_anschrift: AnschriftEingabe | None = Field(
        default=None, description="Eine eigene Anschrift statt eines vorgeschlagenen Empfängers."
    )
    felder: dict[str, str | bool] = Field(
        default_factory=dict[str, str | bool],
        max_length=20,
        description=(
            "Angaben zum Schreiben nach seinen Feldern; sie ersetzen die vorbelegten Werte."
            " Beträge als Text mit Punkt (50.00), Daten als JJJJ-MM-TT."
        ),
    )
    zeichen: str | None = Field(
        default=None,
        max_length=300,
        description=(
            "„Ihr Zeichen“, nur in Schreiben an den Gläubiger; leer heißt keines. Ohne Angabe"
            " das Aktenzeichen des gewählten Empfängers."
        ),
    )
    absender: AnschriftEingabe | None = Field(
        default=None, description="Ohne Angabe der Absender, den sich die Person gemerkt hat."
    )
    bestaetigt: bool = Field(
        default=False,
        description=(
            "Nur setzen, wenn die Person den Hinweis des Schreibens ausdrücklich bestätigt hat;"
            " ihn verlangt V-06."
        ),
    )

    @model_validator(mode="after")
    def _ein_empfaenger(self) -> Self:
        if self.empfaenger is not None and self.empfaenger_anschrift is not None:
            msg = "Höchstens eines von empfaenger und empfaenger_anschrift angeben."
            raise ValueError(msg)
        return self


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


def _empfaenger(
    eingabe: SchreibenEntwurfEingabe, vorschlaege: Sequence[EmpfaengervorschlagAusgabe]
) -> tuple[PostanschriftDaten, EmpfaengervorschlagAusgabe | None]:
    """Empfänger wie in der Oberfläche: eigene Anschrift, gewählter oder vorausgewählter."""
    if eingabe.empfaenger_anschrift is not None:
        return eingabe.empfaenger_anschrift, None
    if eingabe.empfaenger is not None:
        vorschlag = next((v for v in vorschlaege if v.kennung == eingabe.empfaenger), None)
        if vorschlag is None:
            kennungen = ", ".join(v.kennung for v in vorschlaege)
            msg = f"Unbekannter Empfänger; vorgeschlagen sind: {kennungen}."
            raise EingabeAbgelehntError(msg)
    else:
        vorschlag = next((v for v in vorschlaege if v.vorausgewaehlt), None)
        if vorschlag is None:
            msg = "Kein Empfänger vorausgewählt; empfaenger oder empfaenger_anschrift angeben."
            raise EingabeAbgelehntError(msg)
    return vorschlag.anschrift, vorschlag


def _zeichen(
    art: Schreibenart,
    eingabe: SchreibenEntwurfEingabe,
    vorschlag: EmpfaengervorschlagAusgabe | None,
) -> str:
    """„Ihr Zeichen“ wie in der Oberfläche: nur an den Gläubiger, sonst keines (Kap. 9, E-59)."""
    if art.empfaenger is not Empfaengerart.GLAEUBIGER:
        return ""
    if eingabe.zeichen is not None:
        return eingabe.zeichen.strip()
    return (vorschlag.zeichen if vorschlag is not None else None) or ""


def entwirf_schreiben(
    session: Session, aufruf: Aufruf, eingabe: SchreibenEntwurfEingabe
) -> Ergebnis:
    """Ein Schreiben aus Kap. 9 als Text, wie ``POST /akten/{id}/schreiben/{nummer}`` mit der
    Stufe „lesen“: dasselbe Dokument, ohne Ablage, ohne PDF und ohne Ereignis (E-64).

    Felder, Empfänger und „Ihr Zeichen“ belegt das Werkzeug vor wie die Oberfläche; Angaben in
    der Eingabe gehen vor. Der Absender ist ohne Angabe der gemerkte (E-47).
    """
    art = schreibenart(eingabe.nummer)
    person = aufruf.person
    with _nicht_gefunden():
        belegung = vorbelegung_der_akte(session, person, aufruf.stammdaten, eingabe.akte_id, art)
    gelesen = [Gelesen("akte", eingabe.akte_id)]
    absender = eingabe.absender
    if absender is None:
        gemerkt = lies_absender(
            session, benutzer_id=person.benutzer_id, dek=aufruf.schluesselbund.dek
        )
        if gemerkt is None:
            msg = "Kein Absender gemerkt; absender angeben."
            raise EingabeAbgelehntError(msg)
        absender = PostanschriftDaten.von(gemerkt)
        gelesen.append(Gelesen("absender", person.benutzer_id))
    empfaenger, vorschlag = _empfaenger(eingabe, belegung.empfaenger)
    felder: dict[str, str | bool] = {
        f.name: belegung.felder.get(f.name, False if f.typ is Feldtyp.JA_NEIN else "")
        for f in art.felder
    }
    felder.update(eingabe.felder)
    try:
        with _nicht_gefunden():
            dokument = schreiben_als_word(
                session,
                person,
                eingabe.akte_id,
                art,
                SchreibenEingabe(
                    absender=absender,
                    empfaenger=empfaenger,
                    felder=felder,
                    bestaetigt=eingabe.bestaetigt,
                    zeichen=_zeichen(art, eingabe, vorschlag),
                ),
            )
    except EingabeUngueltigError as fehler:
        msg = str(fehler)
        if art.bestaetigung is not None and not eingabe.bestaetigt:
            msg = f"{msg} Hinweis: {art.bestaetigung}"
        raise EingabeAbgelehntError(msg) from None
    return Ergebnis(
        daten={
            "akte_id": str(eingabe.akte_id),
            "nummer": art.nummer,
            "titel": art.titel,
            "grundlage": art.grundlage,
            "empfaenger": None if vorschlag is None else vorschlag.kennung,
            "empfaenger_vorschlaege": [_json(v) for v in belegung.empfaenger],
            "felder": [
                {
                    "name": f.name,
                    "beschriftung": f.beschriftung,
                    "typ": f.typ.value,
                    "pflicht": f.pflicht,
                    "wert": felder.get(f.name),
                }
                for f in art.felder
            ],
            "bestaetigung": art.bestaetigung,
            "text": text_aus_word(dokument),
        },
        gelesen=gelesen,
    )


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


_ABSENDER: Final = {
    "name": "Erika Beispiel",
    "zeilen": ["Musterweg 1"],
    "plz": "12345",
    "ort": "Beispielstadt",
}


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

SCHREIBEN_ENTWERFEN = Werkzeug(
    name="schreiben_entwerfen",
    beschreibung=(
        "Entwurf eines Schreibens zu einer Akte als Text, nur zum Lesen: wird weder abgelegt"
        " noch versendet und ändert nichts. Empfänger, Felder und „Ihr Zeichen“ sind vorbelegt"
        " wie in der Oberfläche; die Antwort nennt die Felder und die vorgeschlagenen Empfänger."
    ),
    eingabe=SchreibenEntwurfEingabe,
    ausfuehren=entwirf_schreiben,
    beispiele=_mit_akte(
        {"nummer": "V-01", "absender": _ABSENDER},
        {
            "nummer": "V-02",
            "absender": _ABSENDER,
            "felder": {"rate": "50.00", "beginn": "2027-01-01"},
            "empfaenger": "glaeubiger",
        },
    ),
)

for _werkzeug in (
    AKTEN,
    AKTE,
    BERECHNUNG,
    CHRONIK,
    GLAEUBIGER,
    WIEDERVORLAGEN,
    SCHREIBEN_ENTWERFEN,
):
    REGISTER.melde_an(_werkzeug)
