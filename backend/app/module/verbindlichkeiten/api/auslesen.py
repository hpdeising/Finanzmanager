# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schreiben mit dem Sprachmodell des Chats auslesen und prüfen (Fachkonzept 11.1, E-67; M9e).

Ablauf: Vorschau (nur auf dem eigenen Rechner), Freigabe eines Dokuments für genau einen Aufruf,
Prüfansicht, Übernahme der gewählten Werte. Die Freigabe nennt Anbieter, Adresse und Modell so, wie
sie angezeigt wurden, dazu ob der Text oder die ganze Datei hinausgeht; weicht etwas ab, wird nichts
gesendet.

Auslesen und übernehmen darf, wer die Akte bearbeiten darf; auslesen zudem nur, wer sie mit einem
Sprachmodell besprechen darf (E-66). Ein Ergebnis sieht nur, wer es ausgelesen hat.

Übernommen wird mit denselben Eingaben und Funktionen wie beim Erfassen, alles in einer
Transaktion (S5): Scheitert ein Eintrag, entsteht keiner, und das Ergebnis bleibt zur Prüfung.
"""

import asyncio
import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Final, Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, RootModel
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.kern.dokumente import DokumentBeschaedigtError, DokumentUnbekanntError
from app.kern.dokumente.pdftext import PdfNichtLesbarError
from app.kern.mcp.ausfuehrung import ABGRENZUNG
from app.kern.sicherheit import (
    ChatEinrichtung,
    Person,
    Schluesselbund,
    schluesselbund_des_benutzers,
)
from app.kern.sprachmodell import PDF_ANBIETER, Anbieter, AnbieterError
from app.kern.stammdaten import StammdatenError
from app.kern.web import AngemeldetAbh, DokumentAblage, PersonAbh, Sitzung, StammdatenAbh
from app.kern.web.abhaengigkeiten import Angemeldet
from app.kern.web.chat import KEIN_MODELL, AusgangAbh, ZielAbh
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.akten import (
    Akteninhalt,
    AkteUnbekanntError,
    KeinRechtError,
    lade_akte,
    lege_zinsregel_an,
    lies_aktendokument,
    pruefe_recht,
    vertreter_sichtbar,
    wiedervorlagen_der_akte,
)
from app.module.verbindlichkeiten.api import umwandlung
from app.module.verbindlichkeiten.api.chat import (
    LAEUFT_NOCH,
    LAUFENDE,
    NICHT_ERLAUBT,
    Datenstrom,
    sprachmodell_erlaubt,
)
from app.module.verbindlichkeiten.api.routen import (
    fachfehler,
    neue_wiedervorlage_der_akte,
    neue_zahlung,
    neuer_bestandteil,
    neues_aktenzeichen,
)
from app.module.verbindlichkeiten.api.schemas import (
    AktenzeichenEingabe,
    Angelegt,
    BestandteilEingabe,
    Betragstext,
    Dezimaltext,
    WiedervorlageEingabe,
    ZahlungEingabe,
    ZinsregelSchema,
)
from app.module.verbindlichkeiten.auslesen import ablage as ergebnisse
from app.module.verbindlichkeiten.auslesen.abgleich import (
    Aktenstand,
    Eintragsart,
    Gruppe,
    Neu,
    NeueRegel,
    NeuerPosten,
    NeueZahlung,
    Pruefwert,
    Stand,
    folgen,
    gleiche_ab,
    pruefe_summe,
)
from app.module.verbindlichkeiten.auslesen.antwort import Beleg
from app.module.verbindlichkeiten.auslesen.eingang import Weise, bereite_vor, pruefe_anbieter
from app.module.verbindlichkeiten.auslesen.lauf import Auslesungslauf
from app.module.verbindlichkeiten.chat.ablauf import EINRICHTUNG_GEAENDERT, Zugriff
from app.module.verbindlichkeiten.db import Akte, AkteDokument, Vertreter
from app.module.verbindlichkeiten.domain import (
    Bestandteilart,
    Stelle,
    Wiedervorlagekategorie,
    Zinsregeltyp,
)
from app.rechenwerk.berechnung import berechne

router = APIRouter(
    prefix="/api/verbindlichkeiten/akten/{akte_id}", tags=["verbindlichkeiten", "auslesen"]
)

ERGEBNIS_NICHT_LESBAR: Final = (
    "Das Ergebnis lässt sich nicht lesen. Verwirf es und lies das Dokument noch einmal aus."
)

NICHT_BESTAETIGT: Final = "Bestätige, dass der Eintrag zusätzlich entstehen soll."


class AuslesenVorschau(BaseModel):
    """Was vor der Freigabe dort steht (E-67). Bis dahin verlässt nichts den Rechner."""

    dateiname: str
    seiten: int | None = Field(description="Null, wenn sich das Dokument nicht lesen lässt.")
    weise: Weise | None = Field(
        description="text: nur der Text der Seiten geht hinaus; pdf und bild: die ganze Datei."
    )
    ohne_text: list[int] = Field(description="Seiten ohne Text; sie werden nicht ausgelesen.")
    zeichen: int | None = Field(description="Umfang des Textes, der hinausgeht; sonst null.")
    texte: list[str] = Field(description="Ausgelesener Text je Seite; leer ohne Textebene.")
    ganze_datei: bool = Field(
        description="Ob sich statt des Textes auch die ganze Datei senden lässt."
    )
    anbieter: Anbieter | None
    adresse: str | None
    modell: str | None
    hindernis: str | None = Field(description="Warum sich das Dokument nicht auslesen lässt.")
    einrichten: bool = Field(description="Der Chat ist nicht eingerichtet oder ohne Modell.")
    abgrenzung: str


class AuslesenFreigabe(BaseModel):
    """Freigabe für genau einen Aufruf, mit den Angaben aus der Vorschau."""

    model_config = ConfigDict(extra="forbid")

    anbieter: Anbieter
    adresse: str
    modell: str
    weise: Weise = Field(description="Was hinausgeht, wie es bei der Freigabe dort stand.")


class AuslesenBeginn(BaseModel):
    """Erstes Ereignis: Das Dokument wird vorbereitet."""

    art: Literal["beginn"]


class AuslesenGesendet(BaseModel):
    """Das Dokument geht jetzt an den Anbieter."""

    art: Literal["gesendet"]


class AuslesenEnde(BaseModel):
    """Letztes Ereignis; ``auslesung_id`` ist null, wenn es kein Ergebnis gibt."""

    art: Literal["ende"]
    auslesung_id: uuid.UUID | None
    meldung: str | None


class AuslesenEreignis(
    RootModel[
        Annotated[
            AuslesenBeginn | AuslesenGesendet | AuslesenEnde,
            Field(discriminator="art"),
        ]
    ]
):
    """Ein Ereignis des Datenstroms, je eine Zeile ``data:``."""


class OffeneAuslesung(BaseModel):
    id: uuid.UUID
    dokument_id: uuid.UUID
    angelegt_am: datetime


class AuslesenVorbelegung(BaseModel):
    """Womit das Formular beginnt; null heißt, die Person ergänzt es."""

    model_config = ConfigDict(from_attributes=True)

    art: Eintragsart
    kennung: str | None
    bestandteilart: Bestandteilart | None
    betrag: Betragstext | None
    tag: date | None
    zinsregeltyp: Zinsregeltyp | None
    satz: Dezimaltext | None
    ab: date | None
    bis: date | None
    stelle: Stelle | None
    aktenzeichen: str | None
    kategorie: Wiedervorlagekategorie | None
    betreff: str | None
    notiz: str | None


class PruefwertAusgabe(BaseModel):
    """Ein gefundener Wert neben dem, was die Akte dazu enthält."""

    model_config = ConfigDict(from_attributes=True)

    gruppe: Gruppe
    wert: str
    zusatz: str | None
    seite: int
    fundstelle: str
    beleg: Beleg
    stand: Stand
    in_akte: list[str]
    vorbelegung: AuslesenVorbelegung | None = Field(
        description="Null, wenn sich dieser Wert nicht übernehmen lässt."
    )
    berichtigen: str | None = Field(
        description="Kennung des einen Bestandteils, von dem der Betrag abweicht."
    )


class SummeAusgabe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    teile: Betragstext
    zahlungen: Betragstext
    genannt: Betragstext
    differenz: Betragstext
    stimmt: bool


class Pruefansicht(BaseModel):
    id: uuid.UUID
    dokument_id: uuid.UUID
    angelegt_am: datetime
    summe: SummeAusgabe | None = Field(
        description="Null, wenn das Schreiben keine Gesamtsumme oder keine Teile nennt."
    )
    werte: list[PruefwertAusgabe]
    bestandteile: list[str] = Field(description="Vorhandene Bestandteile für eine Zinsregel.")


class _Eintrag(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Zusaetzlich(_Eintrag):
    """Eintrag, der zu etwas Vorhandenem hinzukommen kann."""

    zusaetzlich: bool = Field(
        default=False,
        description="Bestätigt, dass der Eintrag zusätzlich zu dem Vorhandenen entsteht, das der"
        " Hinweis dazu nennt. Übernehmen berichtigt nichts.",
    )


class BestandteilEintrag(_Zusaetzlich):
    art: Literal["bestandteil"]
    inhalt: BestandteilEingabe


class ZinsregelAnBestandteil(_Eintrag):
    bestandteil: str = Field(description="Kennung eines vorhandenen oder hier neuen Bestandteils.")
    regel: ZinsregelSchema


class ZinsregelEintrag(_Zusaetzlich):
    art: Literal["zinsregel"]
    inhalt: ZinsregelAnBestandteil


class AktenzeichenEintrag(_Eintrag):
    art: Literal["aktenzeichen"]
    inhalt: AktenzeichenEingabe


class ZahlungEintrag(_Zusaetzlich):
    art: Literal["zahlung"]
    inhalt: ZahlungEingabe


class WiedervorlageEintrag(_Eintrag):
    art: Literal["wiedervorlage"]
    inhalt: WiedervorlageEingabe


class DatumSchreiben(_Eintrag):
    tag: date


class DatumEintrag(_Eintrag):
    art: Literal["datum_schreiben"]
    inhalt: DatumSchreiben


Eintrag = Annotated[
    BestandteilEintrag
    | ZinsregelEintrag
    | AktenzeichenEintrag
    | ZahlungEintrag
    | WiedervorlageEintrag
    | DatumEintrag,
    Field(discriminator="art"),
]


class UebernahmeEingabe(BaseModel):
    """Die gewählten Werte, so wie die Person sie bestätigt hat."""

    model_config = ConfigDict(extra="forbid")

    eintraege: list[Eintrag] = Field(min_length=1, max_length=500)


class Folgen(BaseModel):
    """Was die Übernahme zusätzlich zu Vorhandenem anlegen würde."""

    hinweise: list[str | None] = Field(
        description="Je Eintrag in derselben Reihenfolge; null, wenn nichts zu bestätigen ist."
    )


class Uebernommen(BaseModel):
    anzahl: int


@contextmanager
def _fehler() -> Generator[None]:
    try:
        yield
    except (
        AkteUnbekanntError,
        DokumentUnbekanntError,
        ergebnisse.AuslesungUnbekanntError,
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from None
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from None
    except DokumentBeschaedigtError as fehler:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(fehler)) from None


def _bund(session: Session, anmeldung: Angemeldet) -> Schluesselbund:
    return schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)


@router.get("/dokumente/{dokument_id}/auslesen")
def vorschau(
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    dateien: DokumentAblage,
    antwort: Response,
) -> AuslesenVorschau:
    """Dokument und Ziel vor der Freigabe; liest das PDF nur auf dem eigenen Rechner."""
    antwort.headers["Cache-Control"] = "no-store"
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        dokument, daten = lies_aktendokument(
            session,
            dateien,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            dek=anmeldung.dek,
            dokument_id=dokument_id,
        )
    einrichtung = session.get(ChatEinrichtung, person.benutzer_id)
    ergebnis = AuslesenVorschau(
        dateiname=dokument.dateiname,
        seiten=None,
        weise=None,
        ohne_text=[],
        zeichen=None,
        texte=[],
        ganze_datei=False,
        anbieter=None,
        adresse=None,
        modell=None,
        hindernis=None,
        einrichten=einrichtung is None or einrichtung.modell is None,
        abgrenzung=ABGRENZUNG,
    )
    if not sprachmodell_erlaubt(session, person, akte_id):
        return ergebnis.model_copy(update={"hindernis": NICHT_ERLAUBT})
    try:
        eingang = bereite_vor(dokument, daten)
    except PdfNichtLesbarError as fehler:
        return ergebnis.model_copy(update={"hindernis": str(fehler)})
    angaben: dict[str, object] = {
        "seiten": eingang.seiten,
        "weise": eingang.weise,
        "ohne_text": list(eingang.ohne_text),
        "zeichen": eingang.zeichen if eingang.weise == "text" else None,
        "texte": list(eingang.texte),
    }
    if einrichtung is not None:
        angaben |= {
            "anbieter": einrichtung.anbieter,
            "adresse": einrichtung.adresse,
            "modell": einrichtung.modell,
            "ganze_datei": eingang.weise == "text" and einrichtung.anbieter in PDF_ANBIETER,
        }
    ergebnis = AuslesenVorschau.model_validate(ergebnis.model_dump() | angaben)
    if ergebnis.anbieter is not None:
        try:
            pruefe_anbieter(eingang, ergebnis.anbieter)
        except AnbieterError as fehler:
            return ergebnis.model_copy(update={"hindernis": str(fehler)})
    return ergebnis


def _pruefe_freigabe(
    fabrik: sessionmaker[Session], person: Person, akte_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    with fabrik() as session, session.begin(), _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        if session.get(AkteDokument, (akte_id, dokument_id)) is None:
            raise DokumentUnbekanntError(str(dokument_id))
        if not sprachmodell_erlaubt(session, person, akte_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, NICHT_ERLAUBT)


@router.post(
    "/dokumente/{dokument_id}/auslesen",
    status_code=status.HTTP_200_OK,
    response_class=Datenstrom,
    responses={status.HTTP_200_OK: {"model": AuslesenEreignis}},
)
async def lies_aus(
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    freigabe: AuslesenFreigabe,
    request: Request,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ziel: ZielAbh,
    ausgang: AusgangAbh,
    dateien: DokumentAblage,
    stammdaten: StammdatenAbh,
) -> Datenstrom:
    """Ein freigegebenes Dokument senden; der Datenstrom meldet Senden und Ende.

    Schließt der Browser die Verbindung, endet auch die Anfrage beim Anbieter, und es entsteht
    kein Ergebnis. Je Person läuft höchstens eine Antwort, zusammen mit dem Chat.
    """
    if not ziel.modell:
        raise HTTPException(status.HTTP_409_CONFLICT, KEIN_MODELL)
    if (freigabe.anbieter, freigabe.adresse, freigabe.modell) != (
        ziel.anbieter,
        ziel.adresse,
        ziel.modell,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, EINRICHTUNG_GEAENDERT)
    fabrik: sessionmaker[Session] = request.app.state.sitzungen
    benutzer_id = person.benutzer_id
    await asyncio.to_thread(_pruefe_freigabe, fabrik, person, akte_id, dokument_id)
    try:
        await LAUFENDE.beginne(benutzer_id)
    except TimeoutError:
        raise HTTPException(status.HTTP_409_CONFLICT, LAEUFT_NOCH) from None
    lauf = Auslesungslauf(
        zugriff=Zugriff(
            fabrik=fabrik,
            stammdaten=stammdaten,
            benutzer_id=benutzer_id,
            akte_id=akte_id,
            ziel=ziel,
            token=anmeldung.token,
        ),
        ausgang=ausgang,
        dateien=dateien,
        dokument_id=dokument_id,
        weise=freigabe.weise,
    )
    return Datenstrom(lauf, {"art": "beginn"}, lambda: LAUFENDE.beende(benutzer_id))


# --- Prüfen -------------------------------------------------------------------------------------


@router.get("/auslesungen")
def liste_auslesungen(
    akte_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> list[OffeneAuslesung]:
    """Eigene Ergebnisse zur Akte, deren Prüfung noch offen ist."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "lesen")
    return [
        OffeneAuslesung(id=z.id, dokument_id=z.dokument_id, angelegt_am=z.angelegt_am)
        for z in ergebnisse.offene(session, person, akte_id)
    ]


