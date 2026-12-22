# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard-Widgets des Moduls Verbindlichkeiten (Fachkonzept Kap. 10).

Das Modul meldet seine Widgets beim Kern an (CLAUDE.md, Modulgrenzen); jedes Widget hat eine
eigene Abfrage unter ``/api/verbindlichkeiten/dashboard``. Ausgewertet wird bei jeder Abfrage
zum Stichtag, ohne Stichtag zum heutigen Tag; gespeichert wird nichts (E-21, E-38).
"""

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Final

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.kern.dashboard import REGISTER, Bereich, Widget
from app.kern.sicherheit import Person
from app.kern.stammdaten import StammdatenError
from app.kern.web import Betragstext, PersonAbh, Sitzung, Stammdaten, StammdatenAbh
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import akten, lade_akte, offene_wiedervorlagen
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.dashboard import (
    Akteninfo,
    Aktenstand,
    Ampel,
    nachwirkung,
    naechste_fristen,
    raten,
    summe_restschuld,
    verteilung_nach_status,
    zinszuwachs,
)
from app.module.verbindlichkeiten.domain import (
    Ereignis,
    Ereignistyp,
    Wiedervorlagekategorie,
    Wiedervorlagestand,
    fristen_berechnen,
    stand_der_wiedervorlage,
)
from app.module.verbindlichkeiten.fristen import Fristart, fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import (
    Aufgabentyp,
    Status,
    erledigt_uebernommen_am,
    ruht_am,
    status_berechnen,
    vereinbarter_vergleich,
)
from app.module.verbindlichkeiten.zuordnung import laufende_rate

PFAD: Final = "/api/verbindlichkeiten/dashboard"

router = APIRouter(prefix=PFAD, tags=["verbindlichkeiten", "dashboard"])

# Überschrift der Gruppe des Moduls in der Übersicht (Kap. 1.3, 10).
MODULNAME: Final = "Verbindlichkeiten"

# Jedes Widget meldet seinen Platz in der Übersicht selbst an (Kap. 10, Festlegung vom
# 22.12.2026): was zu tun ist bei den Aufgaben, die breite Tabelle der Raten darunter, Summen und
# Status nur in der Gruppe des Moduls. Kein Modul stellt seine Summe nach vorn.
for _reihenfolge, (_name, _titel, _bereich) in enumerate(
    (
        ("fristen", "Fristen", Bereich.AUFGABEN),
        ("wiedervorlagen", "Wiedervorlagen", Bereich.AUFGABEN),
        ("nachwirkung", "Nachwirkung", Bereich.AUFGABEN),
        ("raten", "Raten", Bereich.TABELLE),
        ("restschuld", "Restschuld", Bereich.MODUL),
        ("zinszuwachs", "Zinszuwachs", Bereich.MODUL),
        ("status", "Status", Bereich.MODUL),
    ),
    start=1,
):
    REGISTER.melde_an(
        Widget(
            f"verbindlichkeiten.{_name}",
            _titel,
            f"{PFAD}/{_name}",
            reihenfolge=_reihenfolge,
            bereich=_bereich,
            modulname=MODULNAME if _bereich is Bereich.MODUL else None,
        )
    )

Stichtag = Annotated[date | None, Query(description="Stichtag; ohne Angabe heute")]

_RATENPLAN: Final = (Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.RATENPLAN_BEENDET)


def staende(
    session: Session, person: Person, stammdaten: Stammdaten, stichtag: date
) -> list[Aktenstand]:
    """Stand jeder Akte, die die Person sieht, zum Stichtag; ohne Stammdaten ohne Berechnung.

    Das Dashboard zeigt nur sichtbare Akten (Kap. 11.1, Rechte). Ruhende Akten stehen am Ende,
    sonst bleibt die Reihenfolge der Aktenliste (E-57); Widgets, die nach Datum oder Betrag
    ordnen, ordnen weiter so.
    """
    ergebnisse: list[tuple[bool, Aktenstand]] = []
    haushalt_id = person.haushalt_id
    for kopf in akten(session, haushalt_id=haushalt_id, person=person):
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=kopf.id)
        try:
            ergebnis = berechne(
                inhalt.parameter,
                inhalt.bestandteile,
                inhalt.zahlungen,
                stichtag,
                stammdaten.basiszinsreihe,
                inhalt.erlasse,
            )
        except StammdatenError:
            ergebnis = None
        fristen = ()
        # Öffentlich-rechtliche Forderungen: keine Fristen bis zur Klärung von P-26 (E-59).
        if inhalt.haushalt_land is not None and fristen_berechnen(
            oeffentlich_rechtlich=inhalt.kopf.oeffentlich_rechtlich
        ):
            try:
                gefunden, _ = fristen_aus_ereignissen(
                    inhalt.ereignisse, stammdaten.feiertage, inhalt.haushalt_land
                )
                fristen = tuple(gefunden)
            except StammdatenError:
                fristen = ()
        ergebnisse.append(
            (
                ruht_am(inhalt.ereignisse, stichtag),
                Aktenstand(
                    stichtag=stichtag,
                    akte=Akteninfo(kopf.id, kopf.glaeubiger_name, kopf.aktenzeichen_glaeubiger),
                    parameter=inhalt.parameter,
                    zahlungen=inhalt.zahlungen,
                    ergebnis=ergebnis,
                    fristen=fristen,
                    status=(
                        status_berechnen(inhalt.ereignisse, stichtag, ergebnis)
                        if ergebnis is not None
                        else None
                    ),
                    laufende_rate=laufende_rate(
                        [e for e in inhalt.ereignisse if e.typ in _RATENPLAN], stichtag
                    ),
                    vergleichsrate=_vergleichsrate(inhalt.ereignisse, stichtag, ergebnis),
                    erledigt_uebernommen=(
                        erledigt_uebernommen_am(inhalt.ereignisse, stichtag) is not None
                    ),
                ),
            )
        )
    # ``sorted`` ist stabil: Innerhalb beider Gruppen bleibt die Reihenfolge.
    return [stand for _, stand in sorted(ergebnisse, key=lambda paar: paar[0])]


# --- Ausgaben ---------------------------------------------------------------------------------


class AkteVerweis(BaseModel):
    id: uuid.UUID
    glaeubiger_name: str
    aktenzeichen: str | None


def _vergleichsrate(
    ereignisse: Sequence[Ereignis], stichtag: date, ergebnis: Ergebnis | None
) -> Decimal | None:
    """Rate des am Stichtag vereinbarten Vergleichs, falls eine vereinbart ist (Kap. 10, E-58).

    Ohne Berechnung ist offen, ob ein Erlass die Vereinbarung beendet hat; dann keine Rate."""
    if ergebnis is None:
        return None
    vereinbart = vereinbarter_vergleich(ereignisse, stichtag, ergebnis)
    return vereinbart.rate if vereinbart is not None else None


def _verweis(akte: Akteninfo) -> AkteVerweis:
    return AkteVerweis(
        id=akte.id, glaeubiger_name=akte.glaeubiger_name, aktenzeichen=akte.aktenzeichen
    )


class RestschuldWidget(BaseModel):
    """Restschuld über alle Akten; als erledigt übernommene zählen nicht (E-65)."""

    hauptforderung: Betragstext
    zinsen: Betragstext
    kosten: Betragstext
    nebenforderung: Betragstext = Field(
        description="Nicht aufgeteilte Nebenforderungen; Kosten und Zinsen nur als Summe (E-65)."
    )
    gesamt: Betragstext
    nicht_berechnet: int


class FristKurz(BaseModel):
    name: str
    norm: str
    ende: date
    art: Fristart
    hinweis: str | None


class FristWidgetZeile(BaseModel):
    akte: AkteVerweis
    frist: FristKurz
    ampel: Ampel
    tage_bis: int


class RatenWidgetZeile(BaseModel):
    akte: AkteVerweis
    gezahlt: Betragstext
    restschuld: Betragstext
    fortschritt: int
    laufende_rate: Betragstext | None
    vergleichsrate: Betragstext | None = Field(
        description="Rate eines am Stichtag vereinbarten Vergleichs (E-58)."
    )
    deckt_zinszuwachs_nicht: bool


class ZinszuwachsZeile(BaseModel):
    akte: AkteVerweis
    betrag: Betragstext


class ZinszuwachsWidget(BaseModel):
    """Zinsen, die beim heutigen Stand in 30 Tagen auflaufen, je Akte und zusammen."""

    gesamt: Betragstext
    je_akte: list[ZinszuwachsZeile] = Field(
        description="Nur Akten mit Zinszuwachs über 0,00 €; leer, wenn bei keiner Zinsen laufen."
    )
    nicht_berechnet: int


class StatusAnzahl(BaseModel):
    status: Status
    anzahl: int


class StatusWidget(BaseModel):
    anzahl: list[StatusAnzahl]
    nicht_berechnet: int


class AufgabeZeile(BaseModel):
    akte: AkteVerweis
    typ: Aufgabentyp
    norm: str
    faellig_ab: date | None
    information: bool


class LoeschdatumZeile(BaseModel):
    akte: AkteVerweis
    tag: date
    norm: str


class NachwirkungWidget(BaseModel):
    aufgaben: list[AufgabeZeile]
    loeschdaten: list[LoeschdatumZeile]


class GlaeubigerVerweis(BaseModel):
    id: uuid.UUID
    name: str


class WiedervorlageWidgetZeile(BaseModel):
    """Eine offene Wiedervorlage; ``akte`` fehlt bei einer Wiedervorlage am Gläubiger."""

    id: uuid.UUID
    betreff: str
    kategorie: Wiedervorlagekategorie
    faellig_am: date
    stand: Wiedervorlagestand
    tage_bis: int
    akte: AkteVerweis | None
    glaeubiger: GlaeubigerVerweis


# --- Routen -----------------------------------------------------------------------------------


@router.get("/restschuld")
def restschuld_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> RestschuldWidget:
    """Restschuld über alle Akten, aufgeteilt in Hauptforderung, Zinsen, Kosten (Kap. 10)."""
    s = summe_restschuld(staende(session, person, stammdaten, stichtag or heute()))
    return RestschuldWidget(
        hauptforderung=s.hauptforderung,
        zinsen=s.zinsen,
        kosten=s.kosten,
        nebenforderung=s.nebenforderung,
        gesamt=s.gesamt,
        nicht_berechnet=s.nicht_berechnet,
    )


@router.get("/fristen")
def fristen_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> list[FristWidgetZeile]:
    """Nächste Fristen mit Ampel; Notfristen stehen immer oben (Kap. 10)."""
    tag = stichtag or heute()
    return [
        FristWidgetZeile(
            akte=_verweis(e.akte),
            frist=FristKurz(
                name=e.frist.name,
                norm=e.frist.norm,
                ende=e.frist.ende,
                art=e.frist.art,
                hinweis=e.frist.hinweis,
            ),
            ampel=e.ampel,
            tage_bis=e.tage_bis,
        )
        for e in naechste_fristen(staende(session, person, stammdaten, tag), tag)
    ]


@router.get("/raten")
def raten_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> list[RatenWidgetZeile]:
    """Fortschritt je Akte und Warnung „Rate deckt Zinszuwachs nicht“ (Kap. 5.3, 10)."""
    return [
        RatenWidgetZeile(
            akte=_verweis(r.akte),
            gezahlt=r.gezahlt,
            restschuld=r.restschuld,
            fortschritt=r.fortschritt,
            laufende_rate=r.laufende_rate,
            vergleichsrate=r.vergleichsrate,
            deckt_zinszuwachs_nicht=r.deckt_zinszuwachs_nicht,
        )
        for r in raten(staende(session, person, stammdaten, stichtag or heute()))
    ]


@router.get("/zinszuwachs")
def zinszuwachs_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> ZinszuwachsWidget:
    """Zinszuwachs pro Monat über alle Akten (Kap. 10)."""
    tag = stichtag or heute()
    z = zinszuwachs(staende(session, person, stammdaten, tag), tag)
    return ZinszuwachsWidget(
        gesamt=z.gesamt,
        je_akte=[ZinszuwachsZeile(akte=_verweis(e.akte), betrag=e.betrag) for e in z.je_akte],
        nicht_berechnet=z.nicht_berechnet,
    )


@router.get("/status")
def status_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> StatusWidget:
    """Akten nach Status (Kap. 6, 10)."""
    v = verteilung_nach_status(staende(session, person, stammdaten, stichtag or heute()))
    return StatusWidget(
        anzahl=[StatusAnzahl(status=s, anzahl=n) for s, n in v.anzahl.items()],
        nicht_berechnet=v.nicht_berechnet,
    )


@router.get("/nachwirkung")
def nachwirkung_widget(
    session: Sitzung, person: PersonAbh, stammdaten: StammdatenAbh, stichtag: Stichtag = None
) -> NachwirkungWidget:
    """Offene Nachwirkungs-Aufgaben und Löschdaten (Kap. 6, 10)."""
    n = nachwirkung(staende(session, person, stammdaten, stichtag or heute()))
    return NachwirkungWidget(
        aufgaben=[
            AufgabeZeile(
                akte=_verweis(a.akte),
                typ=a.aufgabe.typ,
                norm=a.aufgabe.norm,
                faellig_ab=a.aufgabe.faellig_ab,
                information=a.aufgabe.information,
            )
            for a in n.aufgaben
        ],
        loeschdaten=[
            LoeschdatumZeile(akte=_verweis(x.akte), tag=x.tag, norm=x.norm) for x in n.loeschdaten
        ],
    )


@router.get("/wiedervorlagen")
def wiedervorlagen_widget(
    session: Sitzung, person: PersonAbh, stichtag: Stichtag = None
) -> list[WiedervorlageWidgetZeile]:
    """Offene Wiedervorlagen an Akten und Gläubigern, überfällige oben; getrennt von den
    berechneten Fristen (Kap. 10, E-57). Ohne Notiz."""
    tag = stichtag or heute()
    return [
        WiedervorlageWidgetZeile(
            id=w.id,
            betreff=w.betreff,
            kategorie=w.kategorie,
            faellig_am=w.faellig_am,
            stand=stand_der_wiedervorlage(w.faellig_am, None, tag),
            tage_bis=(w.faellig_am - tag).days,
            akte=(
                AkteVerweis(
                    id=w.akte_id, glaeubiger_name=w.glaeubiger_name, aktenzeichen=w.aktenzeichen
                )
                if w.akte_id is not None
                else None
            ),
            glaeubiger=GlaeubigerVerweis(id=w.glaeubiger_id, name=w.glaeubiger_name),
        )
        for w in offene_wiedervorlagen(session, person)
    ]
