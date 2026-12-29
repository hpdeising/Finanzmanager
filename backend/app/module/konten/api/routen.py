# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Moduls Konten unter ``/api/konten`` (Fachkonzept Kap. 4.5, 8, 11.1; E-68).

Ein Konto, das die Person nicht sieht, ergibt 404; eines, das sie nur mitliest, beim Ändern 403.
Antworten mit Daten landen in keinem Zwischenspeicher.
"""

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, status

from app.kern.austausch import Blick, Teilzuordnung
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.zeit import heute
from app.module.konten.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.konten.api.schemas import (
    BankkontoAusgabe,
    BankkontoEingabe,
    BudgetEingabe,
    Dublettenentscheidung,
    EntwicklungAusgabe,
    EntwicklungEingabe,
    GegenumsatzAusgabe,
    GemeinsameKategorie,
    KategorieAenderung,
    KategorieAusgabe,
    KategorieEingabe,
    KontoAngelegt,
    MonatsuebersichtAusgabe,
    OffenerVorschlag,
    OhneKursAusgabe,
    QuellenzieleAusgabe,
    RegelAusgabe,
    RegelEingabe,
    RegelnAngewendet,
    RegelnAnwenden,
    RegelReihenfolge,
    UmbuchungEingabe,
    UmsatzAusgabe,
    UmsatzAuswahl,
    UmsatzEingabe,
    UmsatzKategorien,
    UmsatzlisteAusgabe,
    UmsatzNotiz,
    Umsatzsuche,
    VerknuepfungEingabe,
    Vorschlagssuche,
    ZahlungsvorschlagAusgabe,
    ZinsmonatAusgabe,
    ZuordnungsvorschlaegeAusgabe,
)
from app.module.konten.entwicklung import entwicklung
from app.module.konten.gegenseiten import ordne_neue_ein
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
    ordne_als_umschichtung_ein,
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


router = APIRouter(prefix=PFAD, tags=["konten"], dependencies=[Depends(ohne_zwischenspeicher)])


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
    with fachfehler():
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
    with fachfehler():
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


@router.post("/bankkonten/{konto_id}/entwicklung")
def lies_entwicklung(
    konto_id: uuid.UUID, eingabe: EntwicklungEingabe, blick: BlickAbh
) -> EntwicklungAusgabe:
    """Ein- und Auszahlungen, Zinsen und Gebühren eines Geldmarktfonds und bei fremder Währung der
    Einfluss des Wechselkurses; gespeichert wird nichts."""
    with fachfehler():
        return EntwicklungAusgabe.model_validate(
            entwicklung(
                blick.session,
                person=blick.person,
                konto_id=konto_id,
                zeitraum=eingabe.zeitraum,
                stichtag=heute(),
            )
        )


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
        zinsmonate=[ZinsmonatAusgabe(**asdict(z)) for z in liste.zinsmonate],
        anzahl=liste.anzahl,
        eintraege=liste.eintraege,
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
    with fachfehler():
        neu = erfasse_umsatz(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            konto_id=konto_id,
            angaben=_umsatzangaben(eingabe),
            im_stand_enthalten=eingabe.im_stand_enthalten,
        )
        ordne_neue_ein(blick.session, person=blick.person, bund=blick.bund, umsatz_id=neu)
        return KontoAngelegt(id=neu)


@router.post("/umsaetze/{umsatz_id}/korrektur", status_code=status.HTTP_201_CREATED)
def korrigiere_einen_umsatz(
    umsatz_id: uuid.UUID, eingabe: UmsatzEingabe, blick: BlickAbh
) -> KontoAngelegt:
    """Umsatz stornieren und mit den neuen Angaben erfassen; liefert die neue ID."""
    with fachfehler():
        neu = korrigiere_umsatz(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            umsatz_id=umsatz_id,
            angaben=_umsatzangaben(eingabe),
            im_stand_enthalten=eingabe.im_stand_enthalten,
        )
        ordne_neue_ein(blick.session, person=blick.person, bund=blick.bund, umsatz_id=neu)
        return KontoAngelegt(id=neu)


@router.post("/umsaetze/{umsatz_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def storniere_einen_umsatz(umsatz_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
        storniere_umsatz(blick.session, person=blick.person, umsatz_id=umsatz_id)


@router.post("/umsaetze/{umsatz_id}/dublette", status_code=status.HTTP_204_NO_CONTENT)
def entscheide_eine_dublette(
    umsatz_id: uuid.UUID, eingabe: Dublettenentscheidung, blick: BlickAbh
) -> None:
    """Mögliche Dublette bestätigen oder als eigenen Umsatz buchen (Kap. 8)."""
    with fachfehler():
        entscheide_dublette(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            ist_dublette=eingabe.ist_dublette,
        )
        if not eingabe.ist_dublette:
            ordne_neue_ein(blick.session, person=blick.person, bund=blick.bund, umsatz_id=umsatz_id)


@router.put("/umsaetze/{umsatz_id}/notiz", status_code=status.HTTP_204_NO_CONTENT)
def setze_notiz(umsatz_id: uuid.UUID, eingabe: UmsatzNotiz, blick: BlickAbh) -> None:
    with fachfehler():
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
    with fachfehler():
        setze_kategorien(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            teile=[Kategorieteil(t.kategorie_id, t.betrag) for t in eingabe.teile],
        )


@router.put("/umsaetze/kategorie", status_code=status.HTTP_204_NO_CONTENT)
def setze_eine_kategorie_fuer_mehrere(eingabe: GemeinsameKategorie, blick: BlickAbh) -> None:
    """Mehreren Umsätzen dieselbe Kategorie geben, ganz oder gar nicht."""
    with fachfehler():
        setze_kategorie_fuer(
            blick.session,
            person=blick.person,
            umsatz_ids=eingabe.umsatz_ids,
            kategorie_id=eingabe.kategorie_id,
        )


@router.put("/umsaetze/umschichtung", status_code=status.HTTP_204_NO_CONTENT)
def ordne_als_umschichtung(eingabe: UmsatzAuswahl, blick: BlickAbh) -> None:
    """Umsätze als Geld auf ein oder von einem Konto einordnen, das nicht im Programm steht, alle
    oder keinen (Kap. 5.10)."""
    with fachfehler():
        ordne_als_umschichtung_ein(
            blick.session, person=blick.person, umsatz_ids=eingabe.umsatz_ids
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
    with fachfehler():
        return _vorschlaege(vorschlaege_fuer(blick, umsatz_id))


@router.post("/umsaetze/{umsatz_id}/vorschlaege")
def lies_vorschlaege_mit_euro_betrag(
    umsatz_id: uuid.UUID, eingabe: Vorschlagssuche, blick: BlickAbh
) -> ZuordnungsvorschlaegeAusgabe:
    """Vorschläge zu einem Umsatz in fremder Währung mit dem Betrag laut Abrechnung. Er steht im
    Körper, weil Beträge nicht in Protokolle gehören."""
    with fachfehler():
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
    with fachfehler():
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
    with fachfehler():
        bilde_umbuchung(
            blick.session,
            person=blick.person,
            umsatz_id=umsatz_id,
            gegenumsatz_id=eingabe.gegenumsatz_id,
            gebuehr=None if gebuehr is None else Gebuehr(gebuehr.betrag, gebuehr.kategorie_id),
        )


@router.delete("/umsaetze/{umsatz_id}/zuordnung", status_code=status.HTTP_204_NO_CONTENT)
def loese_eine_zuordnung(umsatz_id: uuid.UUID, blick: BlickAbh) -> None:
    """Verknüpfung, Umbuchung oder Umschichtung lösen; eine Zahlung im anderen Modul bleibt."""
    with fachfehler():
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
    with fachfehler():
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
    with fachfehler():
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
    with fachfehler():
        loesche_kategorie(blick.session, person=blick.person, kategorie_id=kategorie_id)


@router.put("/kategorien/{kategorie_id}/budget", status_code=status.HTTP_204_NO_CONTENT)
def setze_ein_budget(kategorie_id: uuid.UUID, eingabe: BudgetEingabe, blick: BlickAbh) -> None:
    """Monatsbudget ab einem Monat setzen oder beenden; frühere Monate bleiben."""
    with fachfehler():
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
    with fachfehler():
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
    with fachfehler():
        ordne_regeln(blick.session, person=blick.person, regel_ids=eingabe.regel_ids)


@router.post("/regeln/anwendung")
def wende_regeln_an(eingabe: RegelnAnwenden, blick: BlickAbh) -> RegelnAngewendet:
    """Alle passenden Umsätze ohne Kategorie einordnen, auf Wunsch der Person."""
    with fachfehler():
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
    with fachfehler():
        aendere_regel(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            regel_id=regel_id,
            angaben=Regelangaben(**dict(eingabe)),
        )


@router.delete("/regeln/{regel_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_eine_regel(regel_id: uuid.UUID, blick: BlickAbh) -> None:
    with fachfehler():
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