def _aktenstand(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    inhalt: Akteninhalt,
    gespeichert: ergebnisse.Gespeichert,
    stammdaten: StammdatenAbh,
) -> Aktenstand:
    ergebnis = gespeichert.ergebnis
    datum = None if ergebnis is None else ergebnis.auslesung.datum
    akte_id = inhalt.kopf.id
    restschuld = None
    if datum is not None:
        try:
            restschuld = berechne(
                inhalt.parameter,
                inhalt.bestandteile,
                inhalt.zahlungen,
                datum.tag,
                stammdaten.basiszinsreihe,
                inhalt.erlasse,
            ).gesamt
        except StammdatenError:
            restschuld = None  # Ohne Basiszinssatz für den Tag gibt es keinen Vergleichswert.
    zuordnung = session.get_one(AkteDokument, (akte_id, gespeichert.dokument_id))
    return Aktenstand(
        glaeubiger=inhalt.kopf.glaeubiger_name,
        vertreter=session.scalars(select(Vertreter.name).where(vertreter_sichtbar(person))).all(),
        aktenzeichen=[z.aktenzeichen for z in inhalt.kopf.aktenzeichen],
        datum_schreiben=zuordnung.datum_schreiben,
        bestandteile=inhalt.bestandteile,
        vergeben=[b.kennung for b, _ in (*inhalt.aufgeteilt, *inhalt.storniert)],
        zahlungen=inhalt.zahlungen,
        wiedervorlagen=[
            w.wiedervorlage.faellig_am
            for w in wiedervorlagen_der_akte(
                session, haushalt_id=person.haushalt_id, akte_id=akte_id, bund=bund
            )
        ],
        restschuld=restschuld,
    )


