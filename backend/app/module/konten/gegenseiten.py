# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten, die nur als Gegenseite vorkommen: vorschlagen, Antworten umsetzen und
zurücknehmen (Fachkonzept Kap. 5.10, Nummern 18 bis 26, Kap. 8, 11.1; E-80).

Eine Antwort macht Umsätze zu Umschichtungen, auf Wunsch mit einem Konto als Ziel. Für dieses
Konto entsteht dabei kein Umsatz, und kein Kontostand ändert sich. Vorschläge, Antworten und Namen
gehören der Person, deren Konten es sind. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from typing import Final

from sqlalchemy import ColumnElement, and_, delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.sicherheit.entfernen import REGISTER as ENTFERNREGISTER
from app.kern.texte import lies_text, lies_texte, setze_texte
from app.kern.wechselkurse import aelteste_tage, lade_kursbuch
from app.module.konten.auszug.datei import Ort
from app.module.konten.auszug.erkennung import Kontenbestand, lade_bestand
from app.module.konten.auszug.umbuchung import NULL, Paar, Seite, mit_ziel
from app.module.konten.auszug.vorlagen import VORLAGEN, beginn, vorlage_von
from app.module.konten.buchung import Weise
from app.module.konten.db import (
    EIGENER_NAME,
    GEGENSEITE,
    KONTOMERKMAL,
    NAME_LAENGE,
    UMSATZ,
    Auszugsformat,
    Bankkonto,
    EigenerName,
    Fondszeile,
    Gegenseite,
    Gegenseitenantwort,
    GegenseiteVorher,
    Kontomerkmal,
    Kontotyp,
    Namensherkunft,
    Umbuchung,
    Umsatzimport,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.hinweise import (
    Fund,
    Hinweis,
    Hinweisgeber,
    Vorschlag,
    fasse_zusammen,
    geprueft_name,
    ist_frage,
    nennen_dasselbe,
    nennt_geldmarkt,
    ohne_andere_seite,
    vergleichbar,
)
from app.module.konten.kategorien import (
    gebuehrenkategorie,
    ohne_kategorie,
    sperre_eigene_konten,
    umgebucht,
    verknuepft,
)
from app.module.konten.konten import Kontoangaben, eigenes_konto, gepruefte_iban, lege_bankkonto_an
from app.module.konten.zeilen import (
    Buchungsauftrag,
    buche_zeilen,
    konten_von,
    loese_zeilen,
    vergiss_vorher,
)


@dataclass(frozen=True, slots=True)
class Gegenseitenwahl:
    """Was die Person zu einem Vorschlag sagt. Bei ``KONTO`` steht genau eines von ``neu``,
    ``konto`` und ``wie`` da."""

    kennung: str = field(repr=False)
    antwort: Gegenseitenantwort
    neu: Kontoangaben | None = None
    """Angaben eines neuen Kontos, ohne Hauptkonto."""
    hauptkonto: Ort | None = None
    """Nur mit ``neu``. ``Neu`` ist hier und bei ``konto`` ein Konto der Datei nach seiner
    Nummer."""
    konto: Ort | None = None
    wie: str | None = field(default=None, repr=False)
    """Kennung eines anderen Vorschlags, der in derselben Anfrage ein Konto bekommt."""
    mitnehmen: bool = False
    """Auch Umsätze mit Kategorie oder Zahlung einordnen."""


@dataclass(frozen=True, slots=True)
class Beantwortet:
    id: uuid.UUID
    text: str | None = field(repr=False)
    """Fehlt, wenn er sich nicht öffnen lässt."""
    antwort: Gegenseitenantwort
    bankkonto_id: uuid.UUID | None
    konto_neu: bool
    umsaetze: int


@dataclass(frozen=True, slots=True)
class Name:
    id: uuid.UUID
    name: str = field(repr=False)
    herkunft: Namensherkunft


@dataclass(frozen=True, slots=True)
class Uebersicht:
    namen: tuple[Name, ...]
    vorschlaege: tuple[Vorschlag, ...]
    beantwortet: tuple[Beantwortet, ...]


@dataclass(frozen=True, slots=True)
class Ergebnis:
    id: uuid.UUID
    bankkonto_id: uuid.UUID | None
    eingeordnet: int
    umgebucht: int
    """So viele davon haben ihre andere Seite schon gefunden."""


@dataclass(frozen=True, slots=True)
class Rueckweg:
    umsaetze: int
    konto_entfernt: bool


@dataclass(frozen=True, slots=True)
class Gespeichert:
    """Ein gebuchter Umsatz mit Hinweis."""

    umsatz_id: uuid.UUID
    fund: Fund
    eingeordnet: bool = False
    """Nach einer Antwort; er zählt nur noch als mögliche andere Seite."""


HOECHSTENS_NAMEN: Final = 5
"""So viele Schreibweisen ihres Namens gibt eine Person von Hand an."""


# --- Namen ------------------------------------------------------------------------------------


def lies_namen(session: Session, person: Person, bund: Schluesselbund) -> tuple[Name, ...]:
    ergebnis: list[Name] = []
    for zeile in session.scalars(
        select(EigenerName)
        .where(EigenerName.eigentuemer_id == person.benutzer_id)
        .order_by(EigenerName.herkunft.desc(), EigenerName.id)
    ):
        name = lies_texte(bund, EIGENER_NAME, zeile)["name"]
        if isinstance(name, str):
            ergebnis.append(Name(zeile.id, name, Namensherkunft(zeile.herkunft)))
    return tuple(ergebnis)


def _speichere_name(
    session: Session, person: Person, bund: Schluesselbund, name: str, herkunft: Namensherkunft
) -> uuid.UUID:
    zeile = EigenerName(
        id=uuid.uuid4(),  # steht in den Zusatzdaten des Texts
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        herkunft=herkunft.value,
    )
    setze_texte(bund, EIGENER_NAME, zeile, {"name": name})
    session.add(zeile)
    return zeile.id


def nenne_namen(session: Session, *, person: Person, bund: Schluesselbund, name: str) -> uuid.UUID:
    """Die freiwillige Angabe „Auf diesen Namen laufen meine Konten“, je Schreibweise einmal.
    Liefert die ID, auch wenn der Name schon bekannt ist.

    Raises:
        EingabeUngueltigError: wenn es nur ein Teil eines Namens ist.
        NichtMoeglichError: wenn es schon fünf sind.
    """
    neu = geprueft_name(name)
    sperre_eigene_konten(session, person)
    namen = lies_namen(session, person, bund)
    bekannt = next((n for n in namen if vergleichbar(n.name) == vergleichbar(neu)), None)
    if bekannt is not None:
        return bekannt.id
    if sum(n.herkunft is Namensherkunft.HAND for n in namen) >= HOECHSTENS_NAMEN:
        msg = "Mehr als fünf Namen gehen nicht. Vergiss einen, um einen anderen anzugeben."
        raise NichtMoeglichError(msg)
    name_id = _speichere_name(session, person, bund, neu, Namensherkunft.HAND)
    session.flush()
    return name_id


def loesche_namen(session: Session, *, person: Person, name_id: uuid.UUID) -> None:
    """Raises:
    UnbekanntError: wenn es ihn nicht gibt oder er einer anderen Person gehört.
    """
    zeile = session.get(EigenerName, name_id)
    if zeile is None or zeile.eigentuemer_id != person.benutzer_id:
        raise UnbekanntError(str(name_id))
    session.delete(zeile)
    session.flush()


def ganze_namen(inhaber: Iterable[str]) -> list[str]:
    """Kontoinhaber einer Datei, die als ganzer Name zählen."""
    return [n for n in inhaber if len(n.split()) > 1 and len(n) <= NAME_LAENGE]


def merke_inhaber(
    session: Session, person: Person, bund: Schluesselbund, inhaber: Iterable[str]
) -> None:
    """Neue Kontoinhaber aus einer Datei speichern (Kap. 8)."""
    bekannt = {vergleichbar(n.name) for n in lies_namen(session, person, bund)}
    for name in ganze_namen(inhaber):
        if vergleichbar(name) not in bekannt:
            bekannt.add(vergleichbar(name))
            _speichere_name(session, person, bund, name, Namensherkunft.AUSZUG)
    session.flush()


# --- Vorschlagen --------------------------------------------------------------------------------


def lade_antworten(session: Session, person: Person, bund: Schluesselbund) -> dict[str, Gegenseite]:
    """Frühere Antworten der Person nach ihrer Kennung."""
    ergebnis: dict[str, Gegenseite] = {}
    for zeile in session.scalars(
        select(Gegenseite)
        .where(Gegenseite.eigentuemer_id == person.benutzer_id)
        .order_by(Gegenseite.angelegt_am, Gegenseite.id)
    ):
        kennung = lies_texte(bund, GEGENSEITE, zeile)["kennung"]
        if isinstance(kennung, str):
            ergebnis[kennung] = zeile
    return ergebnis


def hinweisgeber(
    session: Session, person: Person, bund: Schluesselbund, inhaber: Iterable[str] = ()
) -> Hinweisgeber:
    namen = [n.name for n in lies_namen(session, person, bund)]
    return Hinweisgeber([*namen, *ganze_namen(inhaber)])


def _text(
    bund: Schluesselbund, umsatz_id: uuid.UUID, version: int, spalte: str, inhalt: bytes | None
) -> str | None:
    gelesen = lies_text(bund, UMSATZ, spalte, umsatz_id, version, inhalt)
    return gelesen if isinstance(gelesen, str) else None


def herkunft_aus(
    merkmal: str | None, dateiformat: str | None, des_kontos: Collection[Auszugsformat]
) -> Collection[Auszugsformat]:
    """Vorlagen, deren Vorsilben bei einem Umsatz zählen (Kap. 8). Das Merkmal sagt es genau; ein
    CSV-Profil trägt keine Herkunft, dort genügt die Vorlage des Kontos."""
    vorlage = None if merkmal is None else vorlage_von(merkmal)
    if vorlage is not None:
        return (vorlage,)
    return des_kontos if dateiformat == Auszugsformat.CSV.value else ()


def mit_frueherer_antwort(
    hinweis: Hinweis, konto: Ort, antworten: Mapping[str, Gegenseite]
) -> Hinweis:
    """Eine Antwort zur früheren Kennung gilt weiter; der Hinweis trägt dann diese. Nennt sie das
    Konto des Umsatzes selbst, sagt sie über dessen andere Seite nichts."""
    if hinweis.fruehere_kennung is None or hinweis.kennung in antworten:
        return hinweis
    antwort = antworten.get(hinweis.fruehere_kennung)
    if antwort is None or antwort.bankkonto_id == konto:
        return hinweis
    return replace(hinweis, kennung=hinweis.fruehere_kennung)


def passende_konten(
    bestand: Kontenbestand, antworten: Mapping[str, Gegenseite], hinweis: Hinweis
) -> list[uuid.UUID]:
    """Eigene offene Konten, die es wirklich schon sein können (Kap. 8): das Konto, das die Vorlage
    eindeutig nennt, oder das einer früheren Antwort zum selben Text, wenn nur die Währung des
    Umsatzkontos abweicht. Nennt der Text einen Geldmarktfonds, ist es jeder derselben Bank und
    Währung; auch ein Umtausch kann direkt in einen gehen (E-84)."""
    if hinweis.dateikonto is not None or nennt_geldmarkt(hinweis.kennung):
        arten = {hinweis.art.value}
        if hinweis.umtausch:
            arten.add(Kontotyp.GELDMARKTFONDS.value)
        return [
            k.id
            for k in bestand.konten.values()
            if not k.topf
            and k.geschlossen_am is None
            and k.art in arten
            and k.waehrung == hinweis.waehrung
            and vergleichbar(bestand.banken.get(k.id, "")) == vergleichbar(hinweis.bank or "")
        ]
    if not hinweis.waehrung_vermutet:
        return []
    genannt = {
        antwort.bankkonto_id
        for kennung, antwort in antworten.items()
        if antwort.bankkonto_id is not None and nennen_dasselbe(kennung, hinweis.kennung)
    }
    return [k.id for k in bestand.konten.values() if k.id in genannt and k.geschlossen_am is None]


def suche(
    session: Session,
    bund: Schluesselbund,
    bestand: Kontenbestand,
    geber: Hinweisgeber,
    antworten: Mapping[str, Gegenseite],
) -> list[Gespeichert]:
    """Gebuchte Umsätze aller Konten der Person mit einem Hinweis, ohne Umbuchungen."""
    mit_kategorie = exists().where(UmsatzKategorie.umsatz_id == UmsatzZeile.id)
    vorlagen_je_konto = bestand.vorlagen_je_konto()
    ergebnis: list[Gespeichert] = []
    for z in session.execute(
        select(
            UmsatzZeile.id,
            UmsatzZeile.bankkonto_id,
            UmsatzZeile.buchungstag,
            UmsatzZeile.betrag,
            UmsatzZeile.umgeschichtet,
            UmsatzZeile.gegenueber,
            UmsatzZeile.verwendungszweck,
            UmsatzZeile.gegen_iban,
            UmsatzZeile.merkmal,
            UmsatzZeile.schluesselversion,
            UmsatzZeile.gegenseite_id,
            or_(mit_kategorie, verknuepft()).label("zugeordnet"),
            Umsatzimport.format,
        )
        .outerjoin(Umsatzimport, Umsatzimport.id == UmsatzZeile.import_id)
        .where(
            UmsatzZeile.bankkonto_id.in_(bestand.konten.keys()),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            ~umgebucht(),
        )
    ):
        if z.schluesselversion is None:  # Ein Umsatz ohne Texte.
            continue
        oeffne = partial(_text, bund, z.id, z.schluesselversion)
        waehrung = bestand.konten[z.bankkonto_id].waehrung
        gegenueber = oeffne("gegenueber", z.gegenueber)
        zweck = None if gegenueber else oeffne("verwendungszweck", z.verwendungszweck)
        if geber.finde(gegenueber, zweck, None, waehrung, VORLAGEN) is None:
            continue
        # Erst jetzt den Rest entschlüsseln; die meisten Umsätze haben keinen Hinweis.
        merkmal = oeffne("merkmal", z.merkmal)
        konto = bestand.uebergeordnet(z.bankkonto_id)
        hinweis = geber.finde(
            gegenueber,
            zweck,
            oeffne("gegen_iban", z.gegen_iban),
            waehrung,
            herkunft_aus(merkmal, z.format, vorlagen_je_konto.get(konto, ())),
            Kontotyp(bestand.konten[konto].art),
        )
        if hinweis is None:
            continue
        hinweis = mit_frueherer_antwort(hinweis, konto, antworten)
        ergebnis.append(
            Gespeichert(
                z.id,
                Fund(
                    hinweis=hinweis,
                    konto=konto,
                    waehrung=waehrung,
                    tag=z.buchungstag,
                    betrag=z.betrag,
                    beginn=None if merkmal is None else beginn(merkmal),
                    umgeschichtet=z.umgeschichtet,
                    zugeordnet=z.zugeordnet,
                ),
                eingeordnet=z.gegenseite_id is not None,
            )
        )
    return ergebnis


def _lege_zusammen(
    bestand: Kontenbestand, antworten: Mapping[str, Gegenseite], funde: Iterable[Fund]
) -> tuple[Vorschlag, ...]:

    def oberstes(ort: Ort) -> Ort:
        konto = bestand.konten.get(ort) if isinstance(ort, uuid.UUID) else None
        return ort if konto is None else konto.hauptkonto_id or konto.id

    return fasse_zusammen(funde, oberstes, partial(passende_konten, bestand, antworten))


def lies_uebersicht(session: Session, *, person: Person, bund: Schluesselbund) -> Uebersicht:
    """Vorschläge für alle gespeicherten Umsätze, frühere Antworten und eigene Namen."""
    bestand = lade_bestand(session, person, bund)
    antworten = lade_antworten(session, person, bund)
    anzahl = dict(
        session.execute(
            select(UmsatzZeile.gegenseite_id, func.count())
            .where(UmsatzZeile.gegenseite_id.in_([a.id for a in antworten.values()]))
            .group_by(UmsatzZeile.gegenseite_id)
        ).all()
    )
    return Uebersicht(
        namen=lies_namen(session, person, bund),
        vorschlaege=_lege_zusammen(
            bestand,
            antworten,
            (g.fund for g in _offene(session, person, bund, bestand, antworten)),
        ),
        beantwortet=tuple(
            Beantwortet(
                id=a.id,
                text=text if isinstance(text, str) else None,
                antwort=Gegenseitenantwort(a.antwort),
                bankkonto_id=a.bankkonto_id,
                konto_neu=a.konto_neu,
                umsaetze=anzahl.get(a.id, 0),
            )
            for a in antworten.values()
            for text in (lies_texte(bund, GEGENSEITE, a)["text"],)
        ),
    )


def _offene(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    bestand: Kontenbestand,
    antworten: Mapping[str, Gegenseite],
) -> list[Gespeichert]:
    """Gespeicherte Umsätze, zu denen die Person gefragt wird."""
    alle = suche(session, bund, bestand, hinweisgeber(session, person, bund), antworten)
    bleiben = {id(f) for f in ohne_andere_seite(g.fund for g in alle)}
    ibans = set(bestand.ibans.values())
    return [
        g
        for g in alle
        if not g.eingeordnet
        and id(g.fund) in bleiben
        and ist_frage(g.fund.hinweis, antworten, ibans)
    ]


# --- Beantworten --------------------------------------------------------------------------------


def beantworte(
    session: Session, *, person: Person, bund: Schluesselbund, antwort: Gegenseitenwahl
) -> Ergebnis:
    """Einen Vorschlag für gespeicherte Umsätze beantworten (Kap. 5.10, Nummern 20 bis 23).

    Raises:
        EingabeUngueltigError: wenn es den Vorschlag nicht mehr gibt oder die Antwort nicht passt.
        UnbekanntError, KeinRechtError: wenn das Konto der Person nicht gehört.
        NichtMoeglichError: wenn das Konto nicht Ziel sein kann.
    """
    sperre_eigene_konten(session, person)
    bestand = lade_bestand(session, person, bund)
    antworten = lade_antworten(session, person, bund)
    funde = _offene(session, person, bund, bestand, antworten)
    vorschlaege = {
        v.hinweis.kennung: v for v in _lege_zusammen(bestand, antworten, (g.fund for g in funde))
    }

    def konto_von(ort: Ort) -> uuid.UUID:
        if not isinstance(ort, uuid.UUID):  # Neue Konten einer Datei gibt es hier nicht.
            raise UnbekanntError(str(ort))
        return ort

    gegenseite = lege_fest(
        session,
        person=person,
        bund=bund,
        antworten=[antwort],
        vorschlaege=vorschlaege,
        konto_von=konto_von,
    )[antwort.kennung]
    eigene = [g for g in funde if g.fund.hinweis.kennung == antwort.kennung]
    if all(g.fund.konto == gegenseite.bankkonto_id for g in eigene):
        msg = (
            "Diese Umsätze stehen selbst auf diesem Konto. Wähle das Konto, zu dem das Geld ging"
            " oder von dem es kam."
        )
        raise NichtMoeglichError(msg)
    return Ergebnis(
        id=gegenseite.id,
        bankkonto_id=gegenseite.bankkonto_id,
        eingeordnet=ordne_ein(
            session,
            {antwort.kennung: gegenseite},
            eigene,
            {antwort.kennung} if antwort.mitnehmen else set(),
        ),
        umgebucht=verbinde_mit_ziel(
            session,
            person=person,
            bund=bund,
            konto_ids=[] if gegenseite.bankkonto_id is None else [gegenseite.bankkonto_id],
        ),
    )


def lege_fest(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    antworten: Sequence[Gegenseitenwahl],
    vorschlaege: Mapping[str, Vorschlag],
    konto_von: Callable[[Ort], uuid.UUID],
) -> dict[str, Gegenseite]:
    """Antworten speichern und neue Konten anlegen; Umsätze ändert das noch nicht. Liefert je
    Kennung den Eintrag.

    Raises:
        EingabeUngueltigError, UnbekanntError, KeinRechtError, NichtMoeglichError: siehe
            ``beantworte``.
    """
    ergebnis: dict[str, Gegenseite] = {}
    # Wer auf einen anderen Vorschlag verweist, kommt nach ihm.
    for antwort in sorted(antworten, key=lambda a: a.wie is not None):
        vorschlag = vorschlaege.get(antwort.kennung)
        if vorschlag is None or antwort.kennung in ergebnis:
            msg = "Einen dieser Vorschläge gibt es nicht mehr. Lade die Seite neu."
            raise EingabeUngueltigError(msg)
        konto_id: uuid.UUID | None = None
        if antwort.antwort is Gegenseitenantwort.KONTO:
            konto_id = _zielkonto(
                session, person, bund, antwort, vorschlag.hinweis, ergebnis, konto_von
            )
        eintrag = Gegenseite(
            id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte
            haushalt_id=person.haushalt_id,
            eigentuemer_id=person.benutzer_id,
            antwort=antwort.antwort.value,
            bankkonto_id=konto_id,
            konto_neu=antwort.neu is not None and konto_id is not None,
        )
        setze_texte(
            bund,
            GEGENSEITE,
            eintrag,
            {"kennung": antwort.kennung, "text": " · ".join(vorschlag.texte)},
        )
        session.add(eintrag)
        ergebnis[antwort.kennung] = eintrag
    session.flush()
    return ergebnis


def _zielkonto(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    antwort: Gegenseitenwahl,
    hinweis: Hinweis,
    schon: Mapping[str, Gegenseite],
    konto_von: Callable[[Ort], uuid.UUID],
) -> uuid.UUID:
    if sum(a is not None for a in (antwort.neu, antwort.konto, antwort.wie)) != 1:
        msg = "Gib an, welches Konto es ist."
        raise EingabeUngueltigError(msg)
    if antwort.neu is not None:
        haupt = antwort.hauptkonto
        konto_id = lege_bankkonto_an(
            session,
            person=person,
            bund=bund,
            angaben=replace(
                antwort.neu,
                bank=hinweis.bank,
                iban=_gueltige_iban(hinweis.iban),
                hauptkonto_id=None if haupt is None else konto_von(haupt),
            ),
        )
        if antwort.neu.art is not Kontotyp.GELDMARKTFONDS:  # Seine Datei nennt die ISIN.
            _merke_dateikonto(session, person, bund, hinweis, konto_id, antwort.neu.waehrung)
        return konto_id
    if antwort.wie is not None:
        anderer = schon.get(antwort.wie)
        if anderer is None or anderer.bankkonto_id is None:
            msg = "Der andere Vorschlag bekommt kein Konto. Wähle für diesen selbst eines."
            raise EingabeUngueltigError(msg)
        return anderer.bankkonto_id
    if antwort.konto is None:
        raise AssertionError
    konto = eigenes_konto(session, person, konto_von(antwort.konto))
    if konto.topf:
        msg = "Ein Topf kann es nicht sein. Wähle das Konto darüber oder ein anderes."
        raise NichtMoeglichError(msg)
    return konto.id


def _gueltige_iban(iban: str | None) -> str | None:
    try:
        return gepruefte_iban(iban)
    except EingabeUngueltigError:
        return None


def _merke_dateikonto(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    hinweis: Hinweis,
    konto_id: uuid.UUID,
    waehrung: str | None,
) -> None:
    """Damit die eigene Datei des Kontos später gleich dorthin geht (Kap. 8)."""
    kennung = hinweis.dateikonto
    if kennung is None or kennung.waehrung != waehrung:
        return
    if kennung.als_text() in lade_bestand(session, person, bund).gemerkt:
        return
    eintrag = Kontomerkmal(
        id=uuid.uuid4(),  # steht in den Zusatzdaten des Texts
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        bankkonto_id=konto_id,
    )
    setze_texte(bund, KONTOMERKMAL, eintrag, {"merkmal": kennung.als_text()})
    session.add(eintrag)
    session.flush()


def ordne_ein(
    session: Session,
    gegenseiten: Mapping[str, Gegenseite],
    funde: Sequence[Gespeichert],
    mitnehmen: Collection[str],
) -> int:
    """Gespeicherte Umsätze nach neuen Antworten einordnen; liefert ihre Zahl. Ihre Konten sind
    gesperrt."""
    gewaehlt: dict[uuid.UUID, tuple[Fund, Gegenseite]] = {}
    for g in funde:
        eintrag = gegenseiten.get(g.fund.hinweis.kennung)
        if (
            eintrag is not None
            and eintrag.antwort != Gegenseitenantwort.FREMD.value
            and g.fund.konto != eintrag.bankkonto_id
            and (not g.fund.zugeordnet or g.fund.hinweis.kennung in mitnehmen)
        ):
            gewaehlt[g.umsatz_id] = (g.fund, eintrag)
    if not gewaehlt:
        return 0
    zeilen = session.scalars(
        # Was beim selben Einlesen schon seine andere Seite fand, bleibt Umbuchung.
        select(UmsatzZeile).where(UmsatzZeile.id.in_(gewaehlt), ~umgebucht())
    ).all()
    _merke_vorher(session, [z.id for z in zeilen if gewaehlt[z.id][0].zugeordnet])
    konten = konten_von(session, zeilen)
    auftraege: list[Buchungsauftrag] = []
    for zeile in zeilen:
        fund, eintrag = gewaehlt[zeile.id]
        if fund.umgeschichtet:  # Die Buchung ist schon die richtige.
            zeile.gegenseite_id, zeile.war_umgeschichtet = eintrag.id, True
        else:
            auftraege.append(
                Buchungsauftrag(
                    konten[zeile.bankkonto_id],
                    zeile,
                    Weise.UMSCHICHTUNG,
                    gegenseite_id=eintrag.id,
                )
            )
    buche_zeilen(session, auftraege)
    session.flush()
    return len(zeilen)


def _merke_vorher(session: Session, umsatz_ids: Collection[uuid.UUID]) -> None:
    """Kategorien und Zahlungen mitgenommener Umsätze für den Rückweg festhalten. Die Kategorien
    entfernt danach die Buchung, die Verknüpfungen diese Funktion."""
    if not umsatz_ids:
        return
    session.add_all(
        GegenseiteVorher(umsatz_id=t.umsatz_id, kategorie_id=t.kategorie_id, betrag=t.betrag)
        for t in session.scalars(
            select(UmsatzKategorie).where(UmsatzKategorie.umsatz_id.in_(umsatz_ids))
        )
    )
    for v in session.scalars(
        select(UmsatzVerknuepfung).where(UmsatzVerknuepfung.umsatz_id.in_(umsatz_ids))
    ).all():
        session.add(
            GegenseiteVorher(
                umsatz_id=v.umsatz_id,
                buchung_id=v.buchung_id,
                quelle=v.quelle,
                ziel=v.ziel,
                euro_betrag=v.euro_betrag,
            )
        )
        session.delete(v)
    session.flush()


def ordne_neue_ein(
    session: Session, *, person: Person, bund: Schluesselbund, umsatz_id: uuid.UUID
) -> None:
    """Einen eben von Hand erfassten, korrigierten oder als eigenen Umsatz bestätigten nach einer
    früheren Antwort einordnen (Kap. 5.10, Nummer 24)."""
    antworten = lade_antworten(session, person, bund)
    if not antworten:
        return
    zeile = session.scalar(select(UmsatzZeile).where(UmsatzZeile.id == umsatz_id, ohne_kategorie()))
    if zeile is None:
        return
    konto = session.get_one(Bankkonto, zeile.bankkonto_id)
    gelesen = lies_texte(bund, UMSATZ, zeile)
    gegenueber, zweck, iban, merkmal = (
        wert if isinstance(wert := gelesen[spalte], str) else None
        for spalte in ("gegenueber", "verwendungszweck", "gegen_iban", "merkmal")
    )
    bestand = lade_bestand(session, person, bund)
    uebergeordnet = bestand.uebergeordnet(konto.id)
    hinweis = hinweisgeber(session, person, bund).finde(
        gegenueber,
        zweck,
        iban,
        konto.waehrung,
        herkunft_aus(
            merkmal,
            session.scalar(select(Umsatzimport.format).where(Umsatzimport.id == zeile.import_id)),
            bestand.vorlagen_je_konto().get(uebergeordnet, ()),
        ),
        Kontotyp(bestand.konten[uebergeordnet].art),
    )
    if hinweis is None:
        return
    fund = Fund(
        hinweis=mit_frueherer_antwort(hinweis, uebergeordnet, antworten),
        konto=uebergeordnet,
        waehrung=konto.waehrung,
        tag=zeile.buchungstag,
        betrag=zeile.betrag,
    )
    ordne_ein(session, antworten, [Gespeichert(zeile.id, fund)], set())


# --- Paare --------------------------------------------------------------------------------------


def seiten_an(
    session: Session,
    bund: Schluesselbund,
    bestand: Kontenbestand,
    konto_ids: Collection[uuid.UUID],
    zeitraum: tuple[date, date] | None = None,
    *,
    neu: bool,
) -> list[Seite]:
    """Gespeicherte Umschichtungen mit einem dieser Konten als Ziel und die Umsätze dieser Konten,
    die ihre andere Seite sein können (Kap. 5.10, Nummer 23), außer beim Geldmarktfonds."""
    ids = [
        k.id
        for k in bestand.konten.values()
        if (k.id in konto_ids or (k.topf and k.hauptkonto_id in konto_ids))
        and k.art != Kontotyp.GELDMARKTFONDS.value  # Kap. 5.11: keine einzelnen Paare
    ]
    if not ids:
        return []
    frage = (
        select(UmsatzZeile, Gegenseite.bankkonto_id)
        .outerjoin(Gegenseite, Gegenseite.id == UmsatzZeile.gegenseite_id)
        .where(
            UmsatzZeile.bankkonto_id.in_(bestand.konten.keys()),
            or_(
                and_(UmsatzZeile.umgeschichtet, Gegenseite.bankkonto_id.in_(ids)),
                and_(
                    UmsatzZeile.bankkonto_id.in_(ids),
                    or_(
                        ohne_kategorie(),
                        and_(UmsatzZeile.umgeschichtet, Gegenseite.bankkonto_id.is_not(None)),
                    ),
                ),
            ),
        )
    )
    if zeitraum is not None:
        frage = frage.where(UmsatzZeile.buchungstag.between(*zeitraum))
    ergebnis: list[Seite] = []
    for zeile, ziel in session.execute(frage):
        merkmal = text = None
        if zeile.merkmal is not None and zeile.schluesselversion is not None:
            oeffne = partial(_text, bund, zeile.id, zeile.schluesselversion)
            merkmal = oeffne("merkmal", zeile.merkmal)
            text = oeffne("gegenueber", zeile.gegenueber)
        ergebnis.append(
            Seite(
                platz=zeile.id,
                konto=bestand.uebergeordnet(zeile.bankkonto_id),
                waehrung=bestand.konten[zeile.bankkonto_id].waehrung,
                tag=zeile.buchungstag,
                betrag=zeile.betrag,
                neu=neu,
                beginn=None if merkmal is None else beginn(merkmal),
                text=text,
                gebuehr=zeile.gebuehr or NULL,
                ziel=ziel,
            )
        )
    return ergebnis


def paare_mit_ziel(
    session: Session, person: Person, seiten: Sequence[Seite], *, mit_gebuehr: bool
) -> list[Paar]:
    """Eindeutige Paare; Beträge verschiedener Währungen vergleicht der Kurs ihres Tages."""
    kursbuch = lade_kursbuch(
        session, person.benutzer_id, aelteste_tage((s.waehrung, s.tag) for s in seiten)
    )
    return mit_ziel(
        seiten,
        wert=lambda s: kursbuch.in_euro(abs(s.betrag), s.waehrung, s.tag),
        mit_gebuehr=mit_gebuehr,
    )


def verbinde_mit_ziel(
    session: Session, *, person: Person, bund: Schluesselbund, konto_ids: Collection[uuid.UUID]
) -> int:
    """Umschichtungen, deren Ziel eines dieser Konten ist, mit ihrer anderen Seite verknüpfen,
    soweit sie schon gespeichert und eindeutig ist. Liefert die Zahl der Paare."""
    if not konto_ids:
        return 0
    bestand = lade_bestand(session, person, bund)
    seiten = seiten_an(session, bund, bestand, konto_ids, neu=True)
    kategorie_id = gebuehrenkategorie(session, person=person, bund=bund)
    paare = paare_mit_ziel(session, person, seiten, mit_gebuehr=kategorie_id is not None)
    ids = [s.platz for p in paare for s in (p.abgang, p.zugang)]
    zeilen = {z.id: z for z in session.scalars(select(UmsatzZeile).where(UmsatzZeile.id.in_(ids)))}
    konten = konten_von(session, list(zeilen.values()))
    auftraege: list[Buchungsauftrag] = []
    umbuchungen: list[Umbuchung] = []
    for paar in paare:
        weise = Weise.UMTAUSCH if paar.umtausch else Weise.UMBUCHUNG
        ab, zu = (zeilen[uuid.UUID(str(s.platz))] for s in (paar.abgang, paar.zugang))
        gebuehr = paar.gebuehr if paar.umtausch else None
        auftraege += [
            Buchungsauftrag(konten[ab.bankkonto_id], ab, weise, gebuehr),
            Buchungsauftrag(konten[zu.bankkonto_id], zu, weise),
        ]
        umbuchungen.append(
            Umbuchung(
                abgang_id=ab.id,
                zugang_id=zu.id,
                gebuehr=gebuehr,
                gebuehr_kategorie_id=None if gebuehr is None else kategorie_id,
            )
        )
    buche_zeilen(session, auftraege)
    session.add_all(umbuchungen)
    session.flush()
    return len(paare)


# --- Rückgängig -----------------------------------------------------------------------------------


def nimm_zurueck(session: Session, *, person: Person, gegenseite_id: uuid.UUID) -> Rueckweg:
    """Eine Antwort zurücknehmen: Für ihre Umsätze gilt wieder, was vorher galt (Kap. 5.10,
    Nummer 26).

    Raises:
        UnbekanntError: wenn es sie nicht gibt oder sie einer anderen Person gehört.
    """
    sperre_eigene_konten(session, person)
    eintrag = session.get(Gegenseite, gegenseite_id)
    if eintrag is None or eintrag.eigentuemer_id != person.benutzer_id:
        raise UnbekanntError(str(gegenseite_id))

    def zeilen(*bedingungen: ColumnElement[bool]) -> Sequence[UmsatzZeile]:
        return session.scalars(
            select(UmsatzZeile).where(UmsatzZeile.gegenseite_id == eintrag.id, *bedingungen)
        ).all()

    loese_zeilen(session, zeilen(umgebucht()), neu_buchen=True)
    alle = zeilen()
    vorher: dict[uuid.UUID, list[GegenseiteVorher]] = defaultdict(list)
    for v in session.scalars(
        select(GegenseiteVorher).where(GegenseiteVorher.umsatz_id.in_([z.id for z in alle]))
    ):
        vorher[v.umsatz_id].append(v)
    vergeben = set(
        session.scalars(
            select(UmsatzVerknuepfung.buchung_id).where(
                UmsatzVerknuepfung.buchung_id.in_(
                    [v.buchung_id for liste in vorher.values() for v in liste if v.buchung_id]
                )
            )
        )
    )
    konten = konten_von(session, alle)
    auftraege: list[Buchungsauftrag] = []
    wieder: list[UmsatzKategorie | UmsatzVerknuepfung] = []
    for zeile in alle:
        if zeile.war_umgeschichtet:
            zeile.gegenseite_id, zeile.war_umgeschichtet = None, False
            continue
        zurueck = _wieder(zeile, vorher[zeile.id], vergeben)
        wieder += zurueck
        weise = (
            Weise.VERKNUEPFT
            if any(isinstance(w, UmsatzVerknuepfung) for w in zurueck)
            else Weise.HAUSHALT
        )
        auftraege.append(Buchungsauftrag(konten[zeile.bankkonto_id], zeile, weise))
    vergiss_vorher(session, vorher.keys())
    buche_zeilen(session, auftraege)
    session.add_all(wieder)
    session.flush()
    konto_id = eintrag.bankkonto_id if eintrag.konto_neu else None
    session.delete(eintrag)
    session.flush()
    return Rueckweg(len(alle), konto_id is not None and _entferne_leeres(session, konto_id))


def _wieder(
    zeile: UmsatzZeile, vorher: Sequence[GegenseiteVorher], vergeben: Collection[uuid.UUID]
) -> list[UmsatzKategorie | UmsatzVerknuepfung]:
    """Kategorien oder Zahlungen, die der Umsatz wieder bekommt, soweit das noch aufgeht."""
    zahlungen = [v for v in vorher if v.buchung_id is not None]
    if zahlungen:
        if any(v.buchung_id in vergeben for v in zahlungen):
            return []
        return [
            UmsatzVerknuepfung(
                umsatz_id=zeile.id,
                buchung_id=v.buchung_id,
                quelle=v.quelle,
                ziel=v.ziel,
                euro_betrag=v.euro_betrag,
            )
            for v in zahlungen
        ]
    # Fehlt eine Kategorie oder hat sich der Betrag geändert, wählt die Person neu.
    if sum((v.betrag for v in vorher if v.betrag is not None), NULL) != zeile.betrag:
        return []
    return [
        UmsatzKategorie(umsatz_id=zeile.id, kategorie_id=v.kategorie_id, betrag=v.betrag)
        for v in vorher
    ]


def _entferne_leeres(session: Session, konto_id: uuid.UUID) -> bool:
    """Ein Konto löschen, das mit einer Antwort entstand und in dem noch nichts steht."""
    konto = session.get_one(Bankkonto, konto_id)
    benutzt = or_(
        exists().where(UmsatzZeile.bankkonto_id == konto_id),
        exists().where(Umsatzimport.bankkonto_id == konto_id),
        exists().where(Fondszeile.bankkonto_id == konto_id),
        exists().where(Gegenseite.bankkonto_id == konto_id),
        exists().where(Bankkonto.hauptkonto_id == konto_id),
    )
    if konto.bekannt_am is not None or konto.anfangsbestand or session.scalar(select(benutzt)):
        return False
    session.execute(delete(Kontomerkmal).where(Kontomerkmal.bankkonto_id == konto_id))
    session.delete(konto)
    session.flush()
    return True


def loesche_alle_der_person(session: Session, benutzer_id: uuid.UUID) -> None:
    """Namen und die Antworten „Gehört mir nicht“ löschen, wenn die Person entfernt wird (E-52,
    E-80). Die übrigen Antworten gehören zu ihren Umsätzen und bleiben wie diese verborgen."""
    session.execute(delete(EigenerName).where(EigenerName.eigentuemer_id == benutzer_id))
    session.execute(
        delete(Gegenseite).where(
            Gegenseite.eigentuemer_id == benutzer_id,
            Gegenseite.antwort == Gegenseitenantwort.FREMD.value,
        )
    )


ENTFERNREGISTER.melde_an("konten.gegenseiten", loesche_alle_der_person)
