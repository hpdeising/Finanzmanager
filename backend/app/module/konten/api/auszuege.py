# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen der Kontoauszüge und Unterkonten unter ``/api/konten`` (Fachkonzept Kap. 5.10, 8, 11.1;
E-68, E-78).

Datei, Namen und Entscheidungen stehen im Inhalt der Anfrage, nie in ihrer URL, damit sie in keinem
Protokoll landen. Die Datei wird nicht gespeichert.
"""

import uuid
from dataclasses import asdict
from typing import Final

from fastapi import APIRouter, Depends, HTTPException, status

from app.kern.austausch import Blick
from app.kern.import_ import Importdatei, ProfilUnbekanntError, oeffne, profil
from app.kern.web.abhaengigkeiten import BlickAbh
from app.module.konten.api.auszuege_schemas import (
    OFFENE_HOECHSTENS,
    EingelesenesKonto,
    FehlerzeileAusgabe,
    KontoauszugEingabe,
    KontoauszugEingelesen,
    KontoauszugErkannt,
    KontoauszugErkennen,
    KontoauszugVorschau,
    KontoplanAusgabe,
    KontoVorschau,
    OffeneZeile,
    TopfaufteilungAusgabe,
    TopfaufteilungEingabe,
    TopfstandAusgabe,
    TopfVorschau,
    TopfvorschlagAusgabe,
    UebergangenAusgabe,
    UmsaetzeVerschieben,
    Verschoben,
    VerteilungAusgabe,
    VerteilungEingabe,
)
from app.module.konten.api.fehler import fachfehler, ohne_zwischenspeicher
from app.module.konten.api.gegenseiten_schemas import GegenseitenvorschlagAusgabe
from app.module.konten.api.schemas import (
    AbweichungAusgabe,
    Dublettenbestaetigung,
    KontoimportAusgabe,
    LagebildAusgabe,
    TagesfrageAusgabe,
)
from app.module.konten.auszug.datei import Neu, Ort
from app.module.konten.auszug.einlesen import lies_ein, zeige_vorschau
from app.module.konten.auszug.erkennung import Entscheidung, Erkannt, GenannterStand, Wahl
from app.module.konten.auszug.plan import Auszug, Kontoplan, Plan
from app.module.konten.auszug.rechnung import Art
from app.module.konten.auszug.vorlagen import erkenne_format, lies_auszug
from app.module.konten.importe import bestaetige_dubletten, importe, nimm_zurueck, uebernimm_stand
from app.module.konten.konten import eigenes_konto
from app.module.konten.stand import gruppe_von
from app.module.konten.toepfe import (
    letzter_umsatztag,
    schlage_aufteilung_vor,
    teile_auf,
    verschiebe,
    verteile,
)

PFAD: Final = "/api/konten"
HOECHSTGROESSE: Final = 10 * 1024 * 1024

router = APIRouter(prefix=PFAD, tags=["konten"], dependencies=[Depends(ohne_zwischenspeicher)])


# --- Einlesen -----------------------------------------------------------------------------------


def _daten(eingabe: KontoauszugErkennen) -> Importdatei:
    """Raises:
    ImportUngueltigError: bei einer Excel-Datei, die sich nicht lesen lässt.
    """
    if len(eingabe.datei) > HOECHSTGROESSE:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "Die Datei ist größer als 10 MiB. Teile den Zeitraum auf mehrere Dateien auf.",
        )
    return oeffne(eingabe.datei, eingabe.blatt)


def _auszug(blick: Blick, eingabe: KontoauszugEingabe) -> Auszug:
    """Hochgeladene Datei lesen, nur im Speicher."""
    gewaehlt = None
    if eingabe.profil_id is not None:
        try:
            gewaehlt = profil(blick.session, blick.person.haushalt_id, eingabe.profil_id)
        except ProfilUnbekanntError as fehler:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "Das CSV-Profil gibt es nicht mehr. Wähle ein anderes.",
            ) from fehler
    return Auszug(
        datei=lies_auszug(_daten(eingabe), gewaehlt),
        konto_id=eingabe.konto_id,
        entscheidungen={
            e.nummer: Entscheidung(
                wahl=e.wahl,
                name=e.name,
                waehrung=e.waehrung,
                konto_id=e.konto_id,
                mit=e.mit,
                im_stand_enthalten=e.im_stand_enthalten,
                stand_uebernehmen=e.stand_uebernehmen,
                bekannter_stand=(
                    None
                    if e.bekannter_stand is None
                    else GenannterStand(e.bekannter_stand.tag, e.bekannter_stand.betrag)
                ),
            )
            for e in eingabe.entscheidungen
        },
        zeilen_in={
            z.zeile: z.topf_id if z.topf_nummer is None else z.topf_nummer for z in eingabe.zeilen
        },
        topfstaende={
            ziel: t.stand
            for t in eingabe.topfstaende
            if (ziel := t.topf_id if t.topf_nummer is None else t.topf_nummer) is not None
        },
        gegenseiten=tuple(g.als_wahl() for g in eingabe.gegenseiten),
        trotz_luecken=eingabe.trotz_luecken,
        nochmal=eingabe.nochmal,
    )


@router.post("/auszuege/erkennen")
def erkenne_einen_auszug(eingabe: KontoauszugErkennen, blick: BlickAbh) -> KontoauszugErkannt:
    """Welches Format die Datei hat; gespeichert wird nichts."""
    del blick  # nur für Angemeldete
    with fachfehler():
        return KontoauszugErkannt(format=erkenne_format(_daten(eingabe)))


@router.post("/auszuege/vorschau")
def vorschau_eines_auszugs(eingabe: KontoauszugEingabe, blick: BlickAbh) -> KontoauszugVorschau:
    """Welche Konten und Töpfe die Datei enthält und was sich an ihnen ändern würde. Gespeichert
    wird nichts."""
    with fachfehler():
        auszug = _auszug(blick, eingabe)
        plan = zeige_vorschau(blick.session, person=blick.person, bund=blick.bund, auszug=auszug)
    datei = plan.datei
    return KontoauszugVorschau(
        format=datei.format,
        konten=[_konto(plan, auszug, k) for k in plan.erkennung.konten],
        umbuchungen=sum(not p.umtausch for p in plan.paare),
        umtausche=sum(p.umtausch for p in plan.paare),
        gegenseiten=[GegenseitenvorschlagAusgabe.aus(v) for v in plan.gegenseiten.vorschlaege],
        eingeordnet=_eingeordnet(plan),
        uebergangen=[UebergangenAusgabe(**asdict(u)) for u in datei.uebergangen],
        fehler=[FehlerzeileAusgabe(nummer=f.nummer, fehler=f.fehler) for f in datei.fehler],
        luecken=list(datei.luecken),
    )


def _eingeordnet(plan: Plan) -> int:
    """Neue Umschichtungen nach früheren Antworten, ohne die, deren andere Seite schon da ist."""
    jetzt = {w.kennung for w in plan.gegenseiten.wahlen}
    verbunden = {s.platz for p in plan.paare for s in (p.abgang, p.zugang)}
    return sum(
        kennung not in jetzt and nummer not in verbunden
        for nummer, kennung in plan.gegenseiten.neue.items()
    )


def _konto(plan: Plan, auszug: Auszug, konto: Erkannt) -> KontoVorschau:
    kennung = konto.kennung
    kontoplan = next((p for p in plan.konten if p.erkannt == konto), None)
    unter = konto.hauptkonto
    return KontoVorschau(
        nummer=konto.nummer,
        in_datei=kennung.produkt or kennung.iban or kennung.nummer,
        waehrung=konto.waehrung,
        waehrung_waehlbar=kennung.waehrung is None,
        weg=konto.weg,
        wahl=konto.wahl,
        konto_id=konto.ort if isinstance(konto.ort, uuid.UUID) else None,
        name=konto.name,
        art=konto.art,
        unter_nummer=unter.nummer if isinstance(unter, Neu) else None,
        unter_id=unter if isinstance(unter, uuid.UUID) else None,
        gleiche_bank=list(konto.gleiche_bank),
        zeilen=sum(z.konto.ohne_topf == kennung for z in plan.datei.zeilen),
        plan=None if kontoplan is None else _kontoplan(plan, auszug, kontoplan),
    )


def _kontoplan(plan: Plan, auszug: Auszug, konto: Kontoplan) -> KontoplanAusgabe:
    toepfe, plaetze = _toepfe(plan, auszug, konto)
    schluss = konto.salden.schlusssaldo
    von, bis = konto.zeitraum
    offene = konto.offene
    return KontoplanAusgabe(
        neu=konto.anzahl(Art.NEU),
        moegliche_dubletten=konto.moegliche_dubletten,
        bekannt=konto.anzahl(Art.BEKANNT),
        nachgetragen=konto.anzahl(Art.NACHTRAG, Art.UMZUG),
        storniert=konto.anzahl(Art.STORNIERT),
        gebuehren=sum(
            z.art is Art.NEU and z.zeile.angaben.gebuehr is not None for z in konto.zeilen
        ),
        von=von,
        bis=bis,
        vorher=None if konto.vorher is None else LagebildAusgabe.model_validate(konto.vorher),
        nachher=LagebildAusgabe.model_validate(konto.nachher),
        schlusssaldo=None if schluss is None else schluss.betrag,
        schlusssaldo_am=None if schluss is None else schluss.tag,
        uebernimmt_stand=konto.neuer_fixpunkt,
        frage=None if konto.frage is None else TagesfrageAusgabe.model_validate(konto.frage),
        abweichung=(
            None if konto.abweichung is None else AbweichungAusgabe.model_validate(konto.abweichung)
        ),
        saldo_hinweis=konto.salden.hinweis,
        anfang_fehlt=konto.anfang_fehlt,
        stand_weicht_ab=konto.stand_weicht_ab,
        wiederanlagen_storniert=konto.wiederanlagen_storniert,
        toepfe=toepfe,
        stand_bekannt=konto.fixpunkt is not None,
        nicht_zugeordnet=konto.nicht_zugeordnet,
        offene=[
            OffeneZeile(
                zeile=z.zeile.nummer,
                tag=z.tag,
                betrag=z.betrag,
                text=z.zeile.angaben.gegenueber,
                moeglich=[plaetze[ort] for ort in z.moeglich or ()],
            )
            for z in offene[:OFFENE_HOECHSTENS]
        ],
        offene_gesamt=len(offene),
    )


def _toepfe(
    plan: Plan, auszug: Auszug, konto: Kontoplan
) -> tuple[list[TopfVorschau], dict[Ort, int]]:
    """Töpfe der Datei, dann die übrigen des Kontos, und der Platz jedes Topfs in der Liste."""
    staende = {t.ort: t for t in konto.toepfe}
    ergebnis: list[TopfVorschau] = []
    plaetze: dict[Ort, int] = {}
    for topf in plan.erkennung.toepfe_von(konto.erkannt):
        eigener = topf.wahl in (Wahl.NEU, Wahl.VORHANDEN) and topf.ort is not None
        if eigener and topf.ort is not None:
            plaetze.setdefault(topf.ort, len(ergebnis))
        stand = staende.get(topf.ort) if eigener and topf.ort is not None else None
        entscheidung = auszug.entscheidungen.get(topf.nummer)
        ergebnis.append(
            TopfVorschau(
                nummer=topf.nummer,
                in_datei=topf.kennung.topf,
                weg=topf.weg,
                wahl=topf.wahl,
                topf_id=topf.ort if isinstance(topf.ort, uuid.UUID) else None,
                mit=None if entscheidung is None else entscheidung.mit,
                name=topf.name,
                stand=None if stand is None else stand.stand,
                stand_unklar=stand is not None and konto.unvollstaendig(stand),
                ohne_angabe=None if stand is None else stand.ohne_angabe,
            )
        )
    for ort, stand in staende.items():
        if ort not in plaetze:
            plaetze[ort] = len(ergebnis)
            ergebnis.append(
                TopfVorschau(
                    nummer=None,
                    in_datei=None,
                    weg=None,
                    wahl=Wahl.VORHANDEN,
                    topf_id=ort if isinstance(ort, uuid.UUID) else None,
                    mit=None,
                    name=stand.name,
                    stand=stand.stand,
                    stand_unklar=konto.unvollstaendig(stand),
                    ohne_angabe=stand.ohne_angabe,
                )
            )
    return ergebnis, plaetze


@router.post("/auszuege", status_code=status.HTTP_201_CREATED)
def lies_einen_auszug_ein(eingabe: KontoauszugEingabe, blick: BlickAbh) -> KontoauszugEingelesen:
    """Die ganze Datei einlesen und neue Konten anlegen, alles oder nichts."""
    with fachfehler():
        ergebnis = lies_ein(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            auszug=_auszug(blick, eingabe),
        )
    return KontoauszugEingelesen(
        neu=ergebnis.neu,
        nachgetragen=ergebnis.nachgetragen,
        konten=[
            EingelesenesKonto(
                nummer=nummer, konto_id=konto_id, import_id=ergebnis.importe.get(nummer)
            )
            for nummer, konto_id in ergebnis.konten.items()
        ],
    )


# --- Importe ------------------------------------------------------------------------------------


@router.get("/bankkonten/{konto_id}/importe")
def liste_importe(konto_id: uuid.UUID, blick: BlickAbh) -> list[KontoimportAusgabe]:
    """Importe des Kontos mit dem Vergleich von Schlusssaldo und berechnetem Stand."""
    with fachfehler():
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
    with fachfehler():
        bestaetige_dubletten(
            blick.session, person=blick.person, import_id=import_id, anzahl=eingabe.anzahl
        )


@router.post("/importe/{import_id}/storno", status_code=status.HTTP_204_NO_CONTENT)
def nimm_einen_import_zurueck(import_id: uuid.UUID, blick: BlickAbh) -> None:
    """Alle Umsätze der Datei stornieren, in allen Konten, in die sie ging."""
    with fachfehler():
        nimm_zurueck(blick.session, person=blick.person, import_id=import_id)


@router.post("/importe/{import_id}/stand", status_code=status.HTTP_204_NO_CONTENT)
def uebernimm_den_stand(import_id: uuid.UUID, blick: BlickAbh) -> None:
    """Schlusssaldo eines Imports als bekannten Stand des Kontos eintragen (Kap. 8, E-76)."""
    with fachfehler():
        uebernimm_stand(blick.session, person=blick.person, import_id=import_id)


# --- Töpfe --------------------------------------------------------------------------------------


@router.post("/bankkonten/{konto_id}/verschiebung")
def verschiebe_umsaetze(
    konto_id: uuid.UUID, eingabe: UmsaetzeVerschieben, blick: BlickAbh
) -> Verschoben:
    """Umsätze in dieses Konto oder diesen Topf legen, alle oder keinen (Kap. 5.10)."""
    with fachfehler():
        return Verschoben(
            verschoben=len(
                verschiebe(
                    blick.session,
                    person=blick.person,
                    bund=blick.bund,
                    umsatz_ids=eingabe.umsatz_ids,
                    nach_id=konto_id,
                )
            )
        )


@router.get("/bankkonten/{konto_id}/aufteilung")
def lies_aufteilung(konto_id: uuid.UUID, blick: BlickAbh) -> TopfaufteilungAusgabe:
    """Welche Töpfe die Umsätze dieses Kontos nennen. Gespeichert wird nichts."""
    with fachfehler():
        vorschlag = schlage_aufteilung_vor(
            blick.session, person=blick.person, bund=blick.bund, konto_id=konto_id
        )
    return TopfaufteilungAusgabe(
        toepfe=[TopfvorschlagAusgabe(**asdict(t)) for t in vorschlag.toepfe],
        offen=vorschlag.offen,
        betrag_offen=vorschlag.betrag_offen,
    )


@router.post("/bankkonten/{konto_id}/aufteilung")
def teile_ein_konto_auf(
    konto_id: uuid.UUID, eingabe: TopfaufteilungEingabe, blick: BlickAbh
) -> Verschoben:
    """Vorgeschlagene Töpfe anlegen und ihre Umsätze hineinlegen; die Summe bleibt gleich."""
    with fachfehler():
        return Verschoben(
            verschoben=teile_auf(
                blick.session,
                person=blick.person,
                bund=blick.bund,
                konto_id=konto_id,
                namen={t.vorschlag: t.name for t in eingabe.toepfe if t.name is not None},
                ohne=[t.vorschlag for t in eingabe.toepfe if t.name is None],
            )
        )


@router.get("/bankkonten/{konto_id}/verteilung")
def lies_verteilung(konto_id: uuid.UUID, blick: BlickAbh) -> VerteilungAusgabe:
    """Für welchen Tag Stände der Töpfe gelten und welche schon angegeben sind."""
    with fachfehler():
        konto = eigenes_konto(blick.session, blick.person, konto_id)
    gruppe = gruppe_von(blick.session, konto)
    bekannt = gruppe.konto.bekannt_am is not None
    return VerteilungAusgabe(
        tag=letzter_umsatztag(blick.session, gruppe) if bekannt else None,
        toepfe=[
            TopfstandAusgabe(topf_id=t.id, angegeben=t.bekannt_am is not None)
            for t in gruppe.toepfe
            if t.geschlossen_am is None
        ],
    )


@router.put("/bankkonten/{konto_id}/verteilung", status_code=status.HTTP_204_NO_CONTENT)
def verteile_auf_toepfe(konto_id: uuid.UUID, eingabe: VerteilungEingabe, blick: BlickAbh) -> None:
    """Bekannte Stände von Töpfen eintragen; der Rest bleibt „noch nicht zugeordnet“."""
    with fachfehler():
        verteile(
            blick.session,
            person=blick.person,
            konto_id=konto_id,
            staende={t.topf_id: t.stand for t in eingabe.toepfe},
        )
