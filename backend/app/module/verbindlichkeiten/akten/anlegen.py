# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akten, Bestandteile, Ereignisse und Zahlungen speichern (Fachkonzept Kap. 4.2, 4.3, 4.5).

Gespeichert wird mit den Konten und Buchungen des Kontenrahmens:

- Eine Akte bekommt ein Zahlungskonto; beim ersten Mal legt das Modul die Konten des
  Haushalts an (Eröffnung Altlasten, Zinsaufwand, Kostenaufwand) und, falls es fehlt, das
  Konto Externe Mittel des Kerns (Kap. 4.2).
- Ein Bestandteil bekommt ein Passivkonto, jede verzinsliche Zinsregel ein Zinskonto. Sein
  Ursprungsbetrag wird gebucht: als Erfassung einer Altlast gegen Eröffnung Altlasten, neue
  Vollstreckungskosten gegen Kostenaufwand (Kap. 4.3).
- Eine Zahlung ist eine Buchung auf dem Zahlungskonto gegen Externe Mittel und ein Ereignis
  ``zahlung`` mit Verweis auf sie (Kap. 4.3, 4.5). Ereignisdatum und Wertstellung sind gleich
  (P-18 offen). Korrigiert wird durch Storno, nie durch Ändern oder Löschen (Kap. 4.1).

Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from app.kern.geld import als_text, betrag
from app.kern.haushalt import Haushalt
from app.kern.ledger import (
    EXTERNE_MITTEL,
    Buchung,
    Konto,
    Kontoart,
    Posting,
    PostingEingabe,
    buche,
    externe_mittel,
    finde_haushaltskonto,
    haushaltskonto,
    lege_konto_an,
    storniere,
)
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.akten.aktenzeichen import lege_aktenzeichen_an
from app.module.verbindlichkeiten.akten.fehler import (
    AkteUnbekanntError,
    EreignisUnbekanntError,
    GlaeubigerUnbekanntError,
    TitelUnbekanntError,
    VertreterUnbekanntError,
)
from app.module.verbindlichkeiten.akten.glaeubiger import bereinigte_zeile, bereinigter_name
from app.module.verbindlichkeiten.akten.irrtuemlich import pruefe_offen
from app.module.verbindlichkeiten.akten.titel import ist_titel_der_akte
from app.module.verbindlichkeiten.akten.zeitraum import buchungsdatum, sperre_neues_konto
from app.module.verbindlichkeiten.db import (
    RICHTUNGEN,
    Akte,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisZeile,
    Glaeubiger,
    Vertreter,
    ZinsregelZeile,
)
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Bestreitensumfang,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Glaeubigerart,
    Gruppe,
    Schriftrichtung,
    Stelle,
    Vergleichspartei,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
    pruefe_regel,
)

ROLLE_ZAHLUNGEN: Final = "verbindlichkeiten.zahlungen"
ROLLE_ZINSEN: Final = "verbindlichkeiten.zinsen"
ART_ENTSTEHUNG: Final = "verbindlichkeiten.entstehung"
ART_KOSTEN: Final = "verbindlichkeiten.kosten"
ART_ZAHLUNG: Final = "verbindlichkeiten.zahlung"

# Konten je Haushalt (Kap. 4.2): Rolle, Kontoart, Bezeichnung.
EROEFFNUNG: Final[tuple[str, Kontoart, str]] = (
    "verbindlichkeiten.eroeffnung",
    "eigenkapital",
    "Eröffnung Altlasten",
)
ZINSAUFWAND: Final[tuple[str, Kontoart, str]] = (
    "verbindlichkeiten.zinsaufwand",
    "aufwand",
    "Zinsaufwand",
)
KOSTENAUFWAND: Final[tuple[str, Kontoart, str]] = (
    "verbindlichkeiten.kostenaufwand",
    "aufwand",
    "Kostenaufwand",
)
EXTERN: Final[tuple[str, Kontoart, str]] = (EXTERNE_MITTEL, "eigenkapital", "Externe Mittel")
# Erst bei der ersten Festschreibung mit Erlass (Kap. 4.2, E-58).
ERLASS: Final[tuple[str, Kontoart, str]] = ("verbindlichkeiten.erlass", "ertrag", "Erlass")

# Ereignisse, die nur eine eigene Aktion oder die Übernahme erfasst (E-65), mit dem Grund.
_EIGENE_AKTION: Final = {
    Ereignistyp.STAND_UEBERNOMMEN: "„Stand übernommen“ setzt nur die Übernahme.",
    Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT: (
        "Als vollständig markiert wird eine Akte über die eigene Aktion."
    ),
    Ereignistyp.ERLEDIGT_UEBERNOMMEN: "Erledigt übernommen wird eine Akte nur mit der Übernahme.",
    Ereignistyp.NEBENFORDERUNG_AUFGETEILT: (
        "Eine Nebenforderung wird über die eigene Aktion aufgeteilt."
    ),
}

# Arten, in die eine nicht aufgeteilte Nebenforderung aufgeteilt wird (E-65): Kosten und Zinsen.
TEILARTEN: Final = frozenset(
    {
        Bestandteilart.ZINSEN,
        Bestandteilart.KOSTEN_VORGERICHTLICH,
        Bestandteilart.KOSTEN_VERFAHREN,
        Bestandteilart.KOSTEN_VOLLSTRECKUNG,
    }
)


