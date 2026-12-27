# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Konten unter ``/api/konten`` (Fachkonzept Kap. 4.5, 8, 11.1; E-68).

Ein Konto, das die Person nicht sieht, ergibt 404; eines, das sie nur mitliest, beim Ändern 403.
Antworten mit Daten landen in keinem Zwischenspeicher.
"""

import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from typing import Annotated, Final

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse

from app.kern.austausch import Blick, Teilzuordnung
from app.kern.import_ import (
    Format,
    ImportUngueltigError,
    ProfilUnbekanntError,
    lies_datei,
    lies_salden,
    profil,
)
from app.kern.ledger import LedgerError
from app.kern.texte import TextNichtLesbarError
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.konten.api.schemas import (
    AbweichungAusgabe,
    BankkontoAusgabe,
    BankkontoEingabe,
    BudgetEingabe,
    Dublettenbestaetigung,
    Dublettenentscheidung,
    GegenumsatzAusgabe,
    GemeinsameKategorie,
    ImportvorschauAusgabe,
    KategorieAenderung,
    KategorieAusgabe,
    KategorieEingabe,
    KontoAngelegt,
    KontoimportAusgabe,
    LagebildAusgabe,
    MonatsuebersichtAusgabe,
    OffenerVorschlag,
    OhneKursAusgabe,
    QuellenzieleAusgabe,
    RegelAusgabe,
    RegelEingabe,
    RegelnAngewendet,
    RegelnAnwenden,
    RegelReihenfolge,
    TagesfrageAusgabe,
    UmbuchungEingabe,
    UmsatzAusgabe,
    UmsatzEingabe,
    UmsatzKategorien,
    UmsatzlisteAusgabe,
    UmsatzNotiz,
    Umsatzsuche,
    VerknuepfungEingabe,
    Vorschlagssuche,
    WaehrungPasstNicht,
    ZahlungsvorschlagAusgabe,
    ZuordnungsvorschlaegeAusgabe,
)
from app.module.konten.auszug import Auszug
from app.module.konten.einlesen import (
    bestaetige_dubletten,
    importe,
    lies_ein,
    nimm_zurueck,
    uebernimm_stand,
    zeige_vorschau,
)
from app.module.konten.fehler import (
    EingabeUngueltigError,
    KeinRechtError,
    NichtMoeglichError,
    UnbekanntError,
    WaehrungPasstNichtError,
)
from app.module.konten.kategorien import (
    Kategorieteil,
    Regelangaben,
    aendere_kategorie,
    aendere_regel,
    kategorienliste,
    lege_kategorie_an,
    lege_regel_an,
    loesche_kategorie,
    loesche_regel,
    ordne_regeln,
    regelliste,
    wende_an,
)
from app.module.konten.konten import (
    Kontoangaben,
    aendere_bankkonto,
    kontenliste,
    lege_bankkonto_an,
)
from app.module.konten.monat import monatsuebersicht, setze_budget
from app.module.konten.umsaetze import (
    SEITE,
    Umsatzangaben,
    Umsatzdaten,
    Umsatzfilter,
    aendere_notiz,
    bilde_umbuchung,
    entscheide_dublette,
    erfasse_umsatz,
    korrigiere_umsatz,
    lies_umsaetze,
    loese_zuordnung,
    setze_kategorie_fuer,
    setze_kategorien,
    storniere_umsatz,
    umsatzliste,
    verknuepfe_umsatz,
)
from app.module.konten.verknuepfung import (
    Gebuehr,
    Gegenumsatz,
    Quellenvorschlag,
    Vorschlaege,
    offene_vorschlaege,
    vorschlaege_fuer,
    zuordnungen,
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
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Nicht gefunden. Lade die Seite neu.",
        ) from fehler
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


def _ausgabe(blick: Blick, umsaetze: Sequence[Umsatzdaten]) -> list[UmsatzAusgabe]:
    art = zuordnungen(blick, [(u.id, u.betrag) for u in umsaetze])
    return [
        UmsatzAusgabe.model_validate(
            asdict(u) | {"zuordnung": asdict(art[u.id]) if u.id in art else None}
        )
        for u in umsaetze
    ]


def _umsatzangaben(eingabe: UmsatzEingabe) -> Umsatzangaben:
    angaben = dict(eingabe)
    del angaben["im_stand_enthalten"]
    return Umsatzangaben(**angaben)


@router.post("/umsaetze/suche")
def liste_umsaetze(eingabe: Umsatzsuche, blick: BlickAbh) -> UmsatzlisteAusgabe:
    """Umsätze aller sichtbaren Konten, der jüngste zuerst, ohne stornierte und Dubletten."""
    liste = umsatzliste(
        blick.session,
        person=blick.person,
        bund=blick.bund,
        filter_=Umsatzfilter(
            konto_id=eingabe.konto_id,
            import_id=eingabe.import_id,
            von=eingabe.von,
            bis=eingabe.bis,
            suche=eingabe.suche,
            staende=eingabe.staende,
            kategorie_id=eingabe.kategorie_id,
            ohne_kategorie=eingabe.ohne_kategorie,
            zugehoerigkeit=eingabe.zugehoerigkeit,
        ),
        seite=eingabe.seite,
    )
    return UmsatzlisteAusgabe(
        umsaetze=_ausgabe(blick, liste.umsaetze),
        anzahl=liste.anzahl,
        je_seite=SEITE,
        waehrung=liste.waehrung,
        eingaenge=liste.eingaenge,
        ausgaenge=liste.ausgaenge,
        umgerechnet=liste.umgerechnet,
        ohne_kurs=[OhneKursAusgabe(**asdict(o)) for o in liste.ohne_kurs],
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
                angaben=_umsatzangaben(eingabe),
                im_stand_enthalten=eingabe.im_stand_enthalten,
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
                angaben=_umsatzangaben(eingabe),
                im_stand_enthalten=eingabe.im_stand_enthalten,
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


@router.put("/umsaetze/{umsatz_id}/kategorien", status_code=status.HTTP_204_NO_CONTENT)
def setze_kategorien_eines_umsatzes(
    umsatz_id: uuid.UUID, eingabe: UmsatzKategorien, blick: BlickAbh
) -> None:
    """Kategorien ersetzen; mehrere teilen den Umsatz auf."""
    with _fachfehler():
        setze_kategorien(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            teile=[Kategorieteil(t.kategorie_id, t.betrag) for t in eingabe.teile],
        )


@router.put("/umsaetze/kategorie", status_code=status.HTTP_204_NO_CONTENT)
def setze_eine_kategorie_fuer_mehrere(eingabe: GemeinsameKategorie, blick: BlickAbh) -> None:
    """Mehreren Umsätzen dieselbe Kategorie geben, ganz oder gar nicht."""
    with _fachfehler():
        setze_kategorie_fuer(
            blick.session,
            person=blick.person,
            umsatz_ids=eingabe.umsatz_ids,
            kategorie_id=eingabe.kategorie_id,
        )


# --- Zuordnung --------------------------------------------------------------------------------


def _zahlungsvorschlag(vorschlag: Quellenvorschlag) -> ZahlungsvorschlagAusgabe:
    v = vorschlag.vorschlag
    return ZahlungsvorschlagAusgabe(
        quelle=vorschlag.quelle,
        quelle_name=vorschlag.quelle_name,
        ziel=v.ziel.kennung,
        bezeichnung=v.ziel.bezeichnung,
        gruende=list(v.gruende),
        empfohlen=v.empfohlen,
        buchung_id=v.buchung_id,
    )


def _gegenumsatz(gegen: Gegenumsatz) -> GegenumsatzAusgabe:
    return GegenumsatzAusgabe.model_validate(asdict(gegen))


@router.get("/vorschlaege")
def liste_vorschlaege(blick: BlickAbh) -> list[OffenerVorschlag]:
    """Umsätze ohne Kategorie, die eindeutig zu einer Zahlung oder Umbuchung gehören könnten."""
    offene = offene_vorschlaege(blick)
    umsaetze = _ausgabe(blick, lies_umsaetze(blick, [v.umsatz_id for v in offene]))
    return [
        OffenerVorschlag(
            umsatz=umsatz,
            umbuchungen=[_gegenumsatz(g) for g in v.umbuchungen],
            zahlungen=[_zahlungsvorschlag(z) for z in v.zahlungen],
        )
        for umsatz, v in zip(umsaetze, offene, strict=True)
    ]


@router.get("/umsaetze/{umsatz_id}/vorschlaege")
def lies_vorschlaege(umsatz_id: uuid.UUID, blick: BlickAbh) -> ZuordnungsvorschlaegeAusgabe:
    """Wozu ein eigener Umsatz gehören könnte, und alles, was von Hand wählbar ist."""
    with _fachfehler():
        return _vorschlaege(vorschlaege_fuer(blick, umsatz_id))


@router.post("/umsaetze/{umsatz_id}/vorschlaege")
def lies_vorschlaege_mit_euro_betrag(
    umsatz_id: uuid.UUID, eingabe: Vorschlagssuche, blick: BlickAbh
) -> ZuordnungsvorschlaegeAusgabe:
    """Vorschläge zu einem Umsatz in fremder Währung mit dem Betrag laut Abrechnung. Er steht im
    Körper, weil Beträge nicht in Protokolle gehören."""
    with _fachfehler():
        return _vorschlaege(vorschlaege_fuer(blick, umsatz_id, eingabe.euro_betrag))


def _vorschlaege(v: Vorschlaege) -> ZuordnungsvorschlaegeAusgabe:
    return ZuordnungsvorschlaegeAusgabe(
        umbuchungen=[_gegenumsatz(g) for g in v.umbuchungen],
        zahlungen=[_zahlungsvorschlag(z) for z in v.zahlungen],
        ziele=[QuellenzieleAusgabe.model_validate(asdict(q)) for q in v.ziele],
    )


@router.post("/umsaetze/{umsatz_id}/verknuepfung", status_code=status.HTTP_204_NO_CONTENT)
def verknuepfe_einen_umsatz(
    umsatz_id: uuid.UUID, eingabe: VerknuepfungEingabe, blick: BlickAbh
) -> None:
    """Umsatz bestätigt einem anderen Modul zuordnen, etwa als Zahlung auf eine Akte."""
    with _fachfehler():
        verknuepfe_umsatz(
            blick,
            umsatz_id=umsatz_id,
            quelle=eingabe.quelle,
            teile=[Teilzuordnung(t.ziel, t.betrag, t.buchung_id) for t in eingabe.teile],
            euro_betrag=eingabe.euro_betrag,
        )


@router.post("/umsaetze/{umsatz_id}/umbuchung", status_code=status.HTTP_204_NO_CONTENT)
def bilde_eine_umbuchung(umsatz_id: uuid.UUID, eingabe: UmbuchungEingabe, blick: BlickAbh) -> None:
    """Zwei eigene Umsätze bestätigt als Umbuchung verknüpfen, bei verschiedenen Währungen als
    Umtausch."""
    gebuehr = eingabe.gebuehr
    with _fachfehler():
        bilde_umbuchung(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            gegenumsatz_id=eingabe.gegenumsatz_id,
            gebuehr=None if gebuehr is None else Gebuehr(gebuehr.betrag, gebuehr.kategorie_id),
        )


@router.delete("/umsaetze/{umsatz_id}/zuordnung", status_code=status.HTTP_204_NO_CONTENT)
def loese_eine_zuordnung(umsatz_id: uuid.UUID, blick: BlickAbh) -> None:
    """Verknüpfung oder Umbuchung lösen; eine Zahlung im anderen Modul bleibt."""
    with _fachfehler():
        loese_zuordnung(blick.session, person=blick.person, umsatz_id=umsatz_id)


# --- Kategorien, Regeln, Monatsübersicht ------------------------------------------------------


@router.get("/kategorien")
def liste_kategorien(blick: BlickAbh) -> list[KategorieAusgabe]:
    """Eigene Kategorien, Einnahmen zuerst, dann nach Name; auch ausgeblendete."""
    return [
        KategorieAusgabe.model_validate(asdict(k))
        for k in kategorienliste(blick.session, person=blick.person, bund=blick.bund)
    ]


@router.post("/kategorien", status_code=status.HTTP_201_CREATED)
def neue_kategorie(eingabe: KategorieEingabe, blick: BlickAbh) -> KontoAngelegt:
    with _fachfehler():
        return KontoAngelegt(
            id=lege_kategorie_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                name=eingabe.name,
                richtung=eingabe.richtung,
            )
        )


@router.put("/kategorien/{kategorie_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_eine_kategorie(
    kategorie_id: uuid.UUID, eingabe: KategorieAenderung, blick: BlickAbh
) -> None:
    with _fachfehler():
        aendere_kategorie(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            kategorie_id=kategorie_id,
            name=eingabe.name,
            ausgeblendet=eingabe.ausgeblendet,
        )


@router.delete("/kategorien/{kategorie_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_eine_kategorie(kategorie_id: uuid.UUID, blick: BlickAbh) -> None:
    """Mit ihren Regeln und Budgets löschen; steht sie an Umsätzen, 409."""
    with _fachfehler():
        loesche_kategorie(blick.session, person=blick.person, kategorie_id=kategorie_id)


@router.put("/kategorien/{kategorie_id}/budget", status_code=status.HTTP_204_NO_CONTENT)
def setze_ein_budget(kategorie_id: uuid.UUID, eingabe: BudgetEingabe, blick: BlickAbh) -> None:
    """Monatsbudget ab einem Monat setzen oder beenden; frühere Monate bleiben."""
    with _fachfehler():
        setze_budget(
            blick.session,
            person=blick.person,
            kategorie_id=kategorie_id,
            ab_monat=eingabe.ab_monat,
            monatsbetrag=eingabe.monatsbetrag,
        )


@router.get("/regeln")
def liste_regeln(blick: BlickAbh) -> list[RegelAusgabe]:
    """Eigene Regeln in ihrer Reihenfolge; die erste passende gilt."""
    return [
        RegelAusgabe.model_validate(asdict(r))
        for r in regelliste(blick.session, person=blick.person, bund=blick.bund)
    ]


@router.post("/regeln", status_code=status.HTTP_201_CREATED)
def neue_regel(eingabe: RegelEingabe, blick: BlickAbh) -> KontoAngelegt:
    with _fachfehler():
        return KontoAngelegt(
            id=lege_regel_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                angaben=Regelangaben(**dict(eingabe)),
            )
        )


@router.put("/regeln/reihenfolge", status_code=status.HTTP_204_NO_CONTENT)
def ordne_alle_regeln(eingabe: RegelReihenfolge, blick: BlickAbh) -> None:
    with _fachfehler():
        ordne_regeln(blick.session, person=blick.person, regel_ids=eingabe.regel_ids)


@router.post("/regeln/anwendung")
def wende_regeln_an(eingabe: RegelnAnwenden, blick: BlickAbh) -> RegelnAngewendet:
    """Allen passenden Umsätzen ohne Kategorie ihre Kategorie geben, auf Wunsch der Person."""
    with _fachfehler():
        return RegelnAngewendet(
            zugeordnet=wende_an(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                regel_id=eingabe.regel_id,
            )
        )


@router.put("/regeln/{regel_id}", status_code=status.HTTP_204_NO_CONTENT)
def aendere_eine_regel(regel_id: uuid.UUID, eingabe: RegelEingabe, blick: BlickAbh) -> None:
    with _fachfehler():
        aendere_regel(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            regel_id=regel_id,
            angaben=Regelangaben(**dict(eingabe)),
        )


@router.delete("/regeln/{regel_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_eine_regel(regel_id: uuid.UUID, blick: BlickAbh) -> None:
    with _fachfehler():
        loesche_regel(blick.session, person=blick.person, regel_id=regel_id)


@router.get("/monat")
def lies_monat(
    blick: BlickAbh,
    stichtag: Annotated[date | None, Query(description="Tag im Monat; Vorgabe heute")] = None,
) -> MonatsuebersichtAusgabe:
    """Einnahmen und Ausgaben der eigenen Konten je Kategorie, mit Vormonat und Budget."""
    return MonatsuebersichtAusgabe.model_validate(
        asdict(
            monatsuebersicht(
                blick.session, person=blick.person, bund=blick.bund, monat=stichtag or heute()
            )
        )
    )


# --- Importe ----------------------------------------------------------------------------------


def _auszug(
    daten: Annotated[bytes, Body(media_type="application/octet-stream")],
    blick: BlickAbh,
    dateiformat: Annotated[Format, Query()],
    profil_id: Annotated[uuid.UUID | None, Query(description="Nur bei CSV")] = None,
    im_stand_enthalten: Annotated[
        bool | None,
        Query(description="Antwort auf die Frage der Vorschau zum Tag des bekannten Stands"),
    ] = None,
    stand_uebernehmen: Annotated[
        bool, Query(description="Schlusssaldo der Datei als bekannten Stand eintragen")
    ] = False,
) -> Auszug:
    """Hochgeladene Datei lesen, nur im Speicher."""
    if len(daten) > HOECHSTGROESSE:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "Die Datei ist größer als 10 MiB. Teile den Zeitraum auf mehrere Dateien auf.",
        )
    if (dateiformat is Format.CSV) != (profil_id is not None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Wähle für eine CSV-Datei ein CSV-Profil, für CAMT.053 keins.",
        )
    gewaehlt = None
    if profil_id is not None:
        try:
            gewaehlt = profil(blick.session, blick.person.haushalt_id, profil_id)
        except ProfilUnbekanntError as fehler:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "Das CSV-Profil gibt es nicht mehr. Wähle ein anderes.",
            ) from fehler
    with _fachfehler():
        umsaetze = lies_datei(daten, dateiformat, gewaehlt)
        return Auszug(
            umsaetze=umsaetze,
            dateiformat=dateiformat,
            salden=lies_salden(daten, dateiformat, umsaetze),
            im_stand_enthalten=im_stand_enthalten,
            stand_uebernehmen=stand_uebernehmen,
        )


AuszugAbh = Annotated[Auszug, Depends(_auszug)]


@router.post("/bankkonten/{konto_id}/importe", status_code=status.HTTP_201_CREATED)
def importiere_auszug(konto_id: uuid.UUID, auszug: AuszugAbh, blick: BlickAbh) -> KontoAngelegt:
    """Kontoauszug einlesen: Alle Zeilen werden Umsätze, die Datei wird nicht aufbewahrt."""
    with _fachfehler():
        return KontoAngelegt(
            id=lies_ein(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                konto_id=konto_id,
                auszug=auszug,
            )
        )


@router.post(
    "/bankkonten/{konto_id}/importe/vorschau",
    response_model=ImportvorschauAusgabe,
    responses={status.HTTP_409_CONFLICT: {"model": WaehrungPasstNicht}},
)
def zeige_importvorschau(
    konto_id: uuid.UUID, auszug: AuszugAbh, blick: BlickAbh
) -> ImportvorschauAusgabe | JSONResponse:
    """Was das Einlesen ändern würde: Zeitraum, Beginn, Anfangsbestand, Stand heute und der
    Vergleich mit den Salden der Datei. Gespeichert wird nichts.

    Passt die Währung der Datei nicht, nennt die Antwort sie, damit die Oberfläche ein Konto in
    dieser Währung anbieten kann.
    """
    try:
        with _fachfehler():
            plan = zeige_vorschau(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                konto_id=konto_id,
                auszug=auszug,
            )
    except HTTPException as fehler:
        if not isinstance(fehler.__cause__, WaehrungPasstNichtError):
            raise
        antwort = WaehrungPasstNicht(
            detail=str(fehler.__cause__), waehrungen=list(fehler.__cause__.waehrungen)
        )
        return JSONResponse(
            antwort.model_dump(), status.HTTP_409_CONFLICT, {"Cache-Control": "no-store"}
        )
    schluss = auszug.salden.schlusssaldo
    return ImportvorschauAusgabe(
        waehrung=plan.waehrung,
        zeilen=len(plan.zeilen),
        moegliche_dubletten=plan.moegliche_dubletten,
        von=plan.von,
        bis=plan.bis,
        vorher=LagebildAusgabe.model_validate(plan.vorher),
        nachher=LagebildAusgabe.model_validate(plan.nachher),
        frage=None if plan.frage is None else TagesfrageAusgabe.model_validate(plan.frage),
        schlusssaldo=None if schluss is None else schluss.betrag,
        schlusssaldo_am=None if schluss is None else schluss.tag,
        abweichung=(
            None if plan.abweichung is None else AbweichungAusgabe.model_validate(plan.abweichung)
        ),
        saldo_hinweis=auszug.salden.hinweis,
    )


@router.get("/bankkonten/{konto_id}/importe")
def liste_importe(konto_id: uuid.UUID, blick: BlickAbh) -> list[KontoimportAusgabe]:
    """Importe des Kontos mit dem Vergleich von Schlusssaldo und berechnetem Stand."""
    with _fachfehler():
        return [
            KontoimportAusgabe.model_validate(asdict(i))
            for i in importe(blick.session, person=blick.person, konto_id=konto_id)
        ]


@router.post("/importe/{import_id}/dubletten", status_code=status.HTTP_204_NO_CONTENT)
def bestaetige_die_dubletten(
    import_id: uuid.UUID, eingabe: Dublettenbestaetigung, blick: BlickAbh
) -> None:
    """Zeilen, die einem Umsatz aus einem anderen Import gleichen, zusammen als doppelt
    bestätigen (Kap. 8)."""
    with _fachfehler():
        bestaetige_dubletten(
            blick.session, person=blick.person, import_id=import_id, anzahl=eingabe.anzahl
        )


@router.post("/importe/{import_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def nimm_einen_import_zurueck(import_id: uuid.UUID, blick: BlickAbh) -> None:
    """Alle Umsätze eines Imports stornieren."""
    with _fachfehler():
        nimm_zurueck(blick.session, person=blick.person, import_id=import_id)


@router.post("/importe/{import_id}/stand", status_code=status.HTTP_204_NO_CONTENT)
def uebernimm_den_stand(import_id: uuid.UUID, blick: BlickAbh) -> None:
    """Schlusssaldo eines Imports als bekannten Stand des Kontos eintragen (Kap. 8, E-76)."""
    with _fachfehler():
        uebernimm_stand(blick.session, person=blick.person, import_id=import_id)
