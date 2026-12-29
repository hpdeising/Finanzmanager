# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kategorien, ihre Zuordnung zu Umsätzen und Regeln dafür (Fachkonzept Kap. 4.5; E-68).

Kategorien, Regeln und Budgets gehören der Person, die sie anlegt; niemand sonst ändert sie. Wer
ein für alle sichtbares Konto mitliest, sieht an dessen Umsätzen auch die Namen der Kategorien.

Eine Kategorie ist eine Angabe am Umsatz und ändert keine Buchung; eine Umschichtung bucht neu
(Kap. 5.10, E-78). Regeln schlagen nur vor; für alle passenden Umsätze wirken sie auf ausdrücklichen
Wunsch. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from sqlalchemy import ColumnElement, and_, delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.module.konten.buchung import Weise
from app.module.konten.db import (
    KATEGORIE,
    NAME_LAENGE,
    REGEL,
    UMSATZ,
    Bankkonto,
    Kategorie,
    Kategorieregel,
    Kategorierichtung,
    Suchfeld,
    Umbuchung,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.zeilen import Buchungsauftrag, buche_zeilen, konten_von

ZINSEN: Final = "Zinsen und Erträge"
# Änderbare Vorgabe (E-68); sie entsteht mit dem ersten Konto einer Person.
GRUNDAUSSTATTUNG: Final[tuple[tuple[Kategorierichtung, str], ...]] = (
    (Kategorierichtung.EINNAHME, "Gehalt und Lohn"),
    (Kategorierichtung.EINNAHME, "Sozialleistungen"),
    (Kategorierichtung.EINNAHME, "Erstattungen"),
    (Kategorierichtung.EINNAHME, ZINSEN),
    (Kategorierichtung.EINNAHME, "Sonstige Einnahmen"),
    (Kategorierichtung.AUSGABE, "Wohnen"),
    (Kategorierichtung.AUSGABE, "Strom, Gas und Wasser"),
    (Kategorierichtung.AUSGABE, "Lebensmittel"),
    (Kategorierichtung.AUSGABE, "Auto, Bus und Bahn"),
    (Kategorierichtung.AUSGABE, "Versicherungen"),
    (Kategorierichtung.AUSGABE, "Telefon und Internet"),
    (Kategorierichtung.AUSGABE, "Gesundheit"),
    (Kategorierichtung.AUSGABE, "Kinder"),
    (Kategorierichtung.AUSGABE, "Kleidung"),
    (Kategorierichtung.AUSGABE, "Freizeit und Urlaub"),
    (Kategorierichtung.AUSGABE, "Raten und Kredite"),
    (Kategorierichtung.AUSGABE, "Gebühren und Steuern"),
    (Kategorierichtung.AUSGABE, "Sonstige Ausgaben"),
)


@dataclass(frozen=True, slots=True)
class Kategoriedaten:
    id: uuid.UUID
    name: str | None
    nicht_lesbar: bool
    richtung: Kategorierichtung
    ausgeblendet: bool
    benutzt: bool
    """An mindestens einem Umsatz; dann lässt sie sich nur ausblenden, nicht löschen."""


@dataclass(frozen=True, slots=True)
class Kategorieteil:
    kategorie_id: uuid.UUID
    betrag: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class Regelangaben:
    """Raises:
    EingabeUngueltigError: wenn der Suchtext fehlt oder zu lang ist.
    """

    kategorie_id: uuid.UUID | None
    """``None`` heißt: Umschichtung (Kap. 5.10, Nummer 16)."""
    suchtext: str = field(repr=False)
    sucht_in: Suchfeld = Suchfeld.BEIDES

    def __post_init__(self) -> None:
        suchtext = " ".join(self.suchtext.split())
        if not suchtext or len(suchtext) > NAME_LAENGE:
            msg = f"Gib einen Suchtext mit höchstens {NAME_LAENGE} Zeichen ein."
            raise EingabeUngueltigError(msg)
        object.__setattr__(self, "suchtext", suchtext)


@dataclass(frozen=True, slots=True)
class Regeldaten:
    id: uuid.UUID
    kategorie_id: uuid.UUID | None
    suchtext: str | None
    nicht_lesbar: bool
    sucht_in: Suchfeld
    reihenfolge: int
    treffer: int
    """Umsätze ohne Kategorie, die diese Regel jetzt einordnen würde."""


# --- Kategorien -------------------------------------------------------------------------------


def lege_grundausstattung_an(session: Session, *, person: Person, bund: Schluesselbund) -> None:
    """Grundausstattung für das erste Konto einer Person; hat sie schon Kategorien, nichts."""
    if session.scalar(select(exists().where(Kategorie.eigentuemer_id == person.benutzer_id))):
        return
    for richtung, name in GRUNDAUSSTATTUNG:
        _neue(session, person, bund, name, richtung)


def _neue(
    session: Session, person: Person, bund: Schluesselbund, name: str, richtung: Kategorierichtung
) -> uuid.UUID:
    zeile = Kategorie(
        id=uuid.uuid4(),  # steht in den Zusatzdaten des Namens
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        richtung=richtung.value,
    )
    setze_texte(bund, KATEGORIE, zeile, {"name": name})
    session.add(zeile)
    session.flush()
    return zeile.id


def _geprueft_name(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    name: str,
    richtung: Kategorierichtung,
    ausser: uuid.UUID | None = None,
) -> str:
    """Raises:
    EingabeUngueltigError: wenn der Name fehlt oder zu lang ist.
    NichtMoeglichError: wenn die Person schon eine gleichnamige Kategorie dieser Richtung hat.
    """
    name = " ".join(name.split())
    if not name or len(name) > NAME_LAENGE:
        msg = f"Gib der Kategorie einen Namen mit höchstens {NAME_LAENGE} Zeichen."
        raise EingabeUngueltigError(msg)
    for zeile in _eigene(session, person):
        gleich = zeile.richtung == richtung.value and zeile.id != ausser
        if gleich and _name(bund, zeile).casefold() == name.casefold():
            msg = "Eine Kategorie mit diesem Namen gibt es schon. Wähle einen anderen Namen."
            raise NichtMoeglichError(msg)
    return name


def _eigene(session: Session, person: Person) -> Sequence[Kategorie]:
    return session.scalars(
        select(Kategorie)
        .where(Kategorie.eigentuemer_id == person.benutzer_id)
        .order_by(Kategorie.angelegt_am, Kategorie.id)
    ).all()


def _name(bund: Schluesselbund, zeile: Kategorie) -> str:
    name = lies_texte(bund, KATEGORIE, zeile)["name"]
    return "" if name is None or name is NICHT_LESBAR else name


def eigene_kategorie(session: Session, person: Person, kategorie_id: uuid.UUID) -> Kategorie:
    """Raises:
    UnbekanntError: wenn es sie nicht gibt oder sie einer anderen Person gehört.
    """
    zeile = session.get(Kategorie, kategorie_id)
    if zeile is None or zeile.eigentuemer_id != person.benutzer_id:
        raise UnbekanntError(str(kategorie_id))
    return zeile


GEBUEHREN: Final = "Gebühren und Steuern"


def gebuehrenkategorie(
    session: Session, *, person: Person, bund: Schluesselbund
) -> uuid.UUID | None:
    """Kategorie für die Gebühr eines Umtauschs, wenn die Person sie so noch hat (Kap. 8)."""
    return next(
        (
            k.id
            for k in _eigene(session, person)
            if k.richtung == Kategorierichtung.AUSGABE.value
            and not k.ausgeblendet
            and _name(bund, k) == GEBUEHREN
        ),
        None,
    )


def zinskategorie(
    session: Session, *, person: Person, bund: Schluesselbund, richtung: Kategorierichtung
) -> uuid.UUID | None:
    """Kategorie für die Zinsen eines Geldmarktfonds, wenn die Person sie so noch hat (Kap. 8). Mehr
    Gebühr als Zins an einem Tag ist eine Ausgabe."""
    if richtung is Kategorierichtung.AUSGABE:
        return gebuehrenkategorie(session, person=person, bund=bund)
    return next(
        (
            k.id
            for k in _eigene(session, person)
            if k.richtung == richtung.value and not k.ausgeblendet and _name(bund, k) == ZINSEN
        ),
        None,
    )


def lege_kategorie_an(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    name: str,
    richtung: Kategorierichtung,
) -> uuid.UUID:
    """Raises: EingabeUngueltigError, NichtMoeglichError: siehe ``_geprueft_name``."""
    name = _geprueft_name(session, person, bund, name, richtung)
    return _neue(session, person, bund, name, richtung)


def aendere_kategorie(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    kategorie_id: uuid.UUID,
    name: str,
    ausgeblendet: bool,
) -> None:
    """Name und Sichtbarkeit ändern; die Richtung bleibt, weil Umsätze an ihr hängen.

    Raises:
        UnbekanntError: wenn sie der Person nicht gehört.
        EingabeUngueltigError, NichtMoeglichError: siehe ``_geprueft_name``.
    """
    zeile = eigene_kategorie(session, person, kategorie_id)
    richtung = Kategorierichtung(zeile.richtung)
    name = _geprueft_name(session, person, bund, name, richtung, ausser=zeile.id)
    setze_texte(bund, KATEGORIE, zeile, {"name": name})
    zeile.ausgeblendet = ausgeblendet
    session.flush()


def loesche_kategorie(session: Session, *, person: Person, kategorie_id: uuid.UUID) -> None:
    """Kategorie mit ihren Regeln und Budgets löschen.

    Raises:
        UnbekanntError: wenn sie der Person nicht gehört.
        NichtMoeglichError: wenn sie an einem Umsatz steht, auch an einem stornierten.
    """
    zeile = eigene_kategorie(session, person, kategorie_id)
    if session.scalar(
        select(
            or_(
                exists().where(UmsatzKategorie.kategorie_id == zeile.id),
                exists().where(Umbuchung.gebuehr_kategorie_id == zeile.id),
            )
        )
    ):
        msg = "Diese Kategorie steht an Umsätzen. Blende sie aus, statt sie zu löschen."
        raise NichtMoeglichError(msg)
    session.delete(zeile)
    session.flush()


def kategorienliste(
    session: Session, *, person: Person, bund: Schluesselbund
) -> list[Kategoriedaten]:
    """Eigene Kategorien, Einnahmen zuerst, dann nach Name."""
    zeilen = _eigene(session, person)
    benutzt = {
        kategorie_id
        for spalte in (UmsatzKategorie.kategorie_id, Umbuchung.gebuehr_kategorie_id)
        for kategorie_id in session.scalars(
            select(spalte).where(spalte.in_([z.id for z in zeilen])).distinct()
        )
    }
    ergebnis = [
        Kategoriedaten(
            id=z.id,
            name=_name(bund, z) or None,
            nicht_lesbar=not _name(bund, z),
            richtung=Kategorierichtung(z.richtung),
            ausgeblendet=z.ausgeblendet,
            benutzt=z.id in benutzt,
        )
        for z in zeilen
    ]
    return sorted(
        ergebnis,
        key=lambda k: (k.richtung is Kategorierichtung.AUSGABE, (k.name or "").casefold()),
    )


# --- Kategorien an Umsätzen -------------------------------------------------------------------


def richtung_von(betrag: Decimal) -> Kategorierichtung:
    return Kategorierichtung.EINNAHME if betrag > 0 else Kategorierichtung.AUSGABE


def teile_der_umsaetze(
    session: Session, umsatz_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Kategorieteil]]:
    """Kategorien je Umsatz, der größte Teil zuerst."""
    ergebnis: dict[uuid.UUID, list[Kategorieteil]] = {}
    for zeile in session.scalars(
        select(UmsatzKategorie)
        .where(UmsatzKategorie.umsatz_id.in_(umsatz_ids))
        .order_by(func.abs(UmsatzKategorie.betrag).desc(), UmsatzKategorie.kategorie_id)
    ):
        ergebnis.setdefault(zeile.umsatz_id, []).append(
            Kategorieteil(zeile.kategorie_id, zeile.betrag)
        )
    return ergebnis