def _wert(wert: Pruefwert) -> PruefwertAusgabe:
    return PruefwertAusgabe.model_validate(wert)


@router.get("/auslesungen/{auslesung_id}")
def pruefansicht(
    akte_id: uuid.UUID,
    auslesung_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    stammdaten: StammdatenAbh,
    antwort: Response,
) -> Pruefansicht:
    """Gefundene Werte neben den heutigen Werten der Akte; ändert nichts."""
    antwort.headers["Cache-Control"] = "no-store"
    bund = _bund(session, anmeldung)
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        gespeichert = ergebnisse.lies(session, person, bund, akte_id, auslesung_id)
        inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    if gespeichert.ergebnis is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, ERGEBNIS_NICHT_LESBAR)
    stand = _aktenstand(session, person, bund, inhalt, gespeichert, stammdaten)
    summe = pruefe_summe(gespeichert.ergebnis.auslesung)
    return Pruefansicht(
        id=gespeichert.id,
        dokument_id=gespeichert.dokument_id,
        angelegt_am=gespeichert.angelegt_am,
        summe=None if summe is None else SummeAusgabe.model_validate(summe),
        werte=[_wert(w) for w in gleiche_ab(gespeichert.ergebnis, stand)],
        bestandteile=[b.kennung for b in inhalt.bestandteile],
    )


