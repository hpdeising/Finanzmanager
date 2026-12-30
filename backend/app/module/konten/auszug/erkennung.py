# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welche Konten und Töpfe eine Datei enthält und welchen eigenen sie entsprechen (Fachkonzept
Kap. 8 „Mehrere Konten in einer Datei“, E-78).

Der Reihe nach gelten: was die Person jetzt entscheidet, was sie früher entschieden hat, dieselbe
IBAN und Währung, das Konto, von dem aus sie einliest, und frühere Importe derselben Umsätze. Der
Rest ist neu; hat die Person schon ein Konto derselben Bank, Art und Währung, fragt die Vorschau,
ob es dasselbe ist. Geschrieben wird hier nichts.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import EURO, ist_waehrung
from app.kern.import_ import Kontokennung
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import lies_texte
from app.module.konten.auszug.datei import Auszugsdatei, Dateizeile, Neu, Ort
from app.module.konten.auszug.vorlagen import VORLAGEN
from app.module.konten.db import (
    BANKKONTO,
    KONTOMERKMAL,
    Auszugsformat,
    Bankkonto,
    Kontomerkmal,
    Kontotyp,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError, UnbekanntError


class Wahl(StrEnum):
    """Was die Person mit einem Konto oder Topf der Datei macht."""

    NEU = "neu"
    VORHANDEN = "vorhanden"
    ZUSAMMEN = "zusammen"
    """Nur ein Topf: Er ist derselbe wie ein anderer der Datei."""
    AUSLASSEN = "auslassen"


class Weg(StrEnum):
    """Woher die Zuordnung kommt."""

    PERSON = "person"
    BEKANNT = "bekannt"
    """Früher so entschieden, dieselbe IBAN oder derselbe Name eines Topfs."""
    VORSCHLAG = "vorschlag"
    NEU = "neu"
    OFFEN = "offen"
    """Die Datei nennt kein Konto; die Person muss es wählen."""


@dataclass(frozen=True, slots=True)
class GenannterStand:
    """Kontostand am Ende eines Tages, wie ihn die Person bei der Bank sieht."""

    tag: date
    betrag: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class Entscheidung:
    """Angaben der Person zu einem Konto oder Topf der Datei, nach seiner Nummer."""

    wahl: Wahl | None = None
    name: str | None = field(default=None, repr=False)
    """Bei ``NEU``."""
    waehrung: str | None = None
    """Bei ``NEU``, wenn die Datei keine nennt."""
    konto_id: uuid.UUID | None = None
    """Bei ``VORHANDEN``."""
    mit: int | None = None
    """Bei ``ZUSAMMEN`` die Nummer des anderen Topfs."""
    im_stand_enthalten: bool | None = None
    """Antwort zum Tag des bekannten Stands (Kap. 5.8, Nummer 6)."""
    stand_uebernehmen: bool = False
    """Schlusssaldo der Datei als bekannten Stand eintragen."""
    bekannter_stand: GenannterStand | None = None
    """Nur bei einem Geldmarktfonds: Sein Auszug nennt keinen Kontostand (E-84)."""


KEINE = Entscheidung()


@dataclass(frozen=True, slots=True)
class Erkannt:
    """Ein Konto oder Topf der Datei. ``ort`` fehlt, wenn er ausgelassen wird."""

    nummer: int
    kennung: Kontokennung = field(repr=False)
    weg: Weg
    wahl: Wahl
    ort: Ort | None
    name: str = field(repr=False)
    waehrung: str
    art: Kontotyp
    gehoert_zu: int | None = None
    """Bei einem Topf die Nummer seines Kontos."""
    hauptkonto: Ort | None = None
    """Nur bei einem neuen Konto, das Unterkonto wird."""
    gleiche_bank: tuple[uuid.UUID, ...] = ()
    """Vorhandene Konten, die es sein können; danach fragt die Vorschau (Kap. 8)."""

    @property
    def ungeklaert(self) -> bool:
        """Die Person hat noch nicht gesagt, ob es eines ihrer vorhandenen Konten ist."""
        return self.weg is Weg.NEU and bool(self.gleiche_bank)

    @property
    def neu(self) -> bool:
        return self.ort == Neu(self.nummer)


@dataclass(frozen=True, slots=True)
class Erkennung:
    konten: tuple[Erkannt, ...]
    toepfe: tuple[Erkannt, ...]

    def konto(self, kennung: Kontokennung) -> Erkannt:
        return next(k for k in self.konten if k.kennung == kennung.ohne_topf)

    def toepfe_von(self, konto: Erkannt) -> tuple[Erkannt, ...]:
        return tuple(t for t in self.toepfe if t.gehoert_zu == konto.nummer)


@dataclass(frozen=True, slots=True)
class Kontenbestand:
    """Die eigenen Konten der Person, was sie sich gemerkt hat und wie die Konten heißen."""

    konten: Mapping[uuid.UUID, Bankkonto]
    namen: Mapping[uuid.UUID, str]
    ibans: Mapping[uuid.UUID, str]
    banken: Mapping[uuid.UUID, str]
    gemerkt: Mapping[str, uuid.UUID | None]

    def toepfe_von(self, konto_id: uuid.UUID) -> list[Bankkonto]:
        return [k for k in self.konten.values() if k.topf and k.hauptkonto_id == konto_id]

    def uebergeordnet(self, konto_id: uuid.UUID) -> uuid.UUID:
        """Das Konto selbst oder bei einem Topf das, dessen Stand ihn mitzählt."""
        konto = self.konten[konto_id]
        return konto.hauptkonto_id if konto.topf and konto.hauptkonto_id else konto_id

    def vorlagen_je_konto(self) -> dict[uuid.UUID, set[Auszugsformat]]:
        """Vorlagen, deren Dateien die Person einem Konto schon zugeordnet hat."""
        ergebnis: dict[uuid.UUID, set[Auszugsformat]] = defaultdict(set)
        for text, konto_id in self.gemerkt.items():
            vorlage = Kontokennung.aus_text(text).vorlage
            if konto_id is not None and vorlage in VORLAGEN:
                ergebnis[self.uebergeordnet(konto_id)].add(Auszugsformat(vorlage))
        return ergebnis


def lade_bestand(session: Session, person: Person, bund: Schluesselbund) -> Kontenbestand:
    konten = {
        k.id: k
        for k in session.scalars(
            select(Bankkonto)
            .where(Bankkonto.eigentuemer_id == person.benutzer_id)
            .order_by(Bankkonto.angelegt_am, Bankkonto.id)
        )
    }
    texte = {k.id: lies_texte(bund, BANKKONTO, k) for k in konten.values()}
    return Kontenbestand(
        konten=konten,
        namen={i: t["name"] for i, t in texte.items() if isinstance(t["name"], str)},
        banken={i: t["bank"] for i, t in texte.items() if isinstance(t["bank"], str)},
        ibans={i: t["iban"] for i, t in texte.items() if isinstance(t["iban"], str)},
        gemerkt={
            text: eintrag.bankkonto_id for text, eintrag in lies_gemerkte(session, person, bund)
        },
    )


def lies_gemerkte(
    session: Session, person: Person, bund: Schluesselbund
) -> list[tuple[str, Kontomerkmal]]:
    """Frühere Entscheidungen der Person, je mit ihrem entschlüsselten Merkmal."""
    ergebnis: list[tuple[str, Kontomerkmal]] = []
    for eintrag in session.scalars(
        select(Kontomerkmal).where(Kontomerkmal.eigentuemer_id == person.benutzer_id)
    ):
        merkmal = lies_texte(bund, KONTOMERKMAL, eintrag)["merkmal"]
        if isinstance(merkmal, str):
            ergebnis.append((merkmal, eintrag))
    return ergebnis


def erkenne(
    session: Session,
    *,
    bestand: Kontenbestand,
    datei: Auszugsdatei,
    ziel: Bankkonto | None,
    entscheidungen: Mapping[int, Entscheidung],
    vorschlag: uuid.UUID | None = None,
) -> Erkennung:
    """Konten und Töpfe der Datei, durchgezählt nach ihrem ersten Auftreten: erst die Konten.
    ``vorschlag`` ist ein vorhandenes Konto für einen neuen Geldmarktfonds.

    Raises:
        UnbekanntError: wenn eine Entscheidung ein Konto nennt, das der Person nicht gehört.
        EingabeUngueltigError: wenn eine Entscheidung nicht passt.
    """
    konten = list(datei.konten)
    toepfe = list(dict.fromkeys(z.konto for z in datei.zeilen if z.konto.topf is not None))
    gefunden = (
        _finde_konten(session, bestand, datei, konten, ziel, entscheidungen)
        if datei.fonds_kennung is None
        else {
            datei.fonds_kennung: _finde_fonds(
                bestand, datei.fonds_kennung, ziel, entscheidungen.get(1, KEINE), vorschlag
            )
        }
    )
    erkannte = _benenne(bestand, konten, gefunden, ziel, entscheidungen)
    _pruefe_doppelte(erkannte)
    erkannte = _finde_gleiche_bank(bestand, erkannte)
    je_kennung = {k.kennung: k for k in erkannte}
    ergebnis: list[Erkannt] = []
    for nummer, kennung in enumerate(toepfe, start=len(konten) + 1):
        ergebnis.append(
            _erkenne_topf(
                bestand,
                nummer,
                kennung,
                je_kennung[kennung.ohne_topf],
                entscheidungen.get(nummer, KEINE),
            )
        )
    return Erkennung(tuple(erkannte), _lege_zusammen(ergebnis, entscheidungen))


type _Fund = tuple[Weg, uuid.UUID | None] | None
"""Woher und welches Konto; ohne Konto ausgelassen. ``None``: keines gefunden."""


def _finde_konten(
    session: Session,
    bestand: Kontenbestand,
    datei: Auszugsdatei,
    konten: Sequence[Kontokennung],
    ziel: Bankkonto | None,
    entscheidungen: Mapping[int, Entscheidung],
) -> dict[Kontokennung, _Fund]:
    fund: dict[Kontokennung, _Fund] = {}
    for nummer, kennung in enumerate(konten, start=1):
        entscheidung = entscheidungen.get(nummer, KEINE)
        if entscheidung.wahl is None:
            fund[kennung] = _bekanntes(bestand, kennung)
        elif entscheidung.wahl is Wahl.VORHANDEN:
            konto = _gewaehlt(bestand, entscheidung.konto_id)
            if konto.topf or kennung.waehrung not in (None, konto.waehrung):
                msg = "Wähle ein Konto in der Währung der Datei, keinen Topf."
                raise EingabeUngueltigError(msg)
            fund[kennung] = (Weg.PERSON, konto.id)
        elif entscheidung.wahl is Wahl.AUSLASSEN:
            fund[kennung] = (Weg.PERSON, None)
        elif entscheidung.wahl is Wahl.ZUSAMMEN:
            msg = "Zusammenlegen lassen sich nur Töpfe desselben Kontos."
            raise EingabeUngueltigError(msg)
        else:
            fund[kennung] = None
    offen = [
        k
        for nummer, k in enumerate(konten, start=1)
        if fund[k] is None and entscheidungen.get(nummer, KEINE).wahl is None
    ]
    belegt = {f[1] for f in fund.values() if f is not None}

    def passende() -> list[Kontokennung]:
        return [
            k
            for k in offen
            if ziel is not None and fund[k] is None and k.waehrung in (None, ziel.waehrung)
        ]

    if ziel is not None and ziel.id not in belegt and len(passende()) == 1:
        [kennung] = passende()
        fund[kennung] = (Weg.VORSCHLAG if kennung.nennt_konto else Weg.PERSON, ziel.id)
        belegt.add(ziel.id)
    if ziel is not None:
        for kennung in offen:
            if fund[kennung] is None and not kennung.nennt_konto:
                neben = _neben(bestand, ziel, kennung.waehrung, belegt)
                if neben is not None:
                    fund[kennung] = (Weg.VORSCHLAG, neben)
                    belegt.add(neben)
    offen = [k for k in offen if fund[k] is None]
    if offen:
        for kennung, konto_id in _aus_frueheren_importen(
            session, bestand, datei, offen, belegt
        ).items():
            fund[kennung] = (Weg.VORSCHLAG, konto_id)
            belegt.add(konto_id)
    if ziel is not None and ziel.id not in belegt and (rest := passende()) and datei.mit_vorlage:
        fund[rest[0]] = (Weg.VORSCHLAG, ziel.id)
    return fund


FONDSKONTEN: Final = (Kontotyp.SPAREN, Kontotyp.GELDMARKTFONDS)


def ist_fondskonto(bestand: Kontenbestand, konto: Bankkonto, kennung: Kontokennung) -> bool:
    """Ob ein Geldmarktfonds dieses Konto sein kann (Kap. 8, E-84): eine Geldanlage in seiner
    Währung, ohne Töpfe und nicht schon das Konto eines anderen Fonds."""
    andere = (
        Kontokennung.aus_text(text)
        for text, konto_id in bestand.gemerkt.items()
        if konto_id == konto.id
    )
    return (
        konto.art in FONDSKONTEN
        and not konto.topf
        and konto.waehrung == kennung.waehrung
        and not bestand.toepfe_von(konto.id)
        and all(k == kennung or k.vorlage != kennung.vorlage for k in andere)
    )


def _finde_fonds(
    bestand: Kontenbestand,
    kennung: Kontokennung,
    ziel: Bankkonto | None,
    entscheidung: Entscheidung,
    vorschlag: uuid.UUID | None,
) -> _Fund:
    if entscheidung.wahl is Wahl.VORHANDEN:
        konto = _gewaehlt(bestand, entscheidung.konto_id)
        if not ist_fondskonto(bestand, konto, kennung):
            msg = (
                "In dieses Konto passt der Geldmarktfonds nicht. Wähle ein Konto der Art"
                " „Geldmarktfonds“ oder „Tagesgeld oder Sparen“ in derselben Währung, in das du"
                " keinen anderen Fonds einliest, oder lege ein neues an."
            )
            raise EingabeUngueltigError(msg)
        return Weg.PERSON, konto.id
    if entscheidung.wahl is Wahl.AUSLASSEN:
        return Weg.PERSON, None
    if entscheidung.wahl is Wahl.ZUSAMMEN:
        msg = "Zusammenlegen lassen sich nur Töpfe desselben Kontos."
        raise EingabeUngueltigError(msg)
    if entscheidung.wahl is Wahl.NEU:
        return None
    bekannt = _bekanntes(bestand, kennung)
    if bekannt is not None:
        return bekannt
    if ziel is not None and ist_fondskonto(bestand, ziel, kennung):
        return Weg.VORSCHLAG, ziel.id
    return None if vorschlag is None else (Weg.VORSCHLAG, vorschlag)


def _hauptkonto_der_bank(bestand: Kontenbestand, kennung: Kontokennung) -> uuid.UUID | None:
    """Das einzige offene Hauptkonto, in das die Person schon Auszüge derselben Bank einliest."""
    bank = _bank_der_vorlage(kennung)
    haupt = {
        bestand.konten[konto_id].hauptkonto_id or konto_id
        for konto_id, vorlagen in bestand.vorlagen_je_konto().items()
        if any(VORLAGEN[v].bank == bank for v in vorlagen)
    }
    offene = [k for k in haupt if bestand.konten[k].geschlossen_am is None]
    return offene[0] if len(offene) == 1 else None


def _neben(
    bestand: Kontenbestand,
    ziel: Bankkonto,
    waehrung: str | None,
    belegt: Collection[uuid.UUID | None],
) -> uuid.UUID | None:
    """Das einzige andere offene Konto in dieser Währung unter demselben Hauptkonto."""
    haupt = ziel.hauptkonto_id or ziel.id
    passende = [
        k.id
        for k in bestand.konten.values()
        if haupt in (k.id, k.hauptkonto_id)
        and not k.topf
        and k.geschlossen_am is None
        and k.waehrung == waehrung
        and k.id not in belegt
    ]
    return passende[0] if len(passende) == 1 else None


def _gewaehlt(bestand: Kontenbestand, konto_id: uuid.UUID | None) -> Bankkonto:
    if konto_id is None:
        msg = "Wähle das Konto, in das eingelesen wird."
        raise EingabeUngueltigError(msg)
    if konto_id not in bestand.konten:
        raise UnbekanntError(str(konto_id))
    return bestand.konten[konto_id]


def _bekanntes(bestand: Kontenbestand, kennung: Kontokennung) -> _Fund:
    merkmal = kennung.als_text()
    if kennung.nennt_konto and merkmal in bestand.gemerkt:
        return Weg.BEKANNT, bestand.gemerkt[merkmal]
    if kennung.iban is None:
        return None
    gleiche = [
        konto_id
        for konto_id, iban in bestand.ibans.items()
        if iban == kennung.iban and kennung.waehrung in (None, bestand.konten[konto_id].waehrung)
    ]
    return (Weg.BEKANNT, gleiche[0]) if len(gleiche) == 1 else None


def tage_und_betraege(zeile: Dateizeile) -> set[tuple[date, Decimal]]:
    """Wie ein freier Import diese Zeile gespeichert haben kann: am Tag des Abschlusses oder des
    Beginns, mit oder ohne Gebühr."""
    angaben = zeile.angaben
    betraege = {angaben.betrag, angaben.betrag + (angaben.gebuehr or 0)}
    tage = {angaben.buchungstag, angaben.begonnen_am or angaben.buchungstag}
    return {(tag, betrag) for tag in tage for betrag in betraege}


def _aus_frueheren_importen(
    session: Session,
    bestand: Kontenbestand,
    datei: Auszugsdatei,
    offen: Sequence[Kontokennung],
    belegt: Iterable[uuid.UUID | None],
) -> dict[Kontokennung, uuid.UUID]:
    """Vorhandene Konten, deren freie Importe im Zeitraum zu mehr als der Hälfte aus Umsätzen der
    Datei bestehen. Jedes gehört zu dem Konto der Datei mit den meisten gemeinsamen."""
    je_waehrung: dict[str | None, set[tuple[date, Decimal]]] = {}
    je_konto: dict[Kontokennung, set[tuple[date, Decimal]]] = {}
    for zeile in datei.zeilen:
        varianten = tage_und_betraege(zeile)
        je_waehrung.setdefault(zeile.konto.waehrung, set()).update(varianten)
        je_konto.setdefault(zeile.konto.ohne_topf, set()).update(varianten)
    alle = {tag for menge in je_waehrung.values() for tag, _ in menge}
    vorhanden: dict[uuid.UUID, list[tuple[date, Decimal]]] = {}
    for konto_id, tag, betrag in session.execute(
        select(UmsatzZeile.bankkonto_id, UmsatzZeile.buchungstag, UmsatzZeile.betrag).where(
            UmsatzZeile.bankkonto_id.in_(bestand.konten.keys()),
            UmsatzZeile.buchungstag.between(min(alle), max(alle)),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            UmsatzZeile.import_id.is_not(None),
            UmsatzZeile.merkmal.is_(None),
        )
    ):
        vorhanden.setdefault(bestand.uebergeordnet(konto_id), []).append((tag, betrag))
    ergebnis: dict[Kontokennung, uuid.UUID] = {}
    vergeben = set(belegt)
    for konto_id, umsaetze in vorhanden.items():
        waehrung = bestand.konten[konto_id].waehrung
        if konto_id in vergeben:
            continue
        in_datei = je_waehrung.get(waehrung, set()) | je_waehrung.get(None, set())
        if 2 * sum(u in in_datei for u in umsaetze) <= len(umsaetze):
            continue
        gemeinsam = {
            k: sum(u in je_konto[k] for u in umsaetze)
            for k in offen
            if k not in ergebnis and k.waehrung in (None, waehrung)
        }
        bestes = max(gemeinsam, key=lambda k: gemeinsam[k], default=None)
        if bestes is not None and gemeinsam[bestes]:
            ergebnis[bestes] = konto_id
    return ergebnis


def _benenne(
    bestand: Kontenbestand,
    konten: Sequence[Kontokennung],
    fund: Mapping[Kontokennung, _Fund],
    ziel: Bankkonto | None,
    entscheidungen: Mapping[int, Entscheidung],
) -> list[Erkannt]:
    vorhandene = [f[1] for f in fund.values() if f is not None and f[1] is not None]
    if ziel is not None:
        vorhandene.append(ziel.id)
    hauptkonto: Ort | None = None
    if vorhandene:
        erstes = bestand.konten[bestand.uebergeordnet(vorhandene[0])]
        hauptkonto = erstes.hauptkonto_id or erstes.id
        if bestand.konten[hauptkonto].geschlossen_am is not None:
            hauptkonto = None
    elif len(konten) == 1 and _kontoart(konten[0]) is Kontotyp.GELDMARKTFONDS:
        hauptkonto = _hauptkonto_der_bank(bestand, konten[0])
    ergebnis: list[Erkannt] = []
    for nummer, kennung in enumerate(konten, start=1):
        entscheidung = entscheidungen.get(nummer, KEINE)
        gefunden = fund[kennung]
        vorhanden = None if gefunden is None or gefunden[1] is None else gefunden[1]
        waehrung = (
            bestand.konten[vorhanden].waehrung
            if vorhanden is not None
            else kennung.waehrung
            or _geprueft(entscheidung.waehrung)
            or (EURO if ziel is None else ziel.waehrung)
        )
        erkannt = Erkannt(
            nummer=nummer,
            kennung=kennung,
            weg=Weg.NEU if gefunden is None else gefunden[0],
            wahl=Wahl.NEU,
            ort=Neu(nummer),
            name=_name(entscheidung.name)
            or _vorschlag(kennung, waehrung, None if ziel is None else bestand.namen.get(ziel.id)),
            waehrung=waehrung,
            art=_kontoart(kennung),
        )
        if gefunden is None:
            if entscheidung.wahl is Wahl.NEU:
                erkannt = replace(erkannt, weg=Weg.PERSON)
            elif not kennung.nennt_konto and ziel is None:
                erkannt = replace(erkannt, weg=Weg.OFFEN)
            erkannt = replace(erkannt, hauptkonto=hauptkonto)
            if hauptkonto is None:
                hauptkonto = Neu(nummer)
        elif vorhanden is None:
            erkannt = replace(erkannt, wahl=Wahl.AUSLASSEN, ort=None)
        else:
            erkannt = replace(
                erkannt,
                wahl=Wahl.VORHANDEN,
                ort=vorhanden,
                name=bestand.namen.get(vorhanden, "Nicht lesbar"),
                art=(
                    # Mit dem Auszug eines Geldmarktfonds wird das Konto einer (E-84).
                    erkannt.art
                    if erkannt.art is Kontotyp.GELDMARKTFONDS
                    else Kontotyp(bestand.konten[vorhanden].art)
                ),
            )
        ergebnis.append(erkannt)
    return ergebnis


def _geprueft(waehrung: str | None) -> str | None:
    if waehrung is not None and not ist_waehrung(waehrung):
        msg = "Diese Währung kennt das Programm nicht. Wähle eine aus der Liste."
        raise EingabeUngueltigError(msg)
    return waehrung


def _name(text: str | None) -> str | None:
    return " ".join((text or "").split()) or None


def _vorschlag(kennung: Kontokennung, waehrung: str, ziel: str | None) -> str:
    bank = _bank_der_vorlage(kennung)
    if bank is not None:
        teile = (bank, kennung.produkt, None if waehrung == EURO else waehrung)
        return " ".join(t for t in teile if t)
    nummer = kennung.iban or kennung.nummer
    if nummer is None:
        return "Neues Konto" if ziel is None else f"{ziel} {waehrung}"
    return f"Konto …{nummer[-4:]}" + ("" if waehrung == EURO else f" {waehrung}")


def _kontoart(kennung: Kontokennung) -> Kontotyp:
    vorlage = next((v for n, v in VORLAGEN.items() if n.value == kennung.vorlage), None)
    return Kontotyp.GIRO if vorlage is None else vorlage.kontoart(kennung)


def _pruefe_doppelte(erkannte: Sequence[Erkannt]) -> None:
    orte = [k.ort for k in erkannte if k.ort is not None]
    if len(set(orte)) != len(orte):
        msg = (
            "Zwei Konten der Datei würden in dasselbe Konto eingelesen. Wähle für jedes ein"
            " eigenes, sonst stimmt der Kontostand nicht."
        )
        raise EingabeUngueltigError(msg)


def _bank_der_vorlage(kennung: Kontokennung) -> str | None:
    return next((v.bank for n, v in VORLAGEN.items() if n.value == kennung.vorlage), None)


def _finde_gleiche_bank(bestand: Kontenbestand, erkannte: Sequence[Erkannt]) -> list[Erkannt]:
    """Je Konto, das neu entstehen soll, die vorhandenen, die es sein können (Kap. 8): offen, kein
    Topf, dieselbe Bank, Art und Währung, noch keinem Konto eines Auszugs zugeordnet. Nennen beide
    Seiten eine IBAN, muss es dieselbe sein. Hat die Person eines davon gewählt, bleibt es dabei."""
    vergeben = {bestand.uebergeordnet(k) for k in bestand.gemerkt.values() if k is not None}
    nach_namen = sorted(
        bestand.konten.values(), key=lambda k: (bestand.namen.get(k.id, "").casefold(), k.id)
    )

    def moegliche(erkannt: Erkannt) -> tuple[uuid.UUID, ...]:
        kennung = erkannt.kennung
        bank = _vergleichbar(_bank_der_vorlage(kennung) or kennung.bank)
        if bank is None or erkannt.weg not in (Weg.NEU, Weg.PERSON):
            return ()
        belegt = vergeben | {k.ort for k in erkannte if k is not erkannt}
        gefunden = tuple(
            k.id
            for k in nach_namen
            if k.id not in belegt
            and k.geschlossen_am is None
            and not k.topf
            and _vergleichbar(bestand.banken.get(k.id)) == bank
            and k.art == _kontoart(kennung).value
            and k.waehrung == erkannt.waehrung
            and (kennung.iban is None or bestand.ibans.get(k.id) in (None, kennung.iban))
            and (
                _kontoart(kennung) is not Kontotyp.GELDMARKTFONDS
                or ist_fondskonto(bestand, k, kennung)
            )
        )
        return gefunden if erkannt.wahl is Wahl.NEU or erkannt.ort in gefunden else ()

    return [replace(k, gleiche_bank=moegliche(k)) for k in erkannte]


def _vergleichbar(bank: str | None) -> str | None:
    """Name einer Bank ohne Leerzeichen am Rand und ohne Unterschied der Groß- und
    Kleinschreibung."""
    return (bank or "").strip().casefold() or None


def _erkenne_topf(
    bestand: Kontenbestand,
    nummer: int,
    kennung: Kontokennung,
    konto: Erkannt,
    entscheidung: Entscheidung,
) -> Erkannt:
    name = kennung.topf or ""
    neu = Erkannt(
        nummer=nummer,
        kennung=kennung,
        weg=Weg.NEU,
        wahl=Wahl.NEU,
        ort=Neu(nummer),
        name=_name(entscheidung.name) or name,
        waehrung=konto.waehrung,
        art=konto.art,
        gehoert_zu=konto.nummer,
    )
    toepfe = bestand.toepfe_von(konto.ort) if isinstance(konto.ort, uuid.UUID) else []
    ids = {t.id for t in toepfe}

    def vorhanden(weg: Weg, topf_id: uuid.UUID) -> Erkannt:
        return replace(
            neu,
            weg=weg,
            wahl=Wahl.VORHANDEN,
            ort=topf_id,
            name=bestand.namen.get(topf_id, "Nicht lesbar"),
        )

    if entscheidung.wahl is Wahl.VORHANDEN:
        topf = _gewaehlt(bestand, entscheidung.konto_id)
        if topf.id not in ids:
            msg = "Wähle einen Topf dieses Kontos."
            raise EingabeUngueltigError(msg)
        return vorhanden(Weg.PERSON, topf.id)
    if entscheidung.wahl is Wahl.AUSLASSEN:
        return replace(neu, weg=Weg.PERSON, wahl=Wahl.AUSLASSEN, ort=None)
    if entscheidung.wahl is not None:
        return replace(neu, weg=Weg.PERSON)
    merkmal = kennung.als_text()
    if merkmal in bestand.gemerkt:
        gemerkt = bestand.gemerkt[merkmal]
        if gemerkt is None:
            return replace(neu, weg=Weg.BEKANNT, wahl=Wahl.AUSLASSEN, ort=None)
        if gemerkt in ids:
            return vorhanden(Weg.BEKANNT, gemerkt)
    gleiche = [i for i in ids if bestand.namen.get(i, "").casefold() == name.casefold()]
    return vorhanden(Weg.BEKANNT, gleiche[0]) if len(gleiche) == 1 else neu


def _lege_zusammen(
    toepfe: Sequence[Erkannt], entscheidungen: Mapping[int, Entscheidung]
) -> tuple[Erkannt, ...]:
    je_nummer = {t.nummer: t for t in toepfe}
    ergebnis: list[Erkannt] = []
    for topf in toepfe:
        entscheidung = entscheidungen.get(topf.nummer, KEINE)
        if entscheidung.wahl is not Wahl.ZUSAMMEN:
            ergebnis.append(topf)
            continue
        anderer = je_nummer.get(entscheidung.mit or 0)
        if (
            anderer is None
            or anderer.nummer == topf.nummer
            or anderer.gehoert_zu != topf.gehoert_zu
            or entscheidungen.get(anderer.nummer, KEINE).wahl is Wahl.ZUSAMMEN
        ):
            msg = "Zusammenlegen lassen sich nur zwei Töpfe desselben Kontos."
            raise EingabeUngueltigError(msg)
        ergebnis.append(replace(topf, wahl=Wahl.ZUSAMMEN, ort=anderer.ort, name=anderer.name))
    return tuple(ergebnis)