def namen(
    session: Session, bund: Schluesselbund, kategorie_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, str | None]:
    """Namen der Kategorien, auch fremder an einem mitgelesenen Konto."""
    return {
        z.id: _name(bund, z) or None
        for z in session.scalars(select(Kategorie).where(Kategorie.id.in_(set(kategorie_ids))))
    }


def ordne_zu(
    session: Session, *, person: Person, zeile: UmsatzZeile, teile: Sequence[Kategorieteil]
) -> None:
    """Kategorien eines eigenen Umsatzes ersetzen; ohne Teile hat er danach keine.

    Raises:
        UnbekanntError: wenn eine Kategorie der Person nicht gehört.
        NichtMoeglichError: wenn der Umsatz nicht gebucht, verknüpft oder eine Umbuchung ist.
        EingabeUngueltigError: wenn die Teile nicht den Betrag ergeben, eine Kategorie doppelt
            steht oder nicht zur Richtung passt.
    """
    if zeile.stand != Umsatzstand.GEBUCHT.value:
        msg = (
            "Dieser Umsatz ist nicht gebucht und bekommt deshalb keine Kategorie. Ist er "
            "vielleicht doppelt, entscheide zuerst darüber."
        )
        raise NichtMoeglichError(msg)
    if session.scalar(select(exists().where(UmsatzZeile.id == zeile.id, zugeordnet()))):
        msg = (
            "Eine Zahlung, Umbuchung oder Umschichtung hat keine Kategorie. Löse zuerst die"
            " Zuordnung."
        )
        raise NichtMoeglichError(msg)
    if len({t.kategorie_id for t in teile}) != len(teile):
        msg = "Eine Kategorie steht doppelt an diesem Umsatz. Fasse ihre Teile zusammen."
        raise EingabeUngueltigError(msg)
    if any(t.betrag == 0 or (t.betrag > 0) != (zeile.betrag > 0) for t in teile):
        msg = (
            "Ein Teil ist null oder geht in die andere Richtung als der Umsatz. Gib für jeden "
            "Teil einen Betrag größer als null an."
        )
        raise EingabeUngueltigError(msg)
    if teile and sum((t.betrag for t in teile), Decimal(0)) != zeile.betrag:
        msg = "Die Teile ergeben nicht den Betrag des Umsatzes. Passe sie an."
        raise EingabeUngueltigError(msg)
    for teil in teile:
        kategorie = eigene_kategorie(session, person, teil.kategorie_id)
        if kategorie.richtung != richtung_von(zeile.betrag).value:
            msg = (
                "Die Kategorie passt nicht zur Richtung des Umsatzes. Wähle für eine Einnahme eine "
                "Kategorie für Einnahmen, für eine Ausgabe eine für Ausgaben."
            )
            raise EingabeUngueltigError(msg)
    session.execute(delete(UmsatzKategorie).where(UmsatzKategorie.umsatz_id == zeile.id))
    session.add_all(
        UmsatzKategorie(umsatz_id=zeile.id, kategorie_id=t.kategorie_id, betrag=t.betrag)
        for t in teile
    )
    session.flush()