def _name(eintrag: Eintrag) -> str:
    """Womit eine Meldung den Eintrag nennt."""
    match eintrag:
        case BestandteilEintrag(inhalt=i):
            return f"Bestandteil „{i.kennung}“"
        case ZinsregelEintrag(inhalt=i):
            return f"Zinsregel zu „{i.bestandteil}“"
        case AktenzeichenEintrag(inhalt=i):
            return f"Aktenzeichen „{i.aktenzeichen}“"
        case ZahlungEintrag(inhalt=i):
            return f"Zahlung vom {datum_text(i.datum)}"
        case WiedervorlageEintrag(inhalt=i):
            return f"Wiedervorlage am {datum_text(i.faellig_am)}"
        case DatumEintrag():
            return "Datum des Schreibens"


@contextmanager
def _zu(eintrag: Eintrag) -> Generator[None]:
    """Eine Ablehnung nennt den Eintrag, den sie betrifft."""
    try:
        yield
    except HTTPException as fehler:
        raise HTTPException(fehler.status_code, f"{_name(eintrag)}: {fehler.detail}") from fehler


def _neu(eintrag: Eintrag) -> Neu | None:
    match eintrag:
        case BestandteilEintrag(inhalt=i):
            return NeuerPosten(i.art, i.betrag)
        case ZinsregelEintrag(inhalt=i):
            with _zu(eintrag), fachfehler():
                return NeueRegel(i.bestandteil, umwandlung.zinsregel(i.regel))
        case ZahlungEintrag(inhalt=i):
            return NeueZahlung(i.betrag, i.datum)
        case _:
            return None