def lege_glaeubiger_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    angelegt_von: uuid.UUID,
    name: str,
    art: Glaeubigerart | None = None,
    anschrift: str | None = None,
    iban: str | None = None,
    ansprechpartner: str | None = None,
    telefon: str | None = None,
    email: str | None = None,
) -> uuid.UUID:
    """Gläubiger anlegen (Kap. 4.5, E-57).

    ``angelegt_von`` ist die Person, die den Gläubiger anlegt; in ``haushalt_getrennt``
    sieht ihn nur sie (ab M9a). Die verschlüsselte Notiz kommt mit ``aendere_glaeubiger``
    dazu, weil sie den Schlüsselbund braucht.
    """
    glaeubiger = Glaeubiger(
        haushalt_id=haushalt_id,
        angelegt_von=angelegt_von,
        name=bereinigter_name(name),
        art=None if art is None else art.value,
        anschrift=anschrift,
        iban=iban,
        ansprechpartner=bereinigte_zeile("ansprechpartner", ansprechpartner),
        telefon=bereinigte_zeile("telefon", telefon),
        email=bereinigte_zeile("email", email),
    )
    session.add(glaeubiger)
    session.flush()
    return glaeubiger.id


def lege_akte_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    eigentuemer_id: uuid.UUID,
    glaeubiger_id: uuid.UUID,
    parameter: Aktenparameter | None = None,
    verbraucherdarlehen: bool = False,
    oeffentlich_rechtlich: bool = False,
    aktenzeichen_glaeubiger: str | None = None,
    richtung: str = "verbindlichkeit",
    eroeffnet_am: date | None = None,
) -> uuid.UUID:
    """Akte mit Zahlungskonto anlegen; Voreinstellungen der Parameter wie in Kap. 5.1.

    ``eigentuemer_id`` ist die Person, der die Akte gehört (Kap. 4.5, ab M9a).
    ``oeffentlich_rechtlich`` kennzeichnet eine öffentlich-rechtliche Forderung (E-59).
    ``aktenzeichen_glaeubiger`` wird das erste Aktenzeichen der Akte, mit der Stelle
    ``glaeubiger`` (E-59); leer ergibt keines.
    ``eroeffnet_am`` ist der Tag der Eröffnung (Kap. 4.3); ohne Angabe der Tag der Anlage in
    der Zeitzone der Installation. Einen anderen Tag bringt nur eine übernommene Akte mit
    (E-63).

    Raises:
        GlaeubigerUnbekanntError: wenn der Gläubiger nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn das Aktenzeichen mehrzeilig oder zu lang ist.
    """
    parameter = parameter or Aktenparameter()
    if richtung not in RICHTUNGEN:
        msg = f"Unbekannte Richtung; zulässig sind {', '.join(RICHTUNGEN)}."
        raise EingabeUngueltigError(msg)
    glaeubiger = session.get(Glaeubiger, glaeubiger_id)
    if glaeubiger is None or glaeubiger.haushalt_id != haushalt_id:
        raise GlaeubigerUnbekanntError(str(glaeubiger_id))
    _konten_des_haushalts(session, haushalt_id)
    akte = Akte(
        haushalt_id=haushalt_id,
        eigentuemer_id=eigentuemer_id,
        glaeubiger_id=glaeubiger_id,
        richtung=richtung,
        verbraucherdarlehen=verbraucherdarlehen,
        oeffentlich_rechtlich=oeffentlich_rechtlich,
        anrechnung=parameter.anrechnung.value,
        reihenfolge=[g.value for g in parameter.reihenfolge] if parameter.reihenfolge else None,
        tageszaehlung=parameter.tageszaehlung.value,
        zinsbeginn=parameter.zinsbeginn.value,
        zahltag=parameter.zahltag.value,
        teilung=parameter.teilung.value,
    )
    if eroeffnet_am is not None:
        akte.eroeffnet_am = eroeffnet_am
    session.add(akte)
    session.flush()
    session.add_all(AkteTeilungstag(akte_id=akte.id, tag=tag) for tag in parameter.teilungstage)
    if aktenzeichen_glaeubiger is not None and aktenzeichen_glaeubiger.strip():
        lege_aktenzeichen_an(
            session,
            haushalt_id=haushalt_id,
            akte_id=akte.id,
            stelle=Stelle.GLAEUBIGER,
            aktenzeichen=aktenzeichen_glaeubiger,
        )
    _verknuepfe(session, akte, ROLLE_ZAHLUNGEN, "passiv", "Zahlungen")
    return akte.id