def uebernimm_teile(session: Session, von: UmsatzZeile, nach: UmsatzZeile) -> None:
    """Kategorien bei einer Korrektur mitnehmen, wenn sie eindeutig bleiben.

    Bei gleichem Betrag alle Teile; bei anderem nur, wenn es eine einzige Kategorie ist und die
    Richtung gleich bleibt. Sonst wählt die Person neu.
    """
    teile = teile_der_umsaetze(session, [von.id]).get(von.id, [])
    if von.betrag != nach.betrag:
        if len(teile) != 1 or (von.betrag > 0) != (nach.betrag > 0):
            return
        teile = [Kategorieteil(teile[0].kategorie_id, nach.betrag)]
    session.add_all(
        UmsatzKategorie(umsatz_id=nach.id, kategorie_id=t.kategorie_id, betrag=t.betrag)
        for t in teile
    )
    session.flush()


# --- Regeln -----------------------------------------------------------------------------------


def sperre_eigene_konten(session: Session, person: Person) -> None:
    """Alle Konten der Person sperren, immer in derselben Reihenfolge.

    Nötig, sobald eine Änderung mehr als ein Konto treffen kann, etwa über eine Umbuchung; zwei
    Anfragen derselben Person warten sonst aufeinander.
    """
    session.execute(
        select(Bankkonto.id)
        .where(Bankkonto.eigentuemer_id == person.benutzer_id)
        .order_by(Bankkonto.id)
        .with_for_update()
    )