def _hinweise(
    session: Session, person: Person, akte_id: uuid.UUID, eintraege: Sequence[Eintrag]
) -> list[str | None]:
    """Der Abgleich der gewählten Werte mit der Akte, wie sie jetzt ist."""
    inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    neu = [_neu(e) for e in eintraege]
    texte = iter(folgen(inhalt.bestandteile, inhalt.zahlungen, [n for n in neu if n is not None]))
    return [None if n is None else next(texte) for n in neu]


def _erfasse(
    session: Session,
    person: Person,
    anmeldung: Angemeldet,
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    eintrag: Eintrag,
) -> Angelegt | None:
    """Dieselbe Funktion wie die Route des Erfassens."""
    match eintrag:
        case BestandteilEintrag(inhalt=i):
            return neuer_bestandteil(akte_id, i, session, person)
        case ZinsregelEintrag(inhalt=i):
            with fachfehler():
                pruefe_recht(session, person, akte_id, "bearbeiten")
                return Angelegt(
                    id=lege_zinsregel_an(
                        session,
                        akte_id=akte_id,
                        kennung=i.bestandteil,
                        regel=umwandlung.zinsregel(i.regel),
                    )
                )
        case AktenzeichenEintrag(inhalt=i):
            return neues_aktenzeichen(akte_id, i, session, person)
        case ZahlungEintrag(inhalt=i):
            return neue_zahlung(akte_id, i, session, person)
        case WiedervorlageEintrag(inhalt=i):
            return neue_wiedervorlage_der_akte(akte_id, i, session, person, anmeldung)
        case DatumEintrag(inhalt=i):
            # Nur dieses Feld; Bezeichnung und Versand des Schriftstücks bleiben (E-60).
            zeile = session.get_one(AkteDokument, (akte_id, dokument_id), with_for_update=True)
            zeile.datum_schreiben = i.tag
            session.flush()
            return None