def lege_zinsregel_an(
    session: Session, *, akte_id: uuid.UUID, kennung: str, regel: Zinsregel
) -> uuid.UUID:
    """Eine weitere Zinsregel an einem vorhandenen Bestandteil anlegen (Kap. 4.5, 5.2; E-67).

    Bestehende Regeln bleiben unverändert. Geprüft wird der Bestandteil mit allen Regeln wie beim
    Anlegen, auch dass Zinsen und nicht aufgeteilte Nebenforderungen keine tragen (§ 289 S. 1
    BGB, E-65). Einen festgeschriebenen Zeitraum gleicht die nächste Festschreibung aus (E-25).

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: wenn es den Bestandteil nicht gibt oder die Regel nicht passt.
    """
    akte = _offene_akte(session, akte_id)
    zeile = session.scalars(
        select(BestandteilZeile)
        .where(BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == kennung)
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        msg = "Diesen Bestandteil gibt es in der Akte nicht."
        raise EingabeUngueltigError(msg)
    if kennung in stornierte_bestandteile(session, akte_id):
        msg = "Dieser Bestandteil ist schon storniert oder aufgeteilt."
        raise EingabeUngueltigError(msg)
    bisher = session.scalars(
        select(ZinsregelZeile).where(ZinsregelZeile.bestandteil_id == zeile.id)
    ).all()
    regeln = [
        Zinsregel(Zinsregeltyp(r.typ), ab=r.ab, bis=r.bis, aufschlag=r.aufschlag, satz=r.satz)
        for r in bisher
    ]
    Bestandteil(kennung, Bestandteilart(zeile.art), zeile.ursprungsbetrag, [*regeln, regel])
    return _speichere_zinsregel(session, akte, zeile, regel)


def _speichere_zinsregel(
    session: Session, akte: Akte, bestandteil: BestandteilZeile, regel: Zinsregel
) -> uuid.UUID:
    """Zinsregel mit eigenem Zinskonto, wenn sie verzinst (Kap. 4.2)."""
    zinskonto = (
        _verknuepfe(session, akte, ROLLE_ZINSEN, "passiv", f"{bestandteil.kennung}: Zinsen")
        if regel.typ.verzinslich
        else None
    )
    zeile = ZinsregelZeile(
        bestandteil_id=bestandteil.id,
        typ=regel.typ.value,
        aufschlag=regel.aufschlag,
        satz=regel.satz,
        ab=regel.ab,
        bis=regel.bis,
        konto_id=zinskonto.id if zinskonto else None,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def lege_bestandteil_an(
    session: Session, *, akte_id: uuid.UUID, bestandteil: Bestandteil
) -> uuid.UUID:
    """Bestandteil mit Konto, Zinsregeln und Buchung seines Ursprungsbetrags anlegen.

    Gebucht wird nach Kap. 4.3 (Entscheidung vom 21.11.2026):

    - Kosten, die nach dem Tag der Eröffnung der Akte entstehen, sind neue Kosten:
      ``verbindlichkeiten.kosten``, Soll Kostenaufwand, Wertstellung ``entstanden_am``.
    - Alles andere ist Erfassung einer Altlast: ``verbindlichkeiten.entstehung``, Soll
      Eröffnung Altlasten, Wertstellung ``entstanden_am`` oder, ohne diesen Tag, der Tag der
      Eröffnung. Dazu gehören Kosten vom Tag der Eröffnung oder davor, Kosten ohne
      ``entstanden_am`` sowie Hauptforderung und Zinsen.

    Liegt die Wertstellung im festgeschriebenen Zeitraum der Akte, ist das Buchungsdatum der Tag
    der Erfassung (E-26); neue Konten der Akte sperrt das Modul bis zu ihrem letzten Stichtag
    (Kap. 5.2 Schritt 7).

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: bei doppelter Kennung oder einer nicht aufgeteilten
            Nebenforderung in einer Akte mit ``bgb_497`` (E-65).
    """
    akte = _offene_akte(session, akte_id)
    if akte.anrechnung == Anrechnungsregel.BGB_497.value:
        pruefe_regel(Aktenparameter(anrechnung=Anrechnungsregel.BGB_497), [bestandteil])
    vorhanden = session.scalar(
        select(BestandteilZeile.id).where(
            BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == bestandteil.kennung
        )
    )
    if vorhanden is not None:
        msg = (
            "Einen stornierten Bestandteil mit dieser Kennung gibt es in der Akte schon. Wähle"
            " eine andere."
            if bestandteil.kennung in stornierte_bestandteile(session, akte_id)
            else "Die Kennung gibt es in dieser Akte schon."
        )
        raise EingabeUngueltigError(msg)
    konto = _verknuepfe(
        session, akte, f"verbindlichkeiten.{bestandteil.art.value}", "passiv", bestandteil.kennung
    )
    zeile = BestandteilZeile(
        akte_id=akte_id,
        kennung=bestandteil.kennung,
        art=bestandteil.art.value,
        konto_id=konto.id,
        ursprungsbetrag=bestandteil.betrag,
        entstanden_am=bestandteil.entstanden_am,
        faellig_am=bestandteil.faellig_am,
        kenntnis_am=bestandteil.kenntnis_am,
    )
    session.add(zeile)
    session.flush()
    for regel in bestandteil.zinsregeln:
        _speichere_zinsregel(session, akte, zeile, regel)
    _buche_bestandteil(session, akte, zeile)
    return zeile.id


def _buche_bestandteil(session: Session, akte: Akte, zeile: BestandteilZeile) -> None:
    """Ursprungsbetrag des Bestandteils buchen (Kap. 4.3, E-26)."""
    neue_kosten = (
        Bestandteilart(zeile.art).gruppe is Gruppe.KOSTEN
        and zeile.entstanden_am is not None
        and zeile.entstanden_am > akte.eroeffnet_am
    )
    gegen = _konto_mit_rolle(
        session, akte.haushalt_id, (KOSTENAUFWAND if neue_kosten else EROEFFNUNG)[0]
    )
    wertstellung = zeile.entstanden_am or akte.eroeffnet_am
    buche(
        session,
        haushalt_id=akte.haushalt_id,
        art=ART_KOSTEN if neue_kosten else ART_ENTSTEHUNG,
        wertstellung=wertstellung,
        postings=[
            PostingEingabe(gegen.id, zeile.ursprungsbetrag),
            PostingEingabe(zeile.konto_id, -zeile.ursprungsbetrag),
        ],
        buchungsdatum=buchungsdatum(session, akte.id, wertstellung),
    )
    session.flush()


def stornierte_bestandteile(session: Session, akte_id: uuid.UUID) -> dict[str, datetime]:
    """Kennungen der Bestandteile, deren Betrag nicht mehr gebucht ist, mit dem Zeitpunkt des
    letzten Stornos (Kap. 4.1). Das ergibt sich aus dem Ledger und wird nicht gespeichert.

    Auch eine aufgeteilte Nebenforderung (E-65) ist hier dabei, ebenso jeder Bestandteil einer
    als irrtümlich angelegt geschlossenen Akte (E-46).
    """
    storno = aliased(Buchung)
    zeilen = session.execute(
        select(BestandteilZeile.kennung, func.max(storno.erfasst_am))
        .join(Posting, Posting.konto_id == BestandteilZeile.konto_id)
        .join(Buchung, Buchung.id == Posting.buchung_id)
        .outerjoin(storno, storno.storno_von == Buchung.id)
        .where(BestandteilZeile.akte_id == akte_id, Buchung.art.in_([ART_ENTSTEHUNG, ART_KOSTEN]))
        .group_by(BestandteilZeile.kennung)
        .having(func.bool_and(storno.id.is_not(None)))
    )
    return {zeile[0]: zeile[1] for zeile in zeilen}


def _geltender_bestandteil(
    session: Session, akte_id: uuid.UUID, kennung: str
) -> tuple[BestandteilZeile, Buchung]:
    """Bestandteil mit der Buchung seines Betrags; gesperrt bis zum Ende der Transaktion.

    Raises:
        EingabeUngueltigError: wenn es ihn in der Akte nicht gibt oder er schon storniert oder
            aufgeteilt ist.
    """
    zeile = session.scalars(
        select(BestandteilZeile)
        .where(BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == kennung)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if zeile is None:
        msg = "Diesen Bestandteil gibt es in der Akte nicht."
        raise EingabeUngueltigError(msg)
    storno = aliased(Buchung)
    buchung = session.scalars(
        select(Buchung)
        .join(Posting, Posting.buchung_id == Buchung.id)
        .where(
            Posting.konto_id == zeile.konto_id,
            Buchung.art.in_([ART_ENTSTEHUNG, ART_KOSTEN]),
            ~exists().where(storno.storno_von == Buchung.id),
        )
    ).one_or_none()
    if buchung is None:
        msg = "Dieser Bestandteil ist schon storniert oder aufgeteilt."
        raise EingabeUngueltigError(msg)
    return zeile, buchung


def _pruefe_ohne_erlass(session: Session, akte_id: uuid.UUID, kennung: str) -> None:
    """Nennt ein Erlass den Bestandteil, wäre offen, was er danach noch erlässt (E-58)."""
    genannt = session.scalars(
        select(EreignisZeile).where(
            EreignisZeile.akte_id == akte_id, EreignisZeile.typ == Ereignistyp.ERLASS.value
        )
    )
    if any(kennung in e.details.get("bestandteile", ()) for e in genannt):
        msg = (
            "Ein Erlass nennt diesen Bestandteil. Lösche den Erlass zuerst und erfasse ihn"
            " danach neu."
        )
        raise EingabeUngueltigError(msg)


def _storniere_entstehung(session: Session, akte_id: uuid.UUID, buchung: Buchung) -> None:
    """Storno wie bei einer Zahlung, auch im festgeschriebenen Zeitraum (Kap. 4.1, E-26)."""
    storniere(
        session,
        buchung_id=buchung.id,
        buchungsdatum=buchungsdatum(session, akte_id, buchung.wertstellung),
    )
    session.flush()


def berichtige_bestandteil(
    session: Session,
    *,
    akte_id: uuid.UUID,
    kennung: str,
    betrag: Decimal,
    entstanden_am: date | None,
    faellig_am: date | None,
    kenntnis_am: date | None,
) -> None:
    """Falsch erfassten Bestandteil berichtigen (Kap. 4.1, 4.3, E-26).

    Ändert sich der Betrag oder der Tag der Entstehung, wird die Buchung des Betrags storniert
    und neu gebucht, auf demselben Konto. Kennung, Art und Zinsregeln bleiben. Was dadurch in
    einem festgeschriebenen Zeitraum anders zu rechnen ist, gleicht die nächste Festschreibung
    aus (E-25).

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: wenn es den Bestandteil nicht gibt, er storniert oder aufgeteilt
            ist, ein Erlass ihn nennt, der Betrag nicht positiv ist oder eine Zinsregel vor dem
            neuen Tag der Entstehung beginnt.
    """
    akte = _offene_akte(session, akte_id)
    zeile, buchung = _geltender_bestandteil(session, akte_id, kennung)
    art = Bestandteilart(zeile.art)
    Bestandteil(kennung, art, betrag, (), entstanden_am, faellig_am=faellig_am)
    neu_gebucht = betrag != zeile.ursprungsbetrag or entstanden_am != zeile.entstanden_am
    if neu_gebucht:
        _pruefe_ohne_erlass(session, akte_id, kennung)
    if entstanden_am is not None and entstanden_am != zeile.entstanden_am:
        beginn = session.scalar(
            select(func.min(ZinsregelZeile.ab)).where(ZinsregelZeile.bestandteil_id == zeile.id)
        )
        if beginn is not None and beginn < entstanden_am:
            msg = (
                f"Die Zinsen beginnen am {datum_text(beginn)}, vor dem neuen Tag der Entstehung."
                " Storniere den Bestandteil und lege ihn mit den richtigen Zinsen neu an."
            )
            raise EingabeUngueltigError(msg)
    if neu_gebucht:
        _storniere_entstehung(session, akte_id, buchung)
    zeile.ursprungsbetrag = betrag
    zeile.entstanden_am = entstanden_am
    zeile.faellig_am = faellig_am
    zeile.kenntnis_am = kenntnis_am
    session.flush()
    if neu_gebucht:
        _buche_bestandteil(session, akte, zeile)


def storniere_bestandteil(session: Session, *, akte_id: uuid.UUID, kennung: str) -> None:
    """Bestandteil stornieren, den es nie gab (Kap. 4.1, E-26).

    Er bleibt mit seinen Buchungen sichtbar; die Berechnung lässt ihn samt seinen Zinsen weg.
    Schon festgeschriebene Zinsen und Anrechnungen gleicht die nächste Festschreibung aus (E-25).

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: wenn es den Bestandteil nicht gibt, er schon storniert oder
            aufgeteilt ist oder ein Erlass ihn nennt.
    """
    _offene_akte(session, akte_id)
    _, buchung = _geltender_bestandteil(session, akte_id, kennung)
    _pruefe_ohne_erlass(session, akte_id, kennung)
    _storniere_entstehung(session, akte_id, buchung)


def erfasse_ereignis(session: Session, *, akte_id: uuid.UUID, ereignis: Ereignis) -> uuid.UUID:
    """Ereignis ohne Buchung erfassen (Kap. 4.5); Zahlungen über ``erfasse_zahlung``.

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: bei einem Ereignis ``zahlung``, ``akte_irrtuemlich``,
            ``schriftverkehr`` oder einem Ereignis der Übernahme mit Stand (E-65).
        VertreterUnbekanntError: wenn der Vertreter eines ``vertreterwechsel`` nicht zum
            Haushalt gehört; ob die Person ihn sieht, prüft der Aufrufer.
        TitelUnbekanntError: wenn der Titel, auf den das Ereignis verweist, nicht zur Akte
            gehört (E-59).
    """
    akte = _offene_akte(session, akte_id)
    if ereignis.typ is Ereignistyp.ZAHLUNG:
        msg = "Eine Zahlung entsteht mit ihrer Buchung über erfasse_zahlung."
        raise EingabeUngueltigError(msg)
    if ereignis.typ is Ereignistyp.AKTE_IRRTUEMLICH:
        msg = "Als irrtümlich angelegt wird eine Akte über die eigene Aktion geschlossen."
        raise EingabeUngueltigError(msg)
    if ereignis.typ is Ereignistyp.SCHRIFTVERKEHR:
        msg = "Ein Schriftverkehr wird mit seinem Text in der Chronik der Akte erfasst."
        raise EingabeUngueltigError(msg)
    grund = _EIGENE_AKTION.get(ereignis.typ)
    if grund is not None:
        raise EingabeUngueltigError(grund)
    if ereignis.vertreter_id is not None:
        vertreter = session.get(Vertreter, ereignis.vertreter_id)
        if vertreter is None or vertreter.haushalt_id != akte.haushalt_id:
            raise VertreterUnbekanntError(str(ereignis.vertreter_id))
    if ereignis.titel_id is not None and not ist_titel_der_akte(
        session, akte_id=akte_id, titel_id=ereignis.titel_id
    ):
        raise TitelUnbekanntError(str(ereignis.titel_id))
    if ereignis.bestandteile:
        bekannt = session.scalars(
            select(BestandteilZeile.kennung).where(
                BestandteilZeile.akte_id == akte_id,
                BestandteilZeile.kennung.in_(ereignis.bestandteile),
            )
        ).all()
        if len(set(bekannt)) != len(ereignis.bestandteile):
            msg = "Ein Bestandteil des Erlasses gehört nicht zur Akte."
            raise EingabeUngueltigError(msg)
        if not stornierte_bestandteile(session, akte_id).keys().isdisjoint(bekannt):
            msg = "Ein Bestandteil des Erlasses ist storniert oder aufgeteilt."
            raise EingabeUngueltigError(msg)
    return _schreibe(session, akte_id, ereignis)


def _schreibe(session: Session, akte_id: uuid.UUID, ereignis: Ereignis) -> uuid.UUID:
    zeile = EreignisZeile(
        akte_id=akte_id,
        typ=ereignis.typ.value,
        datum=ereignis.datum,
        details=details(ereignis),
        titel_id=ereignis.titel_id,
        uhrzeit=ereignis.uhrzeit,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def erfasse_zahlung(session: Session, *, akte_id: uuid.UUID, zahlung: Zahlung) -> uuid.UUID:
    """Zahlung buchen und als Ereignis ``zahlung`` erfassen; liefert die ID des Ereignisses.

    Buchung ``verbindlichkeiten.zahlung``: Soll Zahlungen, Haben Externe Mittel (Kap. 4.3).
    Das Ereignis trägt die Wertstellung als Datum. Liegt sie im festgeschriebenen Zeitraum der
    Akte, ist das Buchungsdatum der Tag der Erfassung (E-26).

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    akte = _offene_akte(session, akte_id)
    zahlungskonto = _zahlungskonto(session, akte_id)
    extern = _konto_mit_rolle(session, akte.haushalt_id, EXTERN[0])
    buchung = buche(
        session,
        haushalt_id=akte.haushalt_id,
        art=ART_ZAHLUNG,
        wertstellung=zahlung.datum,
        postings=[
            PostingEingabe(zahlungskonto.id, zahlung.betrag),
            PostingEingabe(extern.id, -zahlung.betrag),
        ],
        buchungsdatum=buchungsdatum(session, akte_id, zahlung.datum),
    )
    zeile = EreignisZeile(
        akte_id=akte_id, typ=Ereignistyp.ZAHLUNG.value, datum=zahlung.datum, buchung_id=buchung.id
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def storniere_zahlung(session: Session, *, akte_id: uuid.UUID, ereignis_id: uuid.UUID) -> None:
    """Buchung einer falsch erfassten Zahlung stornieren (Kap. 4.1, E-18, E-26).

    Danach gilt die Zahlung als nie geschehen; das Ereignis bleibt mit seiner Buchung erhalten.
    Liegt ihre Wertstellung im festgeschriebenen Zeitraum, steht das Storno im offenen, mit dem
    Tag der Erfassung als Buchungsdatum (E-26).

    Raises:
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        EingabeUngueltigError: wenn das Ereignis keine Zahlung ist.
        StornoNichtMoeglichError: wenn die Buchung schon storniert ist.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    pruefe_offen(session, akte_id)
    zeile = _ereignis(session, akte_id, ereignis_id)
    if zeile.buchung_id is None:
        msg = "Storniert wird nur eine Zahlung."
        raise EingabeUngueltigError(msg)
    original = session.get(Buchung, zeile.buchung_id)
    if original is None:
        raise EreignisUnbekanntError(str(ereignis_id))
    storniere(
        session,
        buchung_id=original.id,
        buchungsdatum=buchungsdatum(session, akte_id, original.wertstellung),
    )
    session.flush()


def loesche_ereignis(session: Session, *, akte_id: uuid.UUID, ereignis_id: uuid.UUID) -> None:
    """Falsch erfasstes Ereignis ohne Buchung löschen; eine Zahlung wird storniert.

    Raises:
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        EingabeUngueltigError: bei einer Zahlung oder einem Ereignis der Übernahme mit Stand;
            diese bleiben, damit nichts überschrieben wird (E-65).
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    pruefe_offen(session, akte_id)
    zeile = _ereignis(session, akte_id, ereignis_id)
    if zeile.buchung_id is not None:
        msg = "Eine Zahlung wird nicht gelöscht, sondern storniert."
        raise EingabeUngueltigError(msg)
    if Ereignistyp(zeile.typ) in _EIGENE_AKTION:
        msg = "Ein Ereignis der Übernahme mit Stand bleibt; es wird nicht gelöscht."
        raise EingabeUngueltigError(msg)
    session.delete(zeile)
    session.flush()


def markiere_stand_uebernommen(session: Session, *, akte_id: uuid.UUID, tag: date) -> uuid.UUID:
    """Zeichen „Stand übernommen“ setzen (Kap. 6, E-65); nur die Übernahme ruft das auf.

    ``tag`` ist der Tag der Übernahme.

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
    """
    _offene_akte(session, akte_id)
    return _schreibe(session, akte_id, Ereignis(Ereignistyp.STAND_UEBERNOMMEN, tag))


def schliesse_erledigt_uebernommen(session: Session, *, akte_id: uuid.UUID, tag: date) -> uuid.UUID:
    """Übernommene erledigte Forderung mit ihrem Stand schließen (Kap. 6, E-65).

    Ohne Aufgaben zur Nachwirkung; nachträglich ergänzen bleibt möglich. Nur die Übernahme ruft
    das auf.

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
    """
    _offene_akte(session, akte_id)
    return _schreibe(session, akte_id, Ereignis(Ereignistyp.ERLEDIGT_UEBERNOMMEN, tag))


def markiere_vollstaendig(session: Session, *, akte_id: uuid.UUID, tag: date) -> uuid.UUID:
    """Zeichen „Stand übernommen“ mit dem Ereignis ``als_vollstaendig_markiert`` beenden
    (Kap. 6, E-65); nichts wird überschrieben.

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: wenn die Akte das Zeichen nicht trägt.
    """
    _offene_akte(session, akte_id)
    typen = set(
        session.scalars(
            select(EreignisZeile.typ).where(
                EreignisZeile.akte_id == akte_id,
                EreignisZeile.typ.in_(
                    [
                        Ereignistyp.STAND_UEBERNOMMEN.value,
                        Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT.value,
                    ]
                ),
            )
        )
    )
    if typen != {Ereignistyp.STAND_UEBERNOMMEN.value}:
        msg = "Die Akte trägt das Zeichen „Stand übernommen“ nicht."
        raise EingabeUngueltigError(msg)
    return _schreibe(session, akte_id, Ereignis(Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT, tag))


def teile_nebenforderung_auf(
    session: Session,
    *,
    akte_id: uuid.UUID,
    kennung: str,
    teile: Sequence[Bestandteil],
    tag: date,
) -> uuid.UUID:
    """Nicht aufgeteilte Nebenforderung in Kosten und Zinsen aufteilen (Kap. 4.3, E-26, E-65).

    Die Buchung ihres Betrags wird storniert, die Teile werden als neue Bestandteile nach Art und
    Betrag gebucht; die Summe bleibt gleich. Das Ereignis ``nebenforderung_aufgeteilt`` nennt
    die Kennung; die Berechnung lässt den Bestandteil danach weg, die Akte zeigt ihn weiter.
    Bestehende Buchungen bleiben unverändert (Kap. 4.1). Liefert die ID des Ereignisses.

    Raises:
        AkteUnbekanntError: bei unbekannter Akte.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
        EingabeUngueltigError: wenn die Kennung keine nicht aufgeteilte Nebenforderung nennt,
            sie schon aufgeteilt ist, ein Erlass sie nennt, ein Teil keine Art der Kosten oder
            Zinsen hat oder die Summe der Teile abweicht.
    """
    _offene_akte(session, akte_id)
    zeile = session.scalars(
        select(BestandteilZeile).where(
            BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == kennung
        )
    ).one_or_none()
    if zeile is None or zeile.art != Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT.value:
        msg = "Aufgeteilt wird nur eine nicht aufgeteilte Nebenforderung der Akte."
        raise EingabeUngueltigError(msg)
    ereignisse = session.scalars(
        select(EreignisZeile).where(
            EreignisZeile.akte_id == akte_id,
            EreignisZeile.typ.in_(
                [Ereignistyp.NEBENFORDERUNG_AUFGETEILT.value, Ereignistyp.ERLASS.value]
            ),
        )
    ).all()
    for ereignis in ereignisse:
        if kennung in ereignis.details.get("bestandteile", ()):
            msg = (
                "Die Nebenforderung ist schon aufgeteilt."
                if ereignis.typ == Ereignistyp.NEBENFORDERUNG_AUFGETEILT.value
                else "Ein Erlass nennt diese Nebenforderung; erfasse ihn nach der Aufteilung neu."
            )
            raise EingabeUngueltigError(msg)
    if not teile:
        msg = "Eine Aufteilung braucht mindestens einen Teil."
        raise EingabeUngueltigError(msg)
    if any(t.art not in TEILARTEN for t in teile):
        msg = "Die Teile einer Nebenforderung sind Kosten oder Zinsen."
        raise EingabeUngueltigError(msg)
    if sum((t.betrag for t in teile), start=betrag("0")) != zeile.ursprungsbetrag:
        msg = "Die Teile ergeben zusammen nicht den Betrag der Nebenforderung."
        raise EingabeUngueltigError(msg)
    _, buchung = _geltender_bestandteil(session, akte_id, kennung)
    storniere(session, buchung_id=buchung.id)
    ereignis_id = _schreibe(
        session,
        akte_id,
        Ereignis(Ereignistyp.NEBENFORDERUNG_AUFGETEILT, tag, bestandteile=(kennung,)),
    )
    for teil in teile:
        lege_bestandteil_an(session, akte_id=akte_id, bestandteil=teil)
    return ereignis_id


def details(ereignis: Ereignis) -> dict[str, Any]:
    """Angaben eines Ereignisses neben Typ und Datum als JSON-Objekt (Kap. 4.5)."""
    werte: dict[str, Any] = {}
    if ereignis.versaeumnisurteil:
        werte["versaeumnisurteil"] = True
    if ereignis.bekanntgabe_am is not None:
        werte["bekanntgabe_am"] = ereignis.bekanntgabe_am.isoformat()
    if ereignis.gericht_land is not None:
        werte["gericht_land"] = ereignis.gericht_land
    if ereignis.zurueckgegeben:
        werte["zurueckgegeben"] = True
    if ereignis.rate is not None:
        werte["rate"] = als_text(ereignis.rate)  # Betrag als Text (CLAUDE.md, Geld)
    if ereignis.dr_aktenzeichen is not None:
        werte["dr_aktenzeichen"] = ereignis.dr_aktenzeichen
    if ereignis.gerichtsvollzieher is not None:
        werte["gerichtsvollzieher"] = ereignis.gerichtsvollzieher
    if ereignis.typ is Ereignistyp.VERTRETERWECHSEL:
        # Ohne Vertreter steht ``null`` da: „kein Vertreter“, der Gläubiger schreibt selbst.
        werte["vertreter"] = None if ereignis.vertreter_id is None else str(ereignis.vertreter_id)
    if ereignis.richtung is not None:
        werte["richtung"] = ereignis.richtung.value
    if ereignis.art is not None:
        werte["art"] = ereignis.art  # lesbar, damit Listen und Filter ohne Umweg gehen (E-62)
    if ereignis.umfang is not None:
        werte["umfang"] = ereignis.umfang.value
    if ereignis.bestritten_betrag is not None:
        werte["bestritten_betrag"] = als_text(ereignis.bestritten_betrag)  # Betrag als Text
    # Vergleich (E-58): die Namen wie in der Übernahme und in GK-0002 (Kap. 12).
    if ereignis.von is not None:
        werte["von"] = ereignis.von.value
    if ereignis.betrag is not None:
        werte["betrag"] = als_text(ereignis.betrag)  # Betrag als Text
    if ereignis.gueltig_bis is not None:
        werte["gueltig_bis"] = ereignis.gueltig_bis.isoformat()
    if ereignis.zahlbar_bis is not None:
        werte["zahlbar_bis"] = ereignis.zahlbar_bis.isoformat()
    # Erlass (E-58): ``umfang`` und ``betrag`` wie oben, die Bestandteile mit ihrer Kennung.
    if ereignis.bestandteile:
        werte["bestandteile"] = list(ereignis.bestandteile)
    return werte


def ereignis_aus(
    typ: str,
    datum: date | None,
    werte: dict[str, Any],
    titel_id: uuid.UUID | None = None,
    uhrzeit: time | None = None,
) -> Ereignis:
    """Ereignis aus Typ, Datum, Details, dem Titel, auf den es verweist, und der Uhrzeit.

    Raises:
        ValueError: bei einem unbekannten Typ oder ungültigen Details.
    """
    bekanntgabe = werte.get("bekanntgabe_am")
    vertreter = werte.get("vertreter")
    richtung = werte.get("richtung")
    umfang = werte.get("umfang")
    von = werte.get("von")
    gueltig_bis = werte.get("gueltig_bis")
    zahlbar_bis = werte.get("zahlbar_bis")
    art = Ereignistyp(typ)
    return Ereignis(
        art,
        datum,
        versaeumnisurteil=bool(werte.get("versaeumnisurteil", False)),
        bekanntgabe_am=date.fromisoformat(bekanntgabe) if bekanntgabe else None,
        gericht_land=werte.get("gericht_land"),
        zurueckgegeben=bool(werte.get("zurueckgegeben", False)),
        rate=betrag(werte["rate"]) if "rate" in werte else None,
        dr_aktenzeichen=werte.get("dr_aktenzeichen"),
        gerichtsvollzieher=werte.get("gerichtsvollzieher"),
        vertreter_id=uuid.UUID(vertreter) if vertreter else None,
        titel_id=titel_id,
        uhrzeit=uhrzeit,
        richtung=Schriftrichtung(richtung) if richtung else None,
        art=werte.get("art"),
        umfang=(
            None
            if not umfang
            else Erlassumfang(umfang)
            if art is Ereignistyp.ERLASS
            else Bestreitensumfang(umfang)
        ),
        bestritten_betrag=(
            betrag(werte["bestritten_betrag"]) if "bestritten_betrag" in werte else None
        ),
        von=Vergleichspartei(von) if von else None,
        betrag=betrag(werte["betrag"]) if "betrag" in werte else None,
        gueltig_bis=date.fromisoformat(gueltig_bis) if gueltig_bis else None,
        zahlbar_bis=date.fromisoformat(zahlbar_bis) if zahlbar_bis else None,
        bestandteile=tuple(str(k) for k in werte.get("bestandteile", ())),
    )


# --- Hilfen -------------------------------------------------------------------------------------


def setze_oeffentlich_rechtlich(session: Session, *, akte_id: uuid.UUID, wert: bool) -> None:
    """Kennzeichen öffentlich-rechtlich setzen oder entfernen (E-59, P-26).

    Das Kennzeichen ist eine Angabe des Nutzers; Fristen und Verjährung folgen daraus und werden
    nie gespeichert. Auch eine als irrtümlich angelegt geschlossene Akte nimmt es an; E-46 sperrt
    nur Ereignisse, Zahlungen und Bestandteile.

    Raises:
        AkteUnbekanntError: wenn es die Akte nicht gibt.
    """
    akte = _akte(session, akte_id)
    if akte.oeffentlich_rechtlich != wert:
        akte.oeffentlich_rechtlich = wert
        session.flush()


def _akte(session: Session, akte_id: uuid.UUID) -> Akte:
    akte = session.get(Akte, akte_id)
    if akte is None:
        raise AkteUnbekanntError(str(akte_id))
    return akte


def _offene_akte(session: Session, akte_id: uuid.UUID) -> Akte:
    """Akte, die noch etwas annimmt (E-46)."""
    akte = _akte(session, akte_id)
    pruefe_offen(session, akte_id)
    return akte


def _ereignis(session: Session, akte_id: uuid.UUID, ereignis_id: uuid.UUID) -> EreignisZeile:
    zeile = session.get(EreignisZeile, ereignis_id)
    if zeile is None or zeile.akte_id != akte_id:
        raise EreignisUnbekanntError(str(ereignis_id))
    return zeile


def _konten_des_haushalts(session: Session, haushalt_id: uuid.UUID) -> None:
    """Konten je Haushalt anlegen, die noch fehlen (Kap. 4.2)."""
    if session.get(Haushalt, haushalt_id) is None:
        msg = f"Unbekannter Haushalt {haushalt_id}."
        raise EingabeUngueltigError(msg)
    for rolle, kontoart, bezeichnung in (EROEFFNUNG, ZINSAUFWAND, KOSTENAUFWAND):
        haushaltskonto(
            session,
            haushalt_id=haushalt_id,
            rolle=rolle,
            kontoart=kontoart,
            bezeichnung=bezeichnung,
        )
    externe_mittel(session, haushalt_id)


def erlasskonto(session: Session, haushalt_id: uuid.UUID) -> Konto:
    """Ertragskonto „Erlass“ des Haushalts; legt es an, wenn es fehlt (Kap. 4.2, E-58).

    Es entsteht bei der ersten Festschreibung, die einen Erlass bucht.
    """
    rolle, kontoart, bezeichnung = ERLASS
    return haushaltskonto(
        session, haushalt_id=haushalt_id, rolle=rolle, kontoart=kontoart, bezeichnung=bezeichnung
    )


def finde_konto(session: Session, haushalt_id: uuid.UUID, rolle: str) -> Konto | None:
    """Konto des Haushalts mit dieser Rolle (Kap. 4.2); ``None``, wenn es fehlt."""
    return finde_haushaltskonto(session, haushalt_id, rolle)


def _konto_mit_rolle(session: Session, haushalt_id: uuid.UUID, rolle: str) -> Konto:
    konto = finde_konto(session, haushalt_id, rolle)
    if konto is None:
        msg = f"Konto {rolle} fehlt im Haushalt."
        raise LookupError(msg)
    return konto


def _verknuepfe(
    session: Session, akte: Akte, rolle: str, kontoart: Kontoart, bezeichnung: str
) -> Konto:
    konto = lege_konto_an(
        session,
        haushalt_id=akte.haushalt_id,
        kontoart=kontoart,
        rolle=rolle,
        bezeichnung=bezeichnung,
    )
    session.add(AkteKonto(akte_id=akte.id, konto_id=konto.id))
    session.flush()
    sperre_neues_konto(session, akte.id, konto.id)
    return konto


def zahlungskonto_id(session: Session, akte_id: uuid.UUID) -> uuid.UUID:
    return _zahlungskonto(session, akte_id).id


def _zahlungskonto(session: Session, akte_id: uuid.UUID) -> Konto:
    return session.scalars(
        select(Konto)
        .join(AkteKonto, AkteKonto.konto_id == Konto.id)
        .where(AkteKonto.akte_id == akte_id, Konto.rolle == ROLLE_ZAHLUNGEN)
    ).one()