@dataclass(frozen=True, slots=True)
class _Regel:
    id: uuid.UUID
    kategorie_id: uuid.UUID | None
    richtung: Kategorierichtung | None
    """``None`` bei einer Umschichtung: Sie gilt für beide Richtungen."""
    suchtext: str = field(repr=False)
    sucht_in: Suchfeld


class Regelwerk:
    """Regeln einer Person in ihrer Reihenfolge; die erste passende gilt."""

    def __init__(self, regeln: Sequence[_Regel]) -> None:
        self._regeln = regeln

    def finde(self, betrag: Decimal, texte: Mapping[str, object]) -> _Regel | None:
        gegenueber = _vergleichbar(texte["gegenueber"])
        zweck = _vergleichbar(texte["verwendungszweck"])
        richtung = richtung_von(betrag)
        for regel in self._regeln:
            if regel.richtung not in (None, richtung):
                continue
            if regel.sucht_in is not Suchfeld.ZWECK and regel.suchtext in gegenueber:
                return regel
            if regel.sucht_in is not Suchfeld.GEGENUEBER and regel.suchtext in zweck:
                return regel
        return None


def _vergleichbar(text: object) -> str:
    return " ".join(text.split()).casefold() if isinstance(text, str) else ""


def _regelzeilen(session: Session, person: Person) -> Sequence[Kategorieregel]:
    return session.scalars(
        select(Kategorieregel)
        .where(Kategorieregel.eigentuemer_id == person.benutzer_id)
        .order_by(Kategorieregel.reihenfolge, Kategorieregel.id)
    ).all()