@router.post("/auslesungen/{auslesung_id}/folgen")
def folgen_der_uebernahme(
    akte_id: uuid.UUID,
    auslesung_id: uuid.UUID,
    eingabe: UebernahmeEingabe,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> Folgen:
    """Was in der Akte schon steht und mit dieser Auswahl zusammenkäme; ändert nichts."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        ergebnisse.lies(session, person, _bund(session, anmeldung), akte_id, auslesung_id)
        return Folgen(hinweise=_hinweise(session, person, akte_id, eingabe.eintraege))


@router.post("/auslesungen/{auslesung_id}/uebernehmen", status_code=status.HTTP_201_CREATED)
def uebernimm(
    akte_id: uuid.UUID,
    auslesung_id: uuid.UUID,
    eingabe: UebernahmeEingabe,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> Uebernommen:
    """Gewählte Werte eintragen und die Prüfung abschließen; alles oder nichts.

    Bestandteile entstehen zuerst, damit eine Zinsregel sie nennen kann. Was zu etwas Vorhandenem
    hinzukäme, entsteht nur mit ausdrücklicher Bestätigung (``zusaetzlich``).
    """
    with _fehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        # Zwei Übernahmen in dieselbe Akte laufen nacheinander: Die zweite sieht die Einträge der
        # ersten im Abgleich.
        session.get_one(Akte, akte_id, with_for_update=True)
        gespeichert = ergebnisse.lies(
            session, person, _bund(session, anmeldung), akte_id, auslesung_id, sperren=True
        )
        hinweise = _hinweise(session, person, akte_id, eingabe.eintraege)
    for eintrag, hinweis in zip(eingabe.eintraege, hinweise, strict=True):
        if hinweis is not None and not (isinstance(eintrag, _Zusaetzlich) and eintrag.zusaetzlich):
            with _zu(eintrag):
                raise HTTPException(status.HTTP_409_CONFLICT, f"{hinweis} {NICHT_BESTAETIGT}")
    eintraege = sorted(eingabe.eintraege, key=lambda e: e.art != "bestandteil")
    for eintrag in eintraege:
        with _zu(eintrag):
            _erfasse(session, person, anmeldung, akte_id, gespeichert.dokument_id, eintrag)
    ergebnisse.loesche(session, gespeichert.id)
    return Uebernommen(anzahl=len(eintraege))


@router.delete("/auslesungen/{auslesung_id}", status_code=status.HTTP_204_NO_CONTENT)
def verwirf(
    akte_id: uuid.UUID,
    auslesung_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> None:
    """Ergebnis verwerfen; an der Akte ändert sich nichts."""
    with _fehler():
        pruefe_recht(session, person, akte_id, "lesen")
        gespeichert = ergebnisse.lies(
            session, person, _bund(session, anmeldung), akte_id, auslesung_id
        )
    ergebnisse.loesche(session, gespeichert.id)
