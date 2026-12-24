# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Verbindlichkeiten unter ``/api/verbindlichkeiten``.

Die Routen speichern über das Paket ``akten`` und berechnen bei jeder Abfrage neu (E-21):
Zinsen und Anrechnung, Fristen, Verjährung und Status. Gespeichert wird davon nichts.
"""

import uuid
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from datetime import date, time
from typing import Annotated, Final, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.import_ import (
    LaufAbgeschlossenError,
    LaufUnbekanntError,
    ZeileNichtBuchbarError,
    ZeileUnbekanntError,
    sichtbare_zeile,
    sichtbarer_lauf,
)
from app.kern.ledger import EingabeUngueltigError as LedgerEingabeError
from app.kern.ledger import KontoBelegtError, StornoNichtMoeglichError
from app.kern.sicherheit import Person, Schluesselbund, schluesselbund_des_benutzers
from app.kern.stammdaten import StammdatenError
from app.kern.web import (
    AngemeldetAbh,
    OptionaleAblage,
    PersonAbh,
    Sitzung,
    Stammdaten,
    StammdatenAbh,
)
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    AblageFehltError,
    AkteGesperrtError,
    AkteHatBuchungenError,
    Akteninhalt,
    Aktentexte,
    Aktenzeichen,
    AktenzeichenUnbekanntError,
    AkteUnbekanntError,
    EreignisUnbekanntError,
    FestschreibungNichtMoeglichError,
    FreigabeUngueltigError,
    Glaeubigerangaben,
    GlaeubigerUnbekanntError,
    IrrtuemlichNichtMoeglichError,
    KeinRechtError,
    Stufe,
    TitelUnbekanntError,
    TitelVerwendetError,
    Vertreterangaben,
    VertreterUnbekanntError,
    Wiedervorlagedaten,
    WiedervorlageUnbekanntError,
    aendere_glaeubiger,
    aendere_schriftverkehr,
    aendere_schriftverkehr_am_glaeubiger,
    aendere_titel,
    aendere_vertreter,
    aendere_wiedervorlage_am_glaeubiger,
    aendere_wiedervorlage_der_akte,
    akten,
    akten_entfernter,
    anzahl_dokumente,
    berichtige_bestandteil,
    eintraege_am_glaeubiger,
    entziehe,
    erfasse_ereignis,
    erfasse_schriftverkehr,
    erfasse_schriftverkehr_am_glaeubiger,
    erfasse_zahlung,
    erlaube_sprachmodell,
    fehlende_angaben,
    festschreibe,
    festschreibungen,
    freigaben,
    gib_frei,
    glaeubiger_sichtbar,
    irrtuemlich,
    lade_akte,
    lege_akte_an,
    lege_aktenzeichen_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
    lege_titel_an,
    lege_vertreter_an,
    lege_wiedervorlage_am_glaeubiger_an,
    lege_wiedervorlage_an_der_akte_an,
    lies_aktentexte,
    lies_glaeubiger,
    lies_vertreter,
    loesche_akte,
    loesche_aktenzeichen,
    loesche_ereignis,
    loesche_schriftverkehr_am_glaeubiger,
    loesche_titel,
    loesche_wiedervorlage_am_glaeubiger,
    loesche_wiedervorlage_der_akte,
    loeschung,
    markiere_vollstaendig,
    offene_der_akte,
    pruefe_glaeubiger,
    pruefe_recht,
    pruefe_vertreter,
    schliesse_irrtuemlich,
    schreibe_aktentexte,
    setze_oeffentlich_rechtlich,
    storniere_bestandteil,
    storniere_zahlung,
    stufen,
    teile_nebenforderung_auf,
    texte_der_akte,
    uebertrage,
    uebertrage_akten_entfernter,
    vertreter_sichtbar,
    von_der_datenbank_gesperrt,
    wiedervorlagen_am_glaeubiger,
    wiedervorlagen_der_akte,
)
from app.module.verbindlichkeiten.akten.irrtuemlich import GESPERRT
from app.module.verbindlichkeiten.api import umwandlung
from app.module.verbindlichkeiten.api.schemas import (
    AbschnittAusgabe,
    AkteDetail,
    AkteEingabe,
    AktenEntfernterAusgabe,
    Aktenkopf,
    AktentexteAusgabe,
    AktentexteEingabe,
    AktenzeichenAusgabe,
    AktenzeichenEingabe,
    AktenZeile,
    AkteSeite,
    Angelegt,
    AufgabeAusgabe,
    AufteilungEingabe,
    Berechnung,
    Bestaetigt,
    BestaetigungEingabe,
    BestandteilAusgabe,
    BestandteilBerichtigung,
    BestandteilEingabe,
    BestandteilStorno,
    BestreitenAusgabe,
    ChronikAbfrage,
    ChronikEintrag,
    EreignisAusgabe,
    EreignisEingabe,
    FehlendeAngabeAusgabe,
    FestschreibungAusgabe,
    FestschreibungEingabe,
    FestschreibungsbetragAusgabe,
    FestschreibungsbuchungAusgabe,
    FreigabeAusgabe,
    FreigabeEingabe,
    FristAusgabe,
    GlaeubigerAenderung,
    GlaeubigerAusgabe,
    GlaeubigerDetail,
    GlaeubigerEingabe,
    IrrtuemlichAusgabe,
    KopfVerjaehrung,
    KopfWiedervorlagen,
    LoeschungAusgabe,
    OeffentlichRechtlichEingabe,
    Parameter,
    SchriftverkehrEingabe,
    SprachmodellErlaubnisEingabe,
    StatusAusgabe,
    TitelAusgabe,
    TitelEingabe,
    TrefferAusgabe,
    UebertragungEingabe,
    UebertragungEntfernterAusgabe,
    UebertragungEntfernterEingabe,
    VergleichAusgabe,
    VergleichsangebotAusgabe,
    VerjaehrungAusgabe,
    VertreterAenderung,
    VertreterAusgabe,
    VertreterDetail,
    VertreterEingabe,
    VorschlagAusgabe,
    WiedervorlageAusgabe,
    WiedervorlageEingabe,
    ZahlungEingabe,
    ZinsregelSchema,
)
from app.module.verbindlichkeiten.dashboard import ampel_aus_warnstufen
from app.module.verbindlichkeiten.db import Glaeubiger, Vertreter
from app.module.verbindlichkeiten.domain import (
    HINWEIS_OEFFENTLICH_RECHTLICH,
    Bestreitensumfang,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Nachweis,
    Vertreterart,
    Wiedervorlagestand,
    Zahlung,
    fristen_berechnen,
    passt_zur_suche,
    stand_der_wiedervorlage,
    vertreter_am,
)
from app.module.verbindlichkeiten.fristen import fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import (
    Merkmal,
    Statusergebnis,
    erlass_vorschlagen,
    irrtuemlich_am,
    laufendes_bestreiten,
    offenes_vergleichsangebot,
    ruht_am,
    stand_uebernommen,
    status_berechnen,
    status_irrtuemlich,
    vereinbarter_vergleich,
)
from app.module.verbindlichkeiten.zuordnung import Zuordnung, bestaetige, vorschlaege
from app.rechenwerk.berechnung import Ergebnis, berechne
from app.rechenwerk.verjaehrung import (
    PFLICHTHINWEIS,
    Verjaehrung,
    verjaehrung_berechnen,
)

OHNE_BUNDESLAND: Final = (
    "Bundesland des Haushalts fehlt: ohne Feiertage keine Fristen und keine Verjährung."
)

router = APIRouter(prefix="/api/verbindlichkeiten", tags=["verbindlichkeiten"])

Stichtag = Annotated[date | None, Query(description="Stichtag; ohne Angabe heute")]


@contextmanager
def fachfehler() -> Generator[None]:
    """Fachliche Fehler in HTTP-Antworten übersetzen; die Meldungen nennen keine Personendaten."""
    try:
        yield
    except (
        AkteUnbekanntError,
        AktenzeichenUnbekanntError,
        EreignisUnbekanntError,
        GlaeubigerUnbekanntError,
        LaufUnbekanntError,
        TitelUnbekanntError,
        VertreterUnbekanntError,
        WiedervorlageUnbekanntError,
        ZeileUnbekanntError,
    ) as fehler:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from fehler
    except (
        AkteGesperrtError,
        AkteHatBuchungenError,
        FestschreibungNichtMoeglichError,
        IrrtuemlichNichtMoeglichError,
        StornoNichtMoeglichError,
        KontoBelegtError,
        TitelVerwendetError,
        LaufAbgeschlossenError,
        ZeileNichtBuchbarError,
    ) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from fehler
    except KeinRechtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from fehler
    except (EingabeUngueltigError, LedgerEingabeError, FreigabeUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    except AblageFehltError as fehler:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(fehler)) from fehler
    except DBAPIError as fehler:
        # Eine gleichzeitige Transaktion hat die Akte inzwischen geschlossen (Migration 0013).
        if von_der_datenbank_gesperrt(fehler):
            raise HTTPException(status.HTTP_409_CONFLICT, GESPERRT) from fehler
        raise


# --- Gläubiger ----------------------------------------------------------------------------------


@router.get("/glaeubiger")
def liste_glaeubiger(session: Sitzung, person: PersonAbh) -> list[GlaeubigerAusgabe]:
    """Gläubiger des Haushalts; in ``haushalt_getrennt`` nur die eigenen und die der sichtbaren
    Akten (Kap. 11.1, Rechte)."""
    return glaeubiger_liste(session, person)


def glaeubiger_liste(session: Session, person: Person) -> list[GlaeubigerAusgabe]:
    """Gläubiger, die die Person sieht, nach Name; für API und Werkzeuge (Kap. 11.1, Rechte)."""
    zeilen = session.scalars(
        select(Glaeubiger).where(glaeubiger_sichtbar(person)).order_by(Glaeubiger.name)
    )
    return [GlaeubigerAusgabe(id=g.id, name=g.name) for g in zeilen]


@router.post("/glaeubiger", status_code=status.HTTP_201_CREATED)
def neuer_glaeubiger(
    eingabe: GlaeubigerEingabe, session: Sitzung, anmeldung: AngemeldetAbh
) -> Angelegt:
    with fachfehler():
        return Angelegt(
            id=lege_glaeubiger_an(
                session,
                haushalt_id=anmeldung.haushalt_id,
                angelegt_von=anmeldung.benutzer_id,
                **eingabe.model_dump(),
            )
        )


@router.get("/glaeubiger/{glaeubiger_id}")
def lies_einen_glaeubiger(
    glaeubiger_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> GlaeubigerDetail:
    """Ein Gläubiger mit entschlüsselter Notiz (Kap. 4.5, 11.1; E-57, E-62).

    Für jeden, der ihn sieht; ``bearbeiten`` sagt, ob er ihn auch ändern darf. Stehen noch
    freie Felder aus der Zeit vor M9b im Klartext, kommen sie vorher in die Notiz. Die Antwort
    landet in keinem Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return glaeubiger_detail(
            session,
            person,
            glaeubiger_id,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def glaeubiger_detail(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> GlaeubigerDetail:
    """Ein Gläubiger, den die Person sieht, mit entschlüsselter Notiz; für API und Werkzeuge.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person ihn nicht sieht.
    """
    bearbeiten = pruefe_glaeubiger(session, person, glaeubiger_id)
    daten = lies_glaeubiger(
        session, haushalt_id=person.haushalt_id, glaeubiger_id=glaeubiger_id, bund=bund
    )
    angaben = daten.angaben
    return GlaeubigerDetail(
        id=daten.id,
        name=angaben.name,
        art=angaben.art,
        anschrift=angaben.anschrift,
        iban=angaben.iban,
        ansprechpartner=angaben.ansprechpartner,
        telefon=angaben.telefon,
        email=angaben.email,
        notiz=angaben.notiz,
        notiz_nicht_lesbar=daten.notiz_nicht_lesbar,
        bearbeiten=bearbeiten,
    )


@router.put("/glaeubiger/{glaeubiger_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_glaeubiger(
    glaeubiger_id: uuid.UUID,
    eingabe: GlaeubigerAenderung,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben eines Gläubigers ersetzen; die Notiz verschlüsselt mit dem DEK (E-57, E-62).

    Ändern darf, wer ihn angelegt hat, und außerhalb von ``haushalt_getrennt`` jeder, solange
    dieser Benutzer aktiv ist; wer ihn nur über eine Akte sieht, bekommt 403.
    """
    with fachfehler():
        pruefe_glaeubiger(session, person, glaeubiger_id, aendern=True)
        aendere_glaeubiger(
            session,
            haushalt_id=person.haushalt_id,
            glaeubiger_id=glaeubiger_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=Glaeubigerangaben(**eingabe.model_dump()),
        )


# --- Schriftverkehr am Gläubiger (Kap. 4.5, 11.1; E-57) -----------------------------------------


@router.post("/glaeubiger/{glaeubiger_id}/schriftverkehr", status_code=status.HTTP_201_CREATED)
def neuer_schriftverkehr_am_glaeubiger(
    glaeubiger_id: uuid.UUID,
    eingabe: SchriftverkehrEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> Angelegt:
    """Schriftverkehr am Gläubiger erfassen, ohne Akte (E-57); für jeden, der den Gläubiger
    sieht. Der Eintrag gehört dem, der ihn anlegt; in ``haushalt_getrennt`` sieht nur er ihn.
    Der Text wird mit dem DEK verschlüsselt (E-62). Er wirkt auf keine Akte."""
    with fachfehler():
        return Angelegt(
            id=erfasse_schriftverkehr_am_glaeubiger(
                session,
                person=person,
                glaeubiger_id=glaeubiger_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                eintrag=umwandlung.schriftverkehr(eingabe),
            )
        )


@router.put(
    "/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_schriftverkehr_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    eingabe: SchriftverkehrEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben eines Schriftverkehrs am Gläubiger ersetzen (E-57); wer ihn sieht, darf
    ihn ändern."""
    with fachfehler():
        aendere_schriftverkehr_am_glaeubiger(
            session,
            person=person,
            glaeubiger_id=glaeubiger_id,
            ereignis_id=ereignis_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            eintrag=umwandlung.schriftverkehr(eingabe),
        )


@router.delete(
    "/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def loesche_schriftverkehr_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID, ereignis_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Schriftverkehr am Gläubiger löschen (E-57); seine Dokumente bleiben am Gläubiger."""
    with fachfehler():
        loesche_schriftverkehr_am_glaeubiger(
            session, person=person, glaeubiger_id=glaeubiger_id, ereignis_id=ereignis_id
        )


@router.post("/glaeubiger/{glaeubiger_id}/chronik")
def chronik_am_glaeubiger(
    glaeubiger_id: uuid.UUID,
    abfrage: ChronikAbfrage,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> list[ChronikEintrag]:
    """Schriftverkehr am Gläubiger nach Datum und Uhrzeit, filterbar nach Richtung, mit Suche
    in Text und Art (E-57); nur die Einträge, die die Person sieht, nicht die der Akten.

    Die Texte werden nur im Speicher entschlüsselt und durchsucht, ohne Suchindex; die
    Suchbegriffe stehen im Rumpf der Anfrage (E-62). Die Antwort landet in keinem
    Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return chronik_des_glaeubigers(
            session,
            person,
            glaeubiger_id,
            abfrage,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def chronik_des_glaeubigers(
    session: Session,
    person: Person,
    glaeubiger_id: uuid.UUID,
    abfrage: ChronikAbfrage,
    bund: Schluesselbund,
) -> list[ChronikEintrag]:
    """Schriftverkehr am Gläubiger, den die Person sieht (E-57); für API und Werkzeuge.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    eintraege = eintraege_am_glaeubiger(
        session, person=person, glaeubiger_id=glaeubiger_id, bund=bund
    )
    richtungen = set(abfrage.richtungen)
    return [
        ChronikEintrag(
            id=e.id,
            typ=e.ereignis.typ,
            datum=e.ereignis.datum,
            uhrzeit=_uhrzeit_text(e.ereignis.uhrzeit),
            richtung=e.ereignis.richtung,
            art=e.ereignis.art,
            text=e.text,
            nicht_lesbar=e.text is None,
            betrag=None,
            storniert=False,
        )
        for e in eintraege
        if (not richtungen or e.ereignis.richtung in richtungen)
        and (not abfrage.suche.strip() or passt_zur_suche(abfrage.suche, e.text, e.ereignis.art))
    ]


# --- Wiedervorlagen (Kap. 4.5, 5.4, 11.1; E-57) -------------------------------------------------


def _wiedervorlagen_ausgabe(daten: list[Wiedervorlagedaten]) -> list[WiedervorlageAusgabe]:
    tag = heute()
    return [
        WiedervorlageAusgabe(
            id=d.id,
            betreff=d.wiedervorlage.betreff,
            kategorie=d.wiedervorlage.kategorie,
            faellig_am=d.wiedervorlage.faellig_am,
            erledigt_am=d.wiedervorlage.erledigt_am,
            notiz=d.wiedervorlage.notiz,
            notiz_nicht_lesbar=d.notiz_nicht_lesbar,
            stand=stand_der_wiedervorlage(
                d.wiedervorlage.faellig_am, d.wiedervorlage.erledigt_am, tag
            ),
            angelegt_am=d.angelegt_am,
        )
        for d in daten
    ]


@router.get("/akten/{akte_id}/wiedervorlagen")
def wiedervorlagen_der_akte_route(
    akte_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> list[WiedervorlageAusgabe]:
    """Wiedervorlagen der Akte mit entschlüsselter Notiz (E-57, E-62); ab Stufe ``lesen``.

    Offene nach Fälligkeit zuerst, danach die erledigten. Die Antwort landet in keinem
    Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return wiedervorlagen_akte(
            session,
            person,
            akte_id,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def wiedervorlagen_akte(
    session: Session, person: Person, akte_id: uuid.UUID, bund: Schluesselbund
) -> list[WiedervorlageAusgabe]:
    """Wiedervorlagen der Akte ab Stufe ``lesen`` (E-57); für API und Werkzeuge.

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht.
    """
    pruefe_recht(session, person, akte_id, "lesen")
    daten = wiedervorlagen_der_akte(
        session, haushalt_id=person.haushalt_id, akte_id=akte_id, bund=bund
    )
    return _wiedervorlagen_ausgabe(daten)


@router.post("/akten/{akte_id}/wiedervorlagen", status_code=status.HTTP_201_CREATED)
def neue_wiedervorlage_der_akte(
    akte_id: uuid.UUID,
    eingabe: WiedervorlageEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> Angelegt:
    """Wiedervorlage an der Akte anlegen (E-57); ab Stufe ``bearbeiten``. Sie wirkt auf nichts,
    was das Programm berechnet, und ist keine Frist mit Norm."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(
            id=lege_wiedervorlage_an_der_akte_an(
                session,
                person=person,
                akte_id=akte_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                angaben=umwandlung.wiedervorlage(eingabe),
            )
        )


@router.put(
    "/akten/{akte_id}/wiedervorlagen/{wiedervorlage_id}", status_code=status.HTTP_204_NO_CONTENT
)
def aendere_wiedervorlage_der_akte_route(
    akte_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    eingabe: WiedervorlageEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben einer Wiedervorlage ersetzen, auch erledigen (E-57); ab Stufe
    ``bearbeiten``."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        aendere_wiedervorlage_der_akte(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            wiedervorlage_id=wiedervorlage_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=umwandlung.wiedervorlage(eingabe),
        )


@router.delete(
    "/akten/{akte_id}/wiedervorlagen/{wiedervorlage_id}", status_code=status.HTTP_204_NO_CONTENT
)
def loesche_wiedervorlage_der_akte_route(
    akte_id: uuid.UUID, wiedervorlage_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Eine falsch angelegte Wiedervorlage löschen (E-57); ab Stufe ``bearbeiten``. Sonst wird
    sie erledigt."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        loesche_wiedervorlage_der_akte(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            wiedervorlage_id=wiedervorlage_id,
        )


@router.get("/glaeubiger/{glaeubiger_id}/wiedervorlagen")
def wiedervorlagen_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> list[WiedervorlageAusgabe]:
    """Wiedervorlagen am Gläubiger, die die Person sieht, nicht die seiner Akten (E-57).

    In ``haushalt_getrennt`` sieht jeder nur seine eigenen. Die Antwort landet in keinem
    Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return wiedervorlagen_glaeubiger(
            session,
            person,
            glaeubiger_id,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def wiedervorlagen_glaeubiger(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> list[WiedervorlageAusgabe]:
    """Wiedervorlagen am Gläubiger, die die Person sieht (E-57); für API und Werkzeuge.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    daten = wiedervorlagen_am_glaeubiger(
        session, person=person, glaeubiger_id=glaeubiger_id, bund=bund
    )
    return _wiedervorlagen_ausgabe(daten)


@router.post("/glaeubiger/{glaeubiger_id}/wiedervorlagen", status_code=status.HTTP_201_CREATED)
def neue_wiedervorlage_am_glaeubiger(
    glaeubiger_id: uuid.UUID,
    eingabe: WiedervorlageEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> Angelegt:
    """Wiedervorlage am Gläubiger anlegen (E-57); für jeden, der den Gläubiger sieht. Sie
    gehört dem, der sie anlegt."""
    with fachfehler():
        return Angelegt(
            id=lege_wiedervorlage_am_glaeubiger_an(
                session,
                person=person,
                glaeubiger_id=glaeubiger_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                angaben=umwandlung.wiedervorlage(eingabe),
            )
        )


@router.put(
    "/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wiedervorlage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def aendere_wiedervorlage_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    eingabe: WiedervorlageEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben einer Wiedervorlage am Gläubiger ersetzen, auch erledigen (E-57); wer sie
    sieht, darf sie ändern."""
    with fachfehler():
        aendere_wiedervorlage_am_glaeubiger(
            session,
            person=person,
            glaeubiger_id=glaeubiger_id,
            wiedervorlage_id=wiedervorlage_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=umwandlung.wiedervorlage(eingabe),
        )


@router.delete(
    "/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wiedervorlage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def loesche_wiedervorlage_am_glaeubiger_route(
    glaeubiger_id: uuid.UUID, wiedervorlage_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Eine falsch angelegte Wiedervorlage am Gläubiger löschen (E-57)."""
    with fachfehler():
        loesche_wiedervorlage_am_glaeubiger(
            session, person=person, glaeubiger_id=glaeubiger_id, wiedervorlage_id=wiedervorlage_id
        )


# --- Vertreter (Kap. 4.5, E-59) -----------------------------------------------------------------


@router.get("/vertreter")
def liste_vertreter(session: Sitzung, person: PersonAbh) -> list[VertreterAusgabe]:
    """Vertreter des Haushalts, die der Benutzer sieht; sichtbar wie ein Gläubiger (E-59)."""
    zeilen = session.scalars(
        select(Vertreter).where(vertreter_sichtbar(person)).order_by(Vertreter.name)
    )
    return [_vertreter(v) for v in zeilen]


@router.post("/vertreter", status_code=status.HTTP_201_CREATED)
def neuer_vertreter(
    eingabe: VertreterEingabe, session: Sitzung, anmeldung: AngemeldetAbh
) -> Angelegt:
    with fachfehler():
        return Angelegt(
            id=lege_vertreter_an(
                session,
                haushalt_id=anmeldung.haushalt_id,
                angelegt_von=anmeldung.benutzer_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                angaben=Vertreterangaben(**eingabe.model_dump()),
            )
        )


@router.get("/vertreter/{vertreter_id}")
def lies_einen_vertreter(
    vertreter_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> VertreterDetail:
    """Ein Vertreter mit entschlüsselter Notiz (Kap. 4.5, 11.1; E-59, E-62).

    Für jeden, der ihn sieht; ``bearbeiten`` sagt, ob er ihn auch ändern darf. Die Antwort
    landet in keinem Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        bearbeiten = pruefe_vertreter(session, person, vertreter_id)
        daten = lies_vertreter(
            session,
            haushalt_id=person.haushalt_id,
            vertreter_id=vertreter_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )
    angaben = daten.angaben
    return VertreterDetail(
        id=daten.id,
        name=angaben.name,
        art=angaben.art,
        anschrift=angaben.anschrift,
        ansprechpartner=angaben.ansprechpartner,
        telefon=angaben.telefon,
        email=angaben.email,
        notiz=angaben.notiz,
        notiz_nicht_lesbar=daten.notiz_nicht_lesbar,
        bearbeiten=bearbeiten,
    )


@router.put("/vertreter/{vertreter_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_vertreter(
    vertreter_id: uuid.UUID,
    eingabe: VertreterAenderung,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben eines Vertreters ersetzen; die Notiz verschlüsselt mit dem DEK (E-59, E-62).

    Ändern darf, wer ihn angelegt hat, und außerhalb von ``haushalt_getrennt`` jeder, solange
    dieser Benutzer aktiv ist; wer ihn nur über eine Akte sieht, bekommt 403.
    """
    with fachfehler():
        pruefe_vertreter(session, person, vertreter_id, aendern=True)
        aendere_vertreter(
            session,
            haushalt_id=person.haushalt_id,
            vertreter_id=vertreter_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            angaben=Vertreterangaben(**eingabe.model_dump()),
        )


def _vertreter(v: Vertreter) -> VertreterAusgabe:
    return VertreterAusgabe(id=v.id, name=v.name, art=Vertreterart(v.art))


# --- Akten --------------------------------------------------------------------------------------


@router.get("/akten")
def liste_akten(
    session: Sitzung,
    person: PersonAbh,
    stammdaten: StammdatenAbh,
    stichtag: Stichtag = None,
    auch_irrtuemliche: Annotated[
        bool, Query(description="Auch als irrtümlich angelegt geschlossene Akten (E-46)")
    ] = False,
) -> list[AktenZeile]:
    """Akten, die der Benutzer sieht, mit Status und Restschuld zum Stichtag (Kap. 11.1, Rechte).

    Als irrtümlich angelegt geschlossene Akten fehlen, außer mit ``auch_irrtuemliche``; sie
    haben keine Restschuld (E-46). Ruhende Akten stehen am Ende, sonst bleibt die Reihenfolge
    (E-57).
    """
    return akten_zeilen(
        session, person, stammdaten, stichtag or heute(), auch_irrtuemliche=auch_irrtuemliche
    )


def akten_zeilen(
    session: Session,
    person: Person,
    stammdaten: Stammdaten,
    tag: date,
    *,
    auch_irrtuemliche: bool = False,
) -> list[AktenZeile]:
    """Akten, die die Person sieht, mit Status und Restschuld zum ``tag``; für API und
    Werkzeuge (Kap. 11.1, Rechte; E-46, E-57)."""
    zeilen: list[AktenZeile] = []
    haushalt_id = person.haushalt_id
    meine = stufen(session, person)
    for kopf in akten(
        session, haushalt_id=haushalt_id, auch_irrtuemliche=auch_irrtuemliche, person=person
    ):
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=kopf.id)
        irrtuemlich = irrtuemlich_am(inhalt.ereignisse, tag) is not None
        try:
            if irrtuemlich:
                akte_status, restschuld = status_irrtuemlich().status, None
            else:
                ergebnis = _berechne(inhalt, tag, stammdaten)
                akte_status = status_berechnen(inhalt.ereignisse, tag, ergebnis).status
                restschuld = ergebnis.gesamt
        except StammdatenError:
            akte_status, restschuld = None, None
        zeilen.append(
            AktenZeile(
                id=kopf.id,
                glaeubiger_name=kopf.glaeubiger_name,
                aktenzeichen_glaeubiger=kopf.aktenzeichen_glaeubiger,
                angelegt_am=kopf.angelegt_am,
                status=akte_status,
                restschuld=restschuld,
                irrtuemlich=kopf.irrtuemlich,
                stufe=meine[kopf.id],
                # Das Ruhen hängt nur an den Ereignissen, auch ohne Berechnung (E-57).
                ruhend=not irrtuemlich and ruht_am(inhalt.ereignisse, tag),
            )
        )
    # Ruhende Akten rücken ans Ende; ``sorted`` ist stabil, sonst bleibt die Reihenfolge.
    return sorted(zeilen, key=lambda zeile: zeile.ruhend)


@router.post("/akten", status_code=status.HTTP_201_CREATED)
def neue_akte(eingabe: AkteEingabe, session: Sitzung, person: PersonAbh) -> Angelegt:
    """Neue Akte; sie gehört dem, der sie anlegt (E-54). Der Gläubiger muss für ihn sichtbar
    sein (Kap. 11.1, Rechte)."""
    with fachfehler():
        if (
            session.scalar(
                select(Glaeubiger.id).where(
                    Glaeubiger.id == eingabe.glaeubiger_id, glaeubiger_sichtbar(person)
                )
            )
            is None
        ):
            raise GlaeubigerUnbekanntError(str(eingabe.glaeubiger_id))
        akte_id = lege_akte_an(
            session,
            haushalt_id=person.haushalt_id,
            eigentuemer_id=person.benutzer_id,
            glaeubiger_id=eingabe.glaeubiger_id,
            parameter=umwandlung.aktenparameter(eingabe.parameter),
            verbraucherdarlehen=eingabe.verbraucherdarlehen,
            oeffentlich_rechtlich=eingabe.oeffentlich_rechtlich,
            aktenzeichen_glaeubiger=eingabe.aktenzeichen_glaeubiger,
        )
    return Angelegt(id=akte_id)


@router.get("/akten/{akte_id}")
def lies_akte(
    akte_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    stammdaten: StammdatenAbh,
    stichtag: Stichtag = None,
) -> AkteSeite:
    """Akte mit Berechnung, Fristen, Verjährung und Status zum Stichtag, dazu der Kopf der
    Aktenseite; ab Stufe ``lesen``."""
    with fachfehler():
        detail = akte_detail(session, person, stammdaten, akte_id, stichtag or heute())
        return AkteSeite(
            **dict(detail),
            kopf=Aktenkopf(
                wiedervorlagen=_kopf_wiedervorlagen(offene_der_akte(session, akte_id=akte_id)),
                verjaehrung=_kopf_verjaehrung(detail),
                fehlende_angaben=(
                    len(detail.fehlende_angaben) if detail.fehlende_angaben is not None else None
                ),
                verlauf=len(detail.ereignisse),
                dokumente=anzahl_dokumente(session, akte_id=akte_id),
            ),
        )


def _kopf_wiedervorlagen(offene: list[tuple[str, date]]) -> KopfWiedervorlagen:
    """Offene Wiedervorlagen der Akte in Zahlen, mit der zuerst fälligen; der Stand gilt heute
    wie in der Liste der Wiedervorlagen (E-57). Keine Norm."""
    tag = heute()
    staende = [stand_der_wiedervorlage(faellig_am, None, tag) for _, faellig_am in offene]
    erste = offene[0] if offene else None
    return KopfWiedervorlagen(
        offen=len(offene),
        ueberfaellig=staende.count(Wiedervorlagestand.UEBERFAELLIG),
        erste_betreff=erste[0] if erste else None,
        erste_faellig_am=erste[1] if erste else None,
        erste_stand=staende[0] if staende else None,
    )


def _kopf_verjaehrung(detail: AkteDetail) -> KopfVerjaehrung:
    """Die Verjährung in einer Angabe: das früheste Ende aller Gegenstände, bei einem nur
    behaupteten Titel das frühere beider Varianten, weil bis zur Klärung das frühere Ende zählt
    (Kap. 5.5, P-28). Rechnet nichts Neues; Ende, Ampel und Tage stammen aus ``verjaehrung``.
    """
    art = {b.kennung: b.art for b in detail.bestandteile}
    ohne = detail.verjaehrung_ohne_behauptete_titel
    eintraege = [*(detail.verjaehrung or []), *(ohne or [])]
    mit_ende = sorted(
        (v for v in eintraege if v.ende is not None), key=lambda v: (v.ende, v.gegenstand)
    )
    fehlend = next((v for v in eintraege if v.ende is None and v.fehlt is not None), None)
    frueh = mit_ende[0] if mit_ende else None
    stand: Literal["berechnet", "ungeklaert", "fehlt", "nicht_berechnet", "keine"]
    if detail.verjaehrung is None:
        stand = "nicht_berechnet"
    elif frueh is not None:
        stand = "ungeklaert" if ohne is not None else "berechnet"
    elif fehlend is not None:
        stand = "fehlt"
    else:
        stand = "keine"
    return KopfVerjaehrung(
        stand=stand,
        ende=frueh.ende if frueh else None,
        ampel=frueh.ampel if frueh else None,
        tage_bis=frueh.tage_bis if frueh else None,
        art=art.get(frueh.bestandteil) if frueh else None,
        fehlt=fehlend.fehlt if fehlend else None,
        fehlt_art=art.get(fehlend.bestandteil) if fehlend else None,
        oeffentlich_rechtlich=detail.hinweis_oeffentlich_rechtlich is not None,
    )


def akte_detail(
    session: Session, person: Person, stammdaten: Stammdaten, akte_id: uuid.UUID, tag: date
) -> AkteDetail:
    """Akte mit Berechnung, Fristen, Verjährung und Status zum ``tag``, ab Stufe ``lesen``; für
    API und Werkzeuge. Gerechnet wird bei jeder Abfrage neu (E-21).

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht.
    """
    meine = pruefe_recht(session, person, akte_id, "lesen")
    haushalt_id = person.haushalt_id
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    was = loeschung(session, haushalt_id=haushalt_id, akte_id=akte_id)
    irrtum = irrtuemlich(session, haushalt_id=haushalt_id, akte_id=akte_id)
    genannt = _genannte_vertreter(session, haushalt_id, inhalt)
    return _detail(
        inhalt,
        tag,
        stammdaten,
        LoeschungAusgabe(
            moeglich=was.moeglich,
            ereignisse=was.ereignisse,
            dokumente=was.dokumente,
            wiedervorlagen=was.wiedervorlagen,
            glaeubiger=was.glaeubiger,
        ),
        IrrtuemlichAusgabe(
            geschlossen=irrtum.geschlossen,
            moeglich=irrtum.moeglich,
            stornos=irrtum.stornos,
            grund=irrtum.grund,
        ),
        meine,
        genannt,
    )


@router.get("/akten/{akte_id}/texte")
def lies_texte(
    akte_id: uuid.UUID,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> AktentexteAusgabe:
    """Rechtsgrund, Notiz und Einschätzung, entschlüsselt (E-57, E-62); ab Stufe ``lesen``.

    Ein Text, der sich nicht öffnen lässt, ist ``null`` und steht in ``nicht_lesbar``. Die
    Antwort landet in keinem Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return aktentexte(
            session,
            person,
            akte_id,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def aktentexte(
    session: Session, person: Person, akte_id: uuid.UUID, bund: Schluesselbund
) -> AktentexteAusgabe:
    """Rechtsgrund, Notiz und Einschätzung ab Stufe ``lesen`` (E-57, E-62); für API und
    Werkzeuge.

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht.
    """
    pruefe_recht(session, person, akte_id, "lesen")
    texte = lies_aktentexte(session, haushalt_id=person.haushalt_id, akte_id=akte_id, bund=bund)
    return AktentexteAusgabe(
        rechtsgrund=texte.rechtsgrund,
        notiz=texte.notiz,
        einschaetzung=texte.einschaetzung,
        nicht_lesbar=list(texte.nicht_lesbar),
    )


@router.put("/akten/{akte_id}/texte", status_code=status.HTTP_204_NO_CONTENT)
def schreibe_texte(
    akte_id: uuid.UUID,
    eingabe: AktentexteEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Rechtsgrund, Notiz und Einschätzung ersetzen, verschlüsselt mit dem DEK (E-57, E-62).

    Ab Stufe ``bearbeiten``. Die Texte sind Angaben des Nutzers; das Programm wertet sie nicht
    aus (Kap. 1.2). Auch eine als irrtümlich angelegt geschlossene Akte nimmt sie an; E-46
    sperrt nur Ereignisse, Zahlungen und Bestandteile.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        schreibe_aktentexte(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            texte=Aktentexte(
                rechtsgrund=eingabe.rechtsgrund,
                notiz=eingabe.notiz,
                einschaetzung=eingabe.einschaetzung,
            ),
        )


@router.put("/akten/{akte_id}/oeffentlich-rechtlich", status_code=status.HTTP_204_NO_CONTENT)
def kennzeichne_oeffentlich_rechtlich(
    akte_id: uuid.UUID, eingabe: OeffentlichRechtlichEingabe, session: Sitzung, person: PersonAbh
) -> None:
    """Kennzeichen öffentlich-rechtlich setzen oder entfernen (E-59, P-26); ab Stufe
    ``bearbeiten``. Auch eine als irrtümlich angelegt geschlossene Akte nimmt es an."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        setze_oeffentlich_rechtlich(session, akte_id=akte_id, wert=eingabe.oeffentlich_rechtlich)


@router.delete("/akten/{akte_id}", status_code=status.HTTP_204_NO_CONTENT)
def entferne_akte(
    akte_id: uuid.UUID, session: Sitzung, person: PersonAbh, ablage: OptionaleAblage
) -> None:
    """Akte ohne Buchungen endgültig löschen, mit Ereignissen und Dokumenten (E-45).

    Eine Akte mit Buchungen wird nicht gelöscht (409); sie wird mit dem Ereignis
    ``akte_geschlossen`` geschlossen oder als irrtümlich angelegt (E-46). Nur der Eigentümer
    (E-54).
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "eigentuemer")
        loesche_akte(session, ablage, haushalt_id=person.haushalt_id, akte_id=akte_id)


@router.post("/akten/{akte_id}/irrtuemlich", status_code=status.HTTP_204_NO_CONTENT)
def schliesse_als_irrtuemlich(akte_id: uuid.UUID, session: Sitzung, person: PersonAbh) -> None:
    """Akte als irrtümlich angelegt schließen (Kap. 6, E-46).

    In einer Transaktion werden alle noch nicht stornierten Buchungen der Akte storniert, dann
    wird das Ereignis ``akte_irrtuemlich`` erfasst. Nicht möglich (409) mit einer
    Festschreibung (E-28), ohne Buchungen (dann löschen, E-45) und ein zweites Mal. Nur der
    Eigentümer (E-54).
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "eigentuemer")
        schliesse_irrtuemlich(
            session, haushalt_id=person.haushalt_id, akte_id=akte_id, heute=heute()
        )


@router.post("/akten/{akte_id}/bestandteile", status_code=status.HTTP_201_CREATED)
def neuer_bestandteil(
    akte_id: uuid.UUID, eingabe: BestandteilEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(
            id=lege_bestandteil_an(
                session, akte_id=akte_id, bestandteil=umwandlung.bestandteil(eingabe)
            )
        )


@router.post("/akten/{akte_id}/bestandteile/berichtigung", status_code=status.HTTP_204_NO_CONTENT)
def berichtige_einen_bestandteil(
    akte_id: uuid.UUID, eingabe: BestandteilBerichtigung, session: Sitzung, person: PersonAbh
) -> None:
    """Falsch erfassten Bestandteil berichtigen (Kap. 4.1); ab Stufe ``bearbeiten``.

    Storno der Buchung seines Betrags und Neubuchung in einer Transaktion.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        berichtige_bestandteil(session, akte_id=akte_id, **dict(eingabe))


@router.post("/akten/{akte_id}/bestandteile/storno", status_code=status.HTTP_204_NO_CONTENT)
def storniere_einen_bestandteil(
    akte_id: uuid.UUID, eingabe: BestandteilStorno, session: Sitzung, person: PersonAbh
) -> None:
    """Bestandteil stornieren, den es nie gab (Kap. 4.1); ab Stufe ``bearbeiten``."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        storniere_bestandteil(session, akte_id=akte_id, kennung=eingabe.kennung)


@router.post("/akten/{akte_id}/ereignisse", status_code=status.HTTP_201_CREATED)
def neues_ereignis(
    akte_id: uuid.UUID, eingabe: EreignisEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        if eingabe.vertreter_id is not None:
            pruefe_vertreter(session, person, eingabe.vertreter_id)
        neu = umwandlung.ereignis(
            eingabe, vertreter_id=eingabe.vertreter_id, titel_id=eingabe.titel_id
        )
        return Angelegt(id=erfasse_ereignis(session, akte_id=akte_id, ereignis=neu))


@router.delete("/akten/{akte_id}/ereignisse/{ereignis_id}", status_code=status.HTTP_204_NO_CONTENT)
def entferne_ereignis(
    akte_id: uuid.UUID, ereignis_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        loesche_ereignis(session, akte_id=akte_id, ereignis_id=ereignis_id)


@router.post("/akten/{akte_id}/nebenforderung-aufteilung", status_code=status.HTTP_201_CREATED)
def teile_nebenforderung(
    akte_id: uuid.UUID, eingabe: AufteilungEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    """Nicht aufgeteilte Nebenforderung in Kosten und Zinsen aufteilen (E-65); ab Stufe
    ``bearbeiten``.

    Storno der Buchung ihres Betrags und Neubuchung der Teile nach Art und Betrag, in einer
    Transaktion; bestehende Buchungen bleiben unverändert. Liefert die ID des Ereignisses
    ``nebenforderung_aufgeteilt``.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(
            id=teile_nebenforderung_auf(
                session,
                akte_id=akte_id,
                kennung=eingabe.kennung,
                teile=[umwandlung.bestandteil(t) for t in eingabe.teile],
                tag=heute(),
            )
        )


@router.post("/akten/{akte_id}/vollstaendig", status_code=status.HTTP_201_CREATED)
def markiere_als_vollstaendig(akte_id: uuid.UUID, session: Sitzung, person: PersonAbh) -> Angelegt:
    """Zeichen „Stand übernommen“ entfernen (Kap. 6, E-65); ab Stufe ``bearbeiten``.

    Das ist das Ereignis ``als_vollstaendig_markiert`` mit dem heutigen Tag; nichts wird
    überschrieben.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(id=markiere_vollstaendig(session, akte_id=akte_id, tag=heute()))


def _vergleichsangebot(
    ereignisse: Sequence[Ereignis], stichtag: date, merkmale: frozenset[Merkmal]
) -> VergleichsangebotAusgabe | None:
    """Das Angebot am Merkmal ``vergleich_offen`` (Kap. 6, E-58)."""
    if Merkmal.VERGLEICH_OFFEN not in merkmale:
        return None
    angebot = offenes_vergleichsangebot(ereignisse, stichtag)
    if angebot is None or angebot.datum is None or angebot.von is None or angebot.betrag is None:
        return None
    return VergleichsangebotAusgabe(
        seit=angebot.datum, von=angebot.von, betrag=angebot.betrag, gueltig_bis=angebot.gueltig_bis
    )


def _vergleich(
    inhalt: Akteninhalt, stichtag: date, merkmale: frozenset[Merkmal], ergebnis: Ergebnis | None
) -> VergleichAusgabe | None:
    """Die Vereinbarung am Merkmal ``vergleich_vereinbart`` (Kap. 6, E-58), mit dem Vorschlag,
    den Rest zu erlassen, sobald die Zahlungen seit der Vereinbarung den Vergleichsbetrag
    erreichen."""
    if Merkmal.VERGLEICH_VEREINBART not in merkmale or ergebnis is None:
        return None
    vereinbart = vereinbarter_vergleich(inhalt.ereignisse, stichtag, ergebnis)
    if (
        vereinbart is None
        or vereinbart.datum is None
        or vereinbart.betrag is None
        or vereinbart.zahlbar_bis is None
    ):
        return None
    return VergleichAusgabe(
        seit=vereinbart.datum,
        betrag=vereinbart.betrag,
        zahlbar_bis=vereinbart.zahlbar_bis,
        rate=vereinbart.rate,
        rest_erlassen=(
            erlass_vorschlagen(inhalt.ereignisse, inhalt.zahlungen, stichtag, ergebnis) is not None
        ),
    )


def _uhrzeit_text(uhrzeit: time | None) -> str | None:
    return None if uhrzeit is None else uhrzeit.strftime("%H:%M")


@router.post("/akten/{akte_id}/schriftverkehr", status_code=status.HTTP_201_CREATED)
def neuer_schriftverkehr(
    akte_id: uuid.UUID,
    eingabe: SchriftverkehrEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> Angelegt:
    """Schriftverkehr erfassen (E-57); ab Stufe ``bearbeiten``. Der Text wird mit dem DEK
    verschlüsselt (E-62). Er wirkt auf nichts, was das Programm berechnet."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(
            id=erfasse_schriftverkehr(
                session,
                haushalt_id=person.haushalt_id,
                akte_id=akte_id,
                bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
                eintrag=umwandlung.schriftverkehr(eingabe),
            )
        )


@router.put("/akten/{akte_id}/schriftverkehr/{ereignis_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_schriftverkehr_route(
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    eingabe: SchriftverkehrEingabe,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
) -> None:
    """Alle Angaben eines Schriftverkehrs ersetzen (E-57); ab Stufe ``bearbeiten``. Gelöscht
    wird er wie jedes Ereignis ohne Buchung."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        aendere_schriftverkehr(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            ereignis_id=ereignis_id,
            bund=schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
            eintrag=umwandlung.schriftverkehr(eingabe),
        )


@router.post("/akten/{akte_id}/chronik")
def chronik(
    akte_id: uuid.UUID,
    abfrage: ChronikAbfrage,
    session: Sitzung,
    person: PersonAbh,
    anmeldung: AngemeldetAbh,
    antwort: Response,
) -> list[ChronikEintrag]:
    """Alle Ereignisse der Akte nach Datum und Uhrzeit, filterbar nach Richtung (E-57); ab
    Stufe ``lesen``.

    Die Texte des Schriftverkehrs werden nur im Speicher entschlüsselt und durchsucht, ohne
    Suchindex; die Suchbegriffe stehen im Rumpf der Anfrage (E-62). Die Antwort landet in
    keinem Zwischenspeicher.
    """
    antwort.headers["Cache-Control"] = "no-store"
    with fachfehler():
        return chronik_der_akte(
            session,
            person,
            akte_id,
            abfrage,
            schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek),
        )


def chronik_der_akte(
    session: Session,
    person: Person,
    akte_id: uuid.UUID,
    abfrage: ChronikAbfrage,
    bund: Schluesselbund,
) -> list[ChronikEintrag]:
    """Alle Ereignisse der Akte nach Datum und Uhrzeit ab Stufe ``lesen`` (E-57); für API und
    Werkzeuge.

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht.
    """
    pruefe_recht(session, person, akte_id, "lesen")
    inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id)
    texte = texte_der_akte(session, haushalt_id=person.haushalt_id, akte_id=akte_id, bund=bund)
    richtungen = set(abfrage.richtungen)
    eintraege: list[ChronikEintrag] = []
    for e in inhalt.erfasst:
        ereignis = e.ereignis
        if richtungen and ereignis.richtung not in richtungen:
            continue
        text = texte.get(e.id)
        if abfrage.suche.strip() and (
            ereignis.typ is not Ereignistyp.SCHRIFTVERKEHR
            or not passt_zur_suche(abfrage.suche, text, ereignis.art)
        ):
            continue
        eintraege.append(
            ChronikEintrag(
                id=e.id,
                typ=ereignis.typ,
                datum=ereignis.datum,
                uhrzeit=_uhrzeit_text(ereignis.uhrzeit),
                richtung=ereignis.richtung,
                art=ereignis.art,
                text=text,
                nicht_lesbar=ereignis.typ is Ereignistyp.SCHRIFTVERKEHR and text is None,
                betrag=e.betrag if e.betrag is not None else ereignis.betrag,
                storniert=e.storniert,
            )
        )
    return eintraege


@router.post("/akten/{akte_id}/zahlungen", status_code=status.HTTP_201_CREATED)
def neue_zahlung(
    akte_id: uuid.UUID, eingabe: ZahlungEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        zahlung = Zahlung(eingabe.datum, eingabe.betrag)
        return Angelegt(id=erfasse_zahlung(session, akte_id=akte_id, zahlung=zahlung))


@router.post(
    "/akten/{akte_id}/zahlungen/{ereignis_id}/storno", status_code=status.HTTP_204_NO_CONTENT
)
def storno(akte_id: uuid.UUID, ereignis_id: uuid.UUID, session: Sitzung, person: PersonAbh) -> None:
    """Falsch erfasste Zahlung stornieren (Kap. 4.1); sie gilt danach als nie geschehen."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        storniere_zahlung(session, akte_id=akte_id, ereignis_id=ereignis_id)


@router.get("/akten/{akte_id}/festschreibungen")
def liste_festschreibungen(
    akte_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> list[FestschreibungAusgabe]:
    """Festschreibungen der Akte nach Stichtag, mit gebuchten Beträgen je Konto und den
    Korrekturbuchungen (Kap. 4.5, 5.2 Schritt 7); ab Stufe ``lesen``."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "lesen")
        return [
            FestschreibungAusgabe(
                id=f.id,
                stichtag=f.stichtag,
                vorige=f.vorige,
                erfasst_am=f.erfasst_am,
                buchungen=[
                    FestschreibungsbuchungAusgabe(
                        art=b.art.value,
                        korrigiert=b.korrigiert,
                        text=b.text,
                        posten=[
                            FestschreibungsbetragAusgabe(konto=p.konto, betrag=p.betrag)
                            for p in b.posten
                        ],
                    )
                    for b in f.buchungen
                ],
            )
            for f in festschreibungen(session, akte_id=akte_id)
        ]


@router.post("/akten/{akte_id}/festschreibungen", status_code=status.HTTP_201_CREATED)
def neue_festschreibung(
    akte_id: uuid.UUID,
    eingabe: FestschreibungEingabe,
    session: Sitzung,
    person: PersonAbh,
    stammdaten: StammdatenAbh,
) -> Angelegt:
    """Akte zum Stichtag festschreiben (Kap. 5.2 Schritt 7, E-25 bis E-28); ab Stufe
    ``bearbeiten``, wie andere Änderungen an der Akte.

    Bucht Zinsen, Anrechnung, Erlass und Korrekturbuchungen und sperrt die Konten der Akte bis
    zum Stichtag, alles in einer Transaktion. Der Stichtag liegt nach dem der vorigen
    Festschreibung und höchstens auf dem Vortag (422). Bucht gerade eine andere Transaktion auf
    der Akte, scheitert sie (409) und wird wiederholt. Eine mit Stand übernommene Akte, die noch
    nicht als vollständig markiert ist oder eine nicht aufgeteilte Nebenforderung hat, wird
    nicht festgeschrieben (409, E-65).
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        try:
            neu = festschreibe(
                session,
                haushalt_id=person.haushalt_id,
                akte_id=akte_id,
                stichtag=eingabe.stichtag,
                heute=heute(),
                reihe=stammdaten.basiszinsreihe,
            )
        except StammdatenError as fehler:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Keine Festschreibung: {fehler}"
            ) from fehler
        return Angelegt(id=neu)


@router.post("/akten/{akte_id}/aktenzeichen", status_code=status.HTTP_201_CREATED)
def neues_aktenzeichen(
    akte_id: uuid.UUID, eingabe: AktenzeichenEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    """Ein weiteres Aktenzeichen an der Akte (E-59); ab Stufe ``bearbeiten``.

    Den Vertreter muss der Benutzer sehen. Auch eine als irrtümlich angelegt geschlossene Akte
    nimmt es an.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        if eingabe.vertreter_id is not None:
            pruefe_vertreter(session, person, eingabe.vertreter_id)
        return Angelegt(
            id=lege_aktenzeichen_an(
                session,
                haushalt_id=person.haushalt_id,
                akte_id=akte_id,
                stelle=eingabe.stelle,
                aktenzeichen=eingabe.aktenzeichen,
                vertreter_id=eingabe.vertreter_id,
            )
        )


@router.delete(
    "/akten/{akte_id}/aktenzeichen/{aktenzeichen_id}", status_code=status.HTTP_204_NO_CONTENT
)
def entferne_aktenzeichen(
    akte_id: uuid.UUID, aktenzeichen_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Ein Aktenzeichen der Akte löschen (E-59); ab Stufe ``bearbeiten``."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        loesche_aktenzeichen(session, akte_id=akte_id, aktenzeichen_id=aktenzeichen_id)


@router.post("/akten/{akte_id}/titel", status_code=status.HTTP_201_CREATED)
def neuer_titel(
    akte_id: uuid.UUID, eingabe: TitelEingabe, session: Sitzung, person: PersonAbh
) -> Angelegt:
    """Ein Titel an der Akte (E-59); ab Stufe ``bearbeiten``.

    Auch eine als irrtümlich angelegt geschlossene Akte nimmt ihn an, wie ein Aktenzeichen.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        return Angelegt(
            id=lege_titel_an(
                session,
                haushalt_id=person.haushalt_id,
                akte_id=akte_id,
                angaben=umwandlung.titelangaben(eingabe),
            )
        )


@router.put("/akten/{akte_id}/titel/{titel_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_einen_titel(
    akte_id: uuid.UUID,
    titel_id: uuid.UUID,
    eingabe: TitelEingabe,
    session: Sitzung,
    person: PersonAbh,
) -> None:
    """Alle Angaben eines Titels ersetzen (E-59); ab Stufe ``bearbeiten``."""
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        aendere_titel(
            session, akte_id=akte_id, titel_id=titel_id, angaben=umwandlung.titelangaben(eingabe)
        )


@router.delete("/akten/{akte_id}/titel/{titel_id}", status_code=status.HTTP_204_NO_CONTENT)
def entferne_titel(
    akte_id: uuid.UUID, titel_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Einen Titel der Akte löschen (E-59); ab Stufe ``bearbeiten``.

    Verweist noch ein Ereignis auf ihn, lehnt die Schnittstelle mit 409 ab.
    """
    with fachfehler():
        pruefe_recht(session, person, akte_id, "bearbeiten")
        loesche_titel(session, akte_id=akte_id, titel_id=titel_id)


# --- Freigaben und Übertragung (Kap. 11.1, Rechte; E-54) ----------------------------------------


@router.get("/akten/{akte_id}/freigaben")
def liste_freigaben(
    akte_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> list[FreigabeAusgabe]:
    """Freigaben der Akte; nur für den Eigentümer."""
    with fachfehler():
        return [
            FreigabeAusgabe(benutzer_id=f.benutzer_id, anmeldename=f.anmeldename, stufe=f.stufe)
            for f in freigaben(session, person=person, akte_id=akte_id)
        ]


@router.put("/akten/{akte_id}/freigaben/{benutzer_id}", status_code=status.HTTP_204_NO_CONTENT)
def setze_freigabe(
    akte_id: uuid.UUID,
    benutzer_id: uuid.UUID,
    eingabe: FreigabeEingabe,
    session: Sitzung,
    person: PersonAbh,
) -> None:
    """Akte an einen anderen aktiven Benutzer freigeben oder die Stufe ändern."""
    with fachfehler():
        gib_frei(
            session, person=person, akte_id=akte_id, benutzer_id=benutzer_id, stufe=eingabe.stufe
        )


@router.delete("/akten/{akte_id}/freigaben/{benutzer_id}", status_code=status.HTTP_204_NO_CONTENT)
def entziehe_freigabe(
    akte_id: uuid.UUID, benutzer_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Freigabe entziehen; 404, wenn es keine gibt."""
    with fachfehler():
        if not entziehe(session, person=person, akte_id=akte_id, benutzer_id=benutzer_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.")


@router.put("/akten/{akte_id}/sprachmodell", status_code=status.HTTP_204_NO_CONTENT)
def erlaube_sprachmodell_anderer(
    akte_id: uuid.UUID, eingabe: SprachmodellErlaubnisEingabe, session: Sitzung, person: PersonAbh
) -> None:
    """„Andere dürfen diese Akte mit einem Sprachmodell besprechen“, im Chat und über den
    MCP-Server; nur der Eigentümer ändert es (E-66)."""
    with fachfehler():
        erlaube_sprachmodell(session, person=person, akte_id=akte_id, andere=eingabe.andere)


@router.post("/akten/{akte_id}/uebertragung", status_code=status.HTTP_204_NO_CONTENT)
def uebertrage_akte(
    akte_id: uuid.UUID, eingabe: UebertragungEingabe, session: Sitzung, person: PersonAbh
) -> None:
    """Akte an einen anderen aktiven Benutzer übertragen; die eigene Stufe danach wählt der
    bisherige Eigentümer (E-54)."""
    with fachfehler():
        uebertrage(
            session,
            person=person,
            akte_id=akte_id,
            an=eingabe.an,
            eigene_stufe=eingabe.eigene_stufe,
        )


@router.get("/entfernte-akten")
def liste_akten_entfernter(session: Sitzung, person: PersonAbh) -> list[AktenEntfernterAusgabe]:
    """Entfernte Personen mit der Zahl ihrer Akten, ohne die Akten selbst; nur für Verwalter
    (E-54, P-23)."""
    with fachfehler():
        return [
            AktenEntfernterAusgabe(
                benutzer_id=e.benutzer_id, anmeldename=e.anmeldename, anzahl=e.anzahl
            )
            for e in akten_entfernter(session, person=person)
        ]


@router.post("/entfernte-akten/{benutzer_id}/uebertragung")
def uebertrage_akten_einer_entfernten_person(
    benutzer_id: uuid.UUID,
    eingabe: UebertragungEntfernterEingabe,
    session: Sitzung,
    person: PersonAbh,
) -> UebertragungEntfernterAusgabe:
    """Alle Akten einer entfernten Person ausdrücklich an einen aktiven Benutzer übertragen;
    nur für Verwalter, mit Eintrag im Audit-Log (E-54, P-23)."""
    with fachfehler():
        return UebertragungEntfernterAusgabe(
            anzahl=uebertrage_akten_entfernter(
                session, person=person, von=benutzer_id, an=eingabe.an
            )
        )


# --- Import: Zuordnung und Bestätigung (Kap. 8) -------------------------------------------------


@router.get("/import/laeufe/{lauf_id}/vorschlaege")
def liste_vorschlaege(
    lauf_id: uuid.UUID, session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh
) -> list[VorschlagAusgabe]:
    """Zuordnungsvorschläge für die offenen Zeilen eines Importlaufs (Kap. 8, Schritt 4).

    Vorgeschlagen werden nur Akten, die der Benutzer bearbeiten darf (Kap. 11.1, Rechte).
    """
    with fachfehler():
        sichtbarer_lauf(session, person, lauf_id)
        bearbeitbar = {a for a, s in stufen(session, person).items() if s != "lesen"}
        return [
            VorschlagAusgabe(
                zeile_id=v.zeile_id,
                vorgeschlagene_akte_id=v.vorschlag.akte_id,
                treffer=[
                    TrefferAusgabe(akte_id=t.akte_id, gruende=list(t.gruende))
                    for t in v.vorschlag.treffer
                ],
            )
            for v in vorschlaege(
                session,
                person.haushalt_id,
                lauf_id,
                basiszinsreihe=stammdaten.basiszinsreihe,
                nur_akten=bearbeitbar,
            )
        ]


@router.post("/import/zeilen/{zeile_id}/bestaetigung", status_code=status.HTTP_201_CREATED)
def bestaetige_zeile(
    zeile_id: uuid.UUID, eingabe: BestaetigungEingabe, session: Sitzung, person: PersonAbh
) -> Bestaetigt:
    """Zuordnung bestätigen: je Akte eine Zahlung buchen (Kap. 8, Schritte 5 und 6).

    Zugeordnet wird nur an Akten, die der Benutzer bearbeiten darf, aus Läufen, die er sieht
    (Kap. 11.1, Rechte).
    """
    with fachfehler():
        sichtbare_zeile(session, person, zeile_id)
        for z in eingabe.zuordnungen:
            pruefe_recht(session, person, z.akte_id, "bearbeiten")
        ereignisse = bestaetige(
            session,
            haushalt_id=person.haushalt_id,
            zeile_id=zeile_id,
            zuordnungen=[Zuordnung(z.akte_id, z.betrag) for z in eingabe.zuordnungen],
            duplikat_bestaetigt=eingabe.duplikat_bestaetigt,
        )
        return Bestaetigt(ereignisse=ereignisse)


# --- Auswertung ---------------------------------------------------------------------------------


def _genannte_vertreter(
    session: Sitzung, haushalt_id: uuid.UUID, inhalt: Akteninhalt
) -> dict[uuid.UUID, VertreterAusgabe]:
    """Die Vertreter, die die Akte nennt (Aktenzeichen, ``vertreterwechsel``).

    Wer die Akte sieht, sieht auch sie (``vertreter_sichtbar``).
    """
    ids = {z.vertreter_id for z in inhalt.kopf.aktenzeichen if z.vertreter_id is not None}
    ids |= {e.ereignis.vertreter_id for e in inhalt.erfasst if e.ereignis.vertreter_id is not None}
    if not ids:
        return {}
    zeilen = session.scalars(
        select(Vertreter).where(Vertreter.id.in_(ids), Vertreter.haushalt_id == haushalt_id)
    )
    return {v.id: _vertreter(v) for v in zeilen}


def _aktenzeichen(
    z: Aktenzeichen, genannt: dict[uuid.UUID, VertreterAusgabe]
) -> AktenzeichenAusgabe:
    return AktenzeichenAusgabe(
        id=z.id,
        stelle=z.stelle,
        aktenzeichen=z.aktenzeichen,
        vertreter=genannt.get(z.vertreter_id) if z.vertreter_id is not None else None,
    )


def _berechne(inhalt: Akteninhalt, stichtag: date, stammdaten: Stammdaten) -> Ergebnis:
    return berechne(
        inhalt.parameter,
        inhalt.bestandteile,
        inhalt.zahlungen,
        stichtag,
        stammdaten.basiszinsreihe,
        inhalt.erlasse,
    )


def _verjaehrung_ausgabe(
    eintraege: Iterable[Verjaehrung], stichtag: date
) -> list[VerjaehrungAusgabe]:
    """Verjährung je Gegenstand mit der Ampel zum ``stichtag`` (Kap. 5.4, Kap. 10)."""
    return [
        VerjaehrungAusgabe(
            gegenstand=e.gegenstand,
            bestandteil=e.bestandteil,
            fall=e.fall,
            norm=e.norm,
            beginn=e.beginn,
            ende=e.ende,
            hemmungstage=e.hemmungstage,
            neubeginn=e.neubeginn,
            warnstufen=list(e.warnstufen),
            ampel=(
                ampel_aus_warnstufen(e.ende, e.warnstufen, stichtag) if e.ende is not None else None
            ),
            tage_bis=(e.ende - stichtag).days if e.ende is not None else None,
            fehlt=e.fehlt,
            hinweise=list(e.hinweise),
        )
        for e in eintraege
    ]


def _detail(
    inhalt: Akteninhalt,
    stichtag: date,
    stammdaten: Stammdaten,
    loeschung: LoeschungAusgabe,
    irrtum: IrrtuemlichAusgabe,
    stufe: Stufe,
    genannt: dict[uuid.UUID, VertreterAusgabe],
) -> AkteDetail:
    """Inhalt mit Berechnung, Fristen, Verjährung und Status zum ``stichtag``.

    Ab dem Tag, an dem die Akte als irrtümlich angelegt geschlossen wurde, wird nichts mehr
    berechnet: keine Restschuld, keine Fristen, keine Verjährung, Status ``geschlossen``
    (E-46). Alle ihre Buchungen sind storniert.
    """
    hinweise: list[str] = []
    ergebnis: Ergebnis | None = None
    fristen: list[FristAusgabe] | None = None
    verjaehrung: list[VerjaehrungAusgabe] | None = None
    verjaehrung_ohne: list[VerjaehrungAusgabe] | None = None
    irrtuemlich_geschlossen = irrtuemlich_am(inhalt.ereignisse, stichtag) is not None
    if irrtuemlich_geschlossen:
        fristen, verjaehrung = [], []
    else:
        try:
            ergebnis = _berechne(inhalt, stichtag, stammdaten)
        except StammdatenError as fehler:
            hinweise.append(f"Keine Berechnung: {fehler}")

    land = inhalt.haushalt_land
    hinweis_oeffentlich: str | None = None
    if irrtuemlich_geschlossen:
        pass
    elif not fristen_berechnen(oeffentlich_rechtlich=inhalt.kopf.oeffentlich_rechtlich):
        hinweis_oeffentlich = HINWEIS_OEFFENTLICH_RECHTLICH
    elif land is None:
        hinweise.append(OHNE_BUNDESLAND)
    else:
        try:
            gefunden, warnungen = fristen_aus_ereignissen(
                inhalt.ereignisse, stammdaten.feiertage, land
            )
            fristen = [
                FristAusgabe(
                    name=f.name,
                    norm=f.norm,
                    ausloeser=f.ausloeser.typ,
                    ende=f.ende,
                    art=f.art,
                    warnstufen=list(f.warnstufen),
                    hinweis=f.hinweis,
                )
                for f in gefunden
            ]
            hinweise.extend(w.text for w in warnungen)
        except StammdatenError as fehler:
            hinweise.append(f"Keine Fristen: {fehler}")
        if ergebnis is not None:
            try:
                v = verjaehrung_berechnen(
                    inhalt.bestandteile,
                    inhalt.ereignisse,
                    stichtag,
                    stammdaten.feiertage,
                    land,
                    verbraucherdarlehen=inhalt.verbraucherdarlehen,
                    abschnitte=ergebnis.abschnitte,
                    anrechnungen=ergebnis.anrechnungen,
                    behauptete_titel={
                        t.id for t in inhalt.titel if t.nachweis is Nachweis.BEHAUPTET
                    },
                )
                verjaehrung = _verjaehrung_ausgabe(v.eintraege, stichtag)
                hinweise.extend(v.warnungen)
                if (ohne := v.ohne_behauptete_titel) is not None:
                    verjaehrung_ohne = _verjaehrung_ausgabe(ohne.eintraege, stichtag)
                    # Kennzeichen der
                    # Warnungen aus der Variante ohne den behaupteten Titel.
                    hinweise.extend(f"Ohne den behaupteten Titel: {w}" for w in ohne.warnungen)
            except StammdatenError as fehler:
                hinweise.append(f"Keine Verjährung: {fehler}")

    akte_status: StatusAusgabe | None = None
    berechnung: Berechnung | None = None
    s: Statusergebnis | None = None
    if irrtuemlich_geschlossen:
        s = status_irrtuemlich()
    elif ergebnis is not None:
        s = status_berechnen(inhalt.ereignisse, stichtag, ergebnis)
    if s is not None:
        bestreiten = (
            laufendes_bestreiten(inhalt.ereignisse, stichtag)
            if Merkmal.BESTRITTEN in s.merkmale
            else None
        )
        akte_status = StatusAusgabe(
            status=s.status,
            merkmale=sorted(s.merkmale),
            bestreiten=(
                None
                if bestreiten is None or bestreiten.datum is None
                else BestreitenAusgabe(
                    seit=bestreiten.datum,
                    umfang=(
                        bestreiten.umfang
                        if isinstance(bestreiten.umfang, Bestreitensumfang)
                        else None
                    ),
                    betrag=bestreiten.bestritten_betrag,
                )
            ),
            vergleichsangebot=_vergleichsangebot(inhalt.ereignisse, stichtag, s.merkmale),
            vergleich=_vergleich(inhalt, stichtag, s.merkmale, ergebnis),
            aufgaben=[
                AufgabeAusgabe(
                    typ=a.typ,
                    norm=a.norm,
                    faellig_ab=a.faellig_ab,
                    erledigt_am=a.erledigt_am,
                    information=a.information,
                )
                for a in s.aufgaben
            ],
            ausgeglichen_am=s.ausgeglichen_am,
            hinweise=list(s.hinweise),
            warnungen=list(s.warnungen),
        )
    if ergebnis is not None:
        berechnung = Berechnung(
            hauptforderung=ergebnis.hauptforderung,
            zinsen=ergebnis.zinsen,
            kosten=ergebnis.kosten,
            nebenforderung=ergebnis.nebenforderung,
            restschuld=ergebnis.gesamt,
            ueberzahlung=ergebnis.ueberzahlung,
            abschnitte=[
                AbschnittAusgabe(
                    bestandteil=a.bestandteil,
                    von=a.von,
                    bis=a.bis,
                    gruende=[g.value for g in a.gruende],
                    tage=a.tage,
                    tagesbasis=a.tagesbasis,
                    basis=a.basis,
                    basiszins=a.basiszins,
                    satz=a.satz,
                    zins=a.zins,
                )
                for a in ergebnis.abschnitte
            ],
        )

    p = inhalt.parameter
    vertreter_id = vertreter_am(inhalt.ereignisse, stichtag)
    return AkteDetail(
        stufe=stufe,
        id=inhalt.kopf.id,
        stichtag=stichtag,
        glaeubiger_id=inhalt.kopf.glaeubiger_id,
        glaeubiger_name=inhalt.kopf.glaeubiger_name,
        aktenzeichen=[_aktenzeichen(z, genannt) for z in inhalt.kopf.aktenzeichen],
        titel=[
            TitelAusgabe(
                id=t.id,
                art=t.art,
                stelle=t.stelle,
                land=t.land,
                aktenzeichen=t.aktenzeichen,
                erlassen_am=t.erlassen_am,
                nachweis=t.nachweis,
            )
            for t in inhalt.titel
        ],
        vertreter=genannt.get(vertreter_id) if vertreter_id is not None else None,
        eroeffnet_am=inhalt.kopf.eroeffnet_am,
        verbraucherdarlehen=inhalt.verbraucherdarlehen,
        oeffentlich_rechtlich=inhalt.kopf.oeffentlich_rechtlich,
        sprachmodell_andere=inhalt.kopf.sprachmodell_andere,
        parameter=Parameter(
            anrechnung=p.anrechnung,
            reihenfolge=list(p.reihenfolge) if p.reihenfolge is not None else None,
            tageszaehlung=p.tageszaehlung,
            zinsbeginn=p.zinsbeginn,
            zahltag=p.zahltag,
            teilung=p.teilung,
            teilungstage=sorted(p.teilungstage),
        ),
        bestandteile=[
            BestandteilAusgabe(
                kennung=b.kennung,
                art=b.art,
                betrag=b.betrag,
                entstanden_am=b.entstanden_am,
                faellig_am=b.faellig_am,
                kenntnis_am=b.kenntnis_am,
                zinsregeln=[
                    ZinsregelSchema(
                        typ=r.typ, ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz
                    )
                    for r in b.zinsregeln
                ],
                aufgeteilt_am=aufgeteilt_am,
                storniert_am=storniert_am,
            )
            for b, aufgeteilt_am, storniert_am in (
                *((b, None, None) for b in inhalt.bestandteile),
                *((b, tag, None) for b, tag in inhalt.aufgeteilt),
                *((b, None, tag) for b, tag in inhalt.storniert),
            )
        ],
        ereignisse=[
            EreignisAusgabe(
                id=e.id,
                typ=e.ereignis.typ,
                datum=e.ereignis.datum,
                uhrzeit=_uhrzeit_text(e.ereignis.uhrzeit),
                richtung=e.ereignis.richtung,
                art=e.ereignis.art,
                versaeumnisurteil=e.ereignis.versaeumnisurteil,
                bekanntgabe_am=e.ereignis.bekanntgabe_am,
                gericht_land=e.ereignis.gericht_land,
                # Bei einer Zahlung aus der Buchung, bei Vergleich und Erlass aus den Angaben
                # (E-58).
                betrag=e.betrag if e.betrag is not None else e.ereignis.betrag,
                rate=e.ereignis.rate,
                dr_aktenzeichen=e.ereignis.dr_aktenzeichen,
                gerichtsvollzieher=e.ereignis.gerichtsvollzieher,
                vertreter=(
                    genannt.get(e.ereignis.vertreter_id)
                    if e.ereignis.vertreter_id is not None
                    else None
                ),
                titel_id=e.ereignis.titel_id,
                umfang=e.ereignis.umfang,
                bestritten_betrag=e.ereignis.bestritten_betrag,
                von=e.ereignis.von,
                gueltig_bis=e.ereignis.gueltig_bis,
                zahlbar_bis=e.ereignis.zahlbar_bis,
                bestandteile=list(e.ereignis.bestandteile),
                storniert=e.storniert,
            )
            for e in inhalt.erfasst
        ],
        berechnung=berechnung,
        fristen=fristen,
        verjaehrung=verjaehrung,
        verjaehrung_ohne_behauptete_titel=verjaehrung_ohne,
        verjaehrung_pflichthinweis=PFLICHTHINWEIS,
        hinweis_oeffentlich_rechtlich=hinweis_oeffentlich,
        status=akte_status,
        fehlende_angaben=(
            [
                FehlendeAngabeAusgabe(
                    angabe=f.angabe,
                    bestandteil=f.bestandteil,
                    titel_id=f.titel_id,
                    ereignis_id=f.ereignis_id,
                )
                for f in fehlende_angaben(inhalt)
            ]
            if stand_uebernommen(inhalt.ereignisse)
            else None
        ),
        hinweise=hinweise,
        loeschung=loeschung,
        irrtuemlich=irrtum,
    )