def regelwerk(session: Session, *, person: Person, bund: Schluesselbund) -> Regelwerk:
    """Alle lesbaren Regeln der Person, deren Kategorie nicht ausgeblendet ist."""
    kategorien = {k.id: k for k in _eigene(session, person) if not k.ausgeblendet}
    regeln: list[_Regel] = []
    for zeile in _regelzeilen(session, person):
        text = lies_texte(bund, REGEL, zeile)["suchtext"]
        if text is None or text is NICHT_LESBAR:
            continue
        richtung = None
        if zeile.kategorie_id is not None:
            if zeile.kategorie_id not in kategorien:
                continue
            richtung = Kategorierichtung(kategorien[zeile.kategorie_id].richtung)
        regeln.append(
            _Regel(
                zeile.id,
                zeile.kategorie_id,
                richtung,
                _vergleichbar(text),
                Suchfeld(zeile.sucht_in),
            )
        )
    return Regelwerk(regeln)


def verknuepft() -> ColumnElement[bool]:
    """Bedingung für ``UmsatzZeile``: gehört zu einer Buchung eines anderen Moduls."""
    return exists().where(UmsatzVerknuepfung.umsatz_id == UmsatzZeile.id)


def umgebucht() -> ColumnElement[bool]:
    """Bedingung für ``UmsatzZeile``: eine Seite einer Umbuchung."""
    return exists().where(
        or_(Umbuchung.abgang_id == UmsatzZeile.id, Umbuchung.zugang_id == UmsatzZeile.id)
    )


def mit_gebuehr_in(kategorie_id: uuid.UUID) -> ColumnElement[bool]:
    """Bedingung für ``UmsatzZeile``: Abgang eines Umtauschs mit einer Gebühr in der Kategorie."""
    return exists().where(
        Umbuchung.abgang_id == UmsatzZeile.id, Umbuchung.gebuehr_kategorie_id == kategorie_id
    )


def zugeordnet() -> ColumnElement[bool]:
    """Bedingung für ``UmsatzZeile``: weder Einnahme noch Ausgabe."""
    return or_(verknuepft(), umgebucht(), UmsatzZeile.umgeschichtet.is_(True))


def ohne_kategorie() -> ColumnElement[bool]:
    """Bedingung für ``UmsatzZeile``: Einnahme oder Ausgabe, noch ohne Kategorie."""
    return and_(
        UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        ~exists().where(UmsatzKategorie.umsatz_id == UmsatzZeile.id),
        ~zugeordnet(),
    )


def _treffer(
    session: Session, person: Person, bund: Schluesselbund
) -> list[tuple[UmsatzZeile, _Regel]]:
    werk = regelwerk(session, person=person, bund=bund)
    zeilen = session.scalars(
        select(UmsatzZeile)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(Bankkonto.eigentuemer_id == person.benutzer_id, ohne_kategorie())
        .order_by(UmsatzZeile.id)
    )
    return [
        (zeile, regel)
        for zeile in zeilen
        if (regel := werk.finde(zeile.betrag, lies_texte(bund, UMSATZ, zeile))) is not None
    ]


def regelliste(session: Session, *, person: Person, bund: Schluesselbund) -> list[Regeldaten]:
    """Eigene Regeln in ihrer Reihenfolge, je mit der Zahl der Umsätze, für die sie jetzt gälte."""
    zeilen = _regelzeilen(session, person)
    if not zeilen:
        return []
    anzahl: dict[uuid.UUID, int] = {}
    for _, regel in _treffer(session, person, bund):
        anzahl[regel.id] = anzahl.get(regel.id, 0) + 1
    ergebnis: list[Regeldaten] = []
    for zeile in zeilen:
        text = lies_texte(bund, REGEL, zeile)["suchtext"]
        ergebnis.append(
            Regeldaten(
                id=zeile.id,
                kategorie_id=zeile.kategorie_id,
                suchtext=None if text is NICHT_LESBAR else text,
                nicht_lesbar=text is NICHT_LESBAR,
                sucht_in=Suchfeld(zeile.sucht_in),
                reihenfolge=zeile.reihenfolge,
                treffer=anzahl.get(zeile.id, 0),
            )
        )
    return ergebnis


def lege_regel_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Regelangaben
) -> uuid.UUID:
    """Regel ans Ende der Reihenfolge stellen.

    Raises:
        UnbekanntError: wenn die Kategorie der Person nicht gehört.
    """
    _pruefe_kategorie(session, person, angaben)
    letzte = session.scalar(
        select(func.max(Kategorieregel.reihenfolge)).where(
            Kategorieregel.eigentuemer_id == person.benutzer_id
        )
    )
    zeile = Kategorieregel(
        id=uuid.uuid4(),  # steht in den Zusatzdaten des Suchtexts
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        reihenfolge=(letzte or 0) + 1,
    )
    _schreibe_regel(session, bund, zeile, angaben)
    return zeile.id


def _pruefe_kategorie(session: Session, person: Person, angaben: Regelangaben) -> None:
    if angaben.kategorie_id is not None:
        eigene_kategorie(session, person, angaben.kategorie_id)


def _schreibe_regel(
    session: Session, bund: Schluesselbund, zeile: Kategorieregel, angaben: Regelangaben
) -> None:
    zeile.kategorie_id = angaben.kategorie_id
    zeile.sucht_in = angaben.sucht_in.value
    setze_texte(bund, REGEL, zeile, {"suchtext": angaben.suchtext})
    session.add(zeile)
    session.flush()


def _eigene_regel(session: Session, person: Person, regel_id: uuid.UUID) -> Kategorieregel:
    zeile = session.get(Kategorieregel, regel_id)
    if zeile is None or zeile.eigentuemer_id != person.benutzer_id:
        raise UnbekanntError(str(regel_id))
    return zeile


def aendere_regel(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    regel_id: uuid.UUID,
    angaben: Regelangaben,
) -> None:
    """Raises: UnbekanntError: wenn Regel oder Kategorie der Person nicht gehört."""
    zeile = _eigene_regel(session, person, regel_id)
    _pruefe_kategorie(session, person, angaben)
    _schreibe_regel(session, bund, zeile, angaben)


def ordne_regeln(session: Session, *, person: Person, regel_ids: Sequence[uuid.UUID]) -> None:
    """Neue Reihenfolge aller Regeln der Person.

    Raises:
        NichtMoeglichError: wenn die Liste nicht genau ihre Regeln nennt.
    """
    zeilen = {z.id: z for z in _regelzeilen(session, person)}
    if len(regel_ids) != len(zeilen) or set(regel_ids) != zeilen.keys():
        msg = "Die Regeln haben sich inzwischen geändert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    for nummer, regel_id in enumerate(regel_ids, start=1):
        zeilen[regel_id].reihenfolge = nummer
    session.flush()


def loesche_regel(session: Session, *, person: Person, regel_id: uuid.UUID) -> None:
    """Regel löschen; schon zugeordnete Kategorien bleiben.

    Raises:
        UnbekanntError: wenn sie der Person nicht gehört.
    """
    session.delete(_eigene_regel(session, person, regel_id))
    session.flush()


def wende_an(
    session: Session, *, person: Person, bund: Schluesselbund, regel_id: uuid.UUID | None = None
) -> int:
    """Umsätze ohne Kategorie nach den Regeln einordnen, in eine Kategorie oder als Umschichtung.
    Liefert die Zahl.

    Mit ``regel_id`` nur die Umsätze, für die diese Regel als erste passt.

    Raises:
        UnbekanntError: wenn die Regel der Person nicht gehört.
    """
    if regel_id is not None:
        _eigene_regel(session, person, regel_id)
    sperre_eigene_konten(session, person)
    treffer = [
        (zeile, regel)
        for zeile, regel in _treffer(session, person, bund)
        if regel_id is None or regel.id == regel_id
    ]
    session.add_all(
        UmsatzKategorie(umsatz_id=z.id, kategorie_id=r.kategorie_id, betrag=z.betrag)
        for z, r in treffer
        if r.kategorie_id is not None
    )
    session.flush()
    schichte_um(session, [z for z, r in treffer if r.kategorie_id is None])
    return len(treffer)


def schichte_um(session: Session, zeilen: Sequence[UmsatzZeile]) -> None:
    """Freie gebuchte Umsätze als Umschichtung einordnen (Kap. 5.10, Nummer 15); ihre Konten sind
    gesperrt."""
    konten = konten_von(session, zeilen)
    buche_zeilen(
        session, [Buchungsauftrag(konten[z.bankkonto_id], z, Weise.UMSCHICHTUNG) for z in zeilen]
    )
