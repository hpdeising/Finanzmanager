# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verjährung je Bestandteil und je Zinsjahr (Fachkonzept Kap. 5.5).

Wie die Fristen wird die Verjährung aus Ereignissen berechnet und nie gespeichert. Wo Rechtslage
oder Datum unsicher sind, endet sie im Zweifel später (E-36).

Ablauf je Gegenstand (ein Bestandteil oder die Zinsen eines Bestandteils für ein Kalenderjahr):

1. Beginn und regelmäßiges Ende nach dem Fall der Tabelle in Kap. 5.5.
2. Neubeginn (§ 212 Abs. 1 BGB) durch Zahlung, Anerkenntnis, Antrag oder Vornahme einer
   Vollstreckungshandlung, solange die Verjährung läuft und noch nicht eingetreten ist: Die volle
   Frist beginnt mit dem Ereignis neu, ohne Jahresschluss.
3. Hemmung (§ 209 BGB): Tage, an denen die Verjährung gehemmt ist, zählen nicht; das Ende
   verschiebt sich um sie. Hemmung durch Mahnbescheid (§ 204 Abs. 1 Nr. 3, Abs. 2 BGB) und bei
   Verbraucherdarlehen ab Verzug (§ 497 Abs. 3 BGB).
4. § 193 BGB (P-01, Voreinstellung nach E-36): Fällt das Ende auf einen Samstag, Sonntag oder
   Feiertag, endet die Verjährung am nächsten Werktag.

Verweist ein Titel-Ereignis auf einen Titel, den der Gläubiger nur behauptet, rechnet das Programm
die Verjährung ein zweites Mal ohne diesen Titel (Kap. 5.5, E-59, P-28).
"""

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from enum import StrEnum

from app.kern.stammdaten import Feiertagskalender
from app.kern.zeit import datum_text
from app.rechenwerk import (
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Gruppe,
)
from app.rechenwerk.anrechnung import Anrechnungszeile
from app.rechenwerk.berechnung import Abschnitt
from app.rechenwerk.fristen import (
    Dauer,
    Einheit,
    Fristart,
    fristende,
    warnstufen,
)

EIN_TAG = timedelta(days=1)
SAMSTAG = 5
PFLICHTHINWEIS = (
    "Verjährung tritt nicht von selbst ein, sie muss als Einrede erhoben werden (§ 214 Abs. 1 "
    "BGB). Die Berechnung ist eine Näherung auf Grundlage der erfassten Ereignisse. Fehlt ein "
    "Ereignis, ist das Ergebnis falsch."
)
_NEUBEGINN = {
    Ereignistyp.ZAHLUNG,
    Ereignistyp.ANERKENNTNIS,
    Ereignistyp.VOLLSTRECKUNGSANTRAG,
    Ereignistyp.VOLLSTRECKUNGSHANDLUNG,
}
# Sofortige Beschwerde (§ 104 Abs. 3, § 567 ZPO) oder Erinnerung (§ 11 Abs. 2 Satz 1 RPflG);
# beide verhindern die berechnete Rechtskraft (Entscheidung vom 21.11.2026).
_RECHTSBEHELF_KFB = (Ereignistyp.SOFORTIGE_BESCHWERDE, Ereignistyp.ERINNERUNG)
_ENDE_MAHNVERFAHREN = {
    Ereignistyp.MAHNVERFAHREN_OHNE_TITEL_BEENDET,
    Ereignistyp.LETZTE_VERFAHRENSHANDLUNG,
}


class Verjaehrungsfall(StrEnum):
    """Fall der Tabelle in Kap. 5.5."""

    NICHT_TITULIERT = "nicht_tituliert"
    RECHTSKRAEFTIG_FESTGESTELLT = "rechtskraeftig_festgestellt"
    VERGLEICH_URKUNDE = "vergleich_urkunde"
    KOSTENFESTSETZUNGSBESCHLUSS = "kostenfestsetzungsbeschluss"
    KOSTEN_ZWANGSVOLLSTRECKUNG = "kosten_zwangsvollstreckung"
    LAUFENDE_ZINSEN = "laufende_zinsen"
    VERBRAUCHERDARLEHEN_ZINSEN = "verbraucherdarlehen_zinsen"

    @property
    def norm(self) -> str:
        return _NORM[self]

    @property
    def jahre(self) -> int:
        """Dauer der Verjährungsfrist in Jahren."""
        return 3 if self in _DREI_JAHRE else 30


_NORM = {
    Verjaehrungsfall.NICHT_TITULIERT: "§§ 195, 199 Abs. 1 BGB",
    Verjaehrungsfall.RECHTSKRAEFTIG_FESTGESTELLT: "§ 197 Abs. 1 Nr. 3, § 201 BGB; § 700 Abs. 1 ZPO",
    Verjaehrungsfall.VERGLEICH_URKUNDE: "§ 197 Abs. 1 Nr. 4, § 201 BGB",
    Verjaehrungsfall.KOSTENFESTSETZUNGSBESCHLUSS: "§ 197 Abs. 1 Nr. 3, § 201 BGB",
    Verjaehrungsfall.KOSTEN_ZWANGSVOLLSTRECKUNG: "§ 197 Abs. 1 Nr. 6, § 201 BGB",
    Verjaehrungsfall.LAUFENDE_ZINSEN: "§ 197 Abs. 2, §§ 195, 199 Abs. 1 BGB",
    Verjaehrungsfall.VERBRAUCHERDARLEHEN_ZINSEN: "§ 497 Abs. 3 BGB",
}
_DREI_JAHRE = {Verjaehrungsfall.NICHT_TITULIERT, Verjaehrungsfall.LAUFENDE_ZINSEN}


class NeubeginnUmfang(StrEnum):
    """P-02: Wirkt der Neubeginn durch Zahlung für alle Bestandteile oder nur für angerechnete?"""

    ALLE = "alle"
    ANGERECHNETE = "angerechnete"


class BehaupteterTitel(StrEnum):
    """P-28: Wie zählt ein Titel, den der Gläubiger nur behauptet, für die Verjährung?

    ``beide`` (Voreinstellung bis zur Klärung, Kap. 5.5): die Verjährung mit dem Titel und eine
    zweite ohne ihn. ``mit_titel`` rechnet ihn wie einen vorliegenden, ``ohne_titel`` lässt ihn
    und die auf ihn verweisenden Ereignisse weg; beide zeigen nur eine Variante.
    """

    BEIDE = "beide"
    MIT_TITEL = "mit_titel"
    OHNE_TITEL = "ohne_titel"


@dataclass(frozen=True, slots=True)
class Verjaehrungseinstellungen:
    """Einstellbare Prüfpunkte; Voreinstellungen nach Kap. 5.5 und E-36.

    ``neubeginn_vor_beginn`` rechnet eine ungeklärte Variante: Ein Ereignis nach der Entstehung,
    aber vor dem Anfang der regelmäßigen Frist (§ 199 Abs. 1 BGB) lässt sie schon ab diesem
    Ereignis laufen. Sie endet dann früher. Nur das Modul Forderungen fragt sie ab (E-70).
    """

    p01_193_bgb: bool = True
    p17_ruecklastschrift_neubeginn: bool = True
    p02_neubeginn: NeubeginnUmfang = NeubeginnUmfang.ALLE
    p28_behaupteter_titel: BehaupteterTitel = BehaupteterTitel.BEIDE
    neubeginn_vor_beginn: bool = False


class Fehlend(StrEnum):
    """Was fehlt, damit sich die Verjährung eines Gegenstands berechnen lässt (E-65).

    Das Programm setzt kein Ersatzdatum ein; es berechnet nicht und sagt, was fehlt.
    ``aufteilung``: eine nicht aufgeteilte Nebenforderung, ihre Verjährung gibt es erst nach
    der Aufteilung in Bestandteile nach Art.
    """

    AUFTEILUNG = "aufteilung"
    FAELLIGKEIT = "faelligkeit"
    ENTSTEHUNG = "entstehung"


@dataclass(frozen=True, slots=True)
class Verjaehrung:
    """Verjährung eines Gegenstands. ``ende`` fehlt, wenn sie sich nicht bestimmen lässt;
    ``fehlt`` nennt dann, was fehlt, sofern es eine Angabe ist (E-65).

    ``beginn`` ist der erste Tag, der zählt; ``hemmungstage`` die Tage, die nach § 209 BGB nicht
    zählen; ``neubeginn`` das letzte Ereignis, mit dem die Verjährung neu begann.
    """

    gegenstand: str
    bestandteil: str
    fall: Verjaehrungsfall
    beginn: date | None
    ende: date | None
    hemmungstage: int = 0
    neubeginn: date | None = None
    warnstufen: tuple[date, ...] = ()
    hinweise: tuple[str, ...] = ()
    fehlt: Fehlend | None = None
    zinsen_bis: date | None = None
    """Bei Zinsen der letzte Tag, bis zu dem sie zu diesem Gegenstand gehören; sonst leer."""

    @property
    def norm(self) -> str:
        return self.fall.norm

    @property
    def art(self) -> Fristart:
        """Verjährung ist eine Information mit Warnung 30 Tage vorher (Kap. 5.4)."""
        return Fristart.INFORMATION


@dataclass(frozen=True, slots=True)
class Verjaehrungsergebnis:
    """Verjährung aller Gegenstände einer Akte.

    ``ohne_behauptete_titel`` ist die zweite Variante bei einem nur behaupteten Titel (P-28):
    so, als gäbe es ihn und die Ereignisse, die auf ihn verweisen, nicht. Beide Varianten sind
    ungeklärt, bis der Titel vorliegt. Sie fehlt, wenn kein erfasstes Ereignis auf einen
    behaupteten Titel verweist.
    """

    eintraege: tuple[Verjaehrung, ...]
    warnungen: tuple[str, ...] = ()
    ohne_behauptete_titel: "Verjaehrungsergebnis | None" = None


@dataclass(frozen=True, slots=True)
class _Titel:
    datum: date | None
    fall: Verjaehrungsfall | None
    hinweis: str | None = None
    unbekannt: bool = False


@dataclass(frozen=True, slots=True)
class _Hemmung:
    von: date
    bis: date | None
    grund: str


@dataclass
class _Lauf:
    """``entstanden`` hat nur die regelmäßige Frist ab Jahresschluss: der erste Tag, ab dem ein
    Neubeginn vor ihrem Anfang überhaupt in Betracht kommt."""

    beginn: date
    grundende: date
    jahre: int
    neubeginn: date | None = None
    hinweise: list[str] = field(default_factory=list[str])
    entstanden: date | None = None


def verjaehrung_berechnen(
    bestandteile: Sequence[Bestandteil],
    ereignisse: Sequence[Ereignis],
    stichtag: date,
    kalender: Feiertagskalender,
    haushalt_land: str,
    *,
    verbraucherdarlehen: bool = False,
    einstellungen: Verjaehrungseinstellungen | None = None,
    abschnitte: Sequence[Abschnitt] = (),
    anrechnungen: Sequence[Anrechnungszeile] | None = None,
    behauptete_titel: Collection[uuid.UUID] = frozenset(),
) -> Verjaehrungsergebnis:
    """Verjährung aller Bestandteile und ihrer Zinsen zum ``stichtag`` (Kap. 5.5).

    ``abschnitte`` (aus ``berechne``) bestimmen, in welchen Jahren Zinsen entstanden sind;
    ``anrechnungen`` braucht es nur bei P-02 = ``angerechnete``. ``behauptete_titel`` sind die
    Titel der Akte mit Nachweis ``behauptet``. Verweist ein bis zum Stichtag erfasstes Ereignis
    auf einen von ihnen, rechnet die Verjährung nach P-28 mit dem Titel und ein zweites Mal ohne
    ihn und ohne die Ereignisse, die auf ihn verweisen; beide Male nach den Regeln aus Kap. 5.5,
    eine eigene Norm gibt es nicht (E-59). Ein Titel-Ereignis ohne Verweis gilt als vorliegend.

    Raises:
        ValueError: bei P-02 = ``angerechnete`` ohne ``anrechnungen``.
        StammdatenFehlenError: wenn der Feiertagskalender für eine nötige Einspruchsfrist nichts
            weiß.
    """
    einstellungen = einstellungen or Verjaehrungseinstellungen()
    if einstellungen.p02_neubeginn is NeubeginnUmfang.ANGERECHNETE and anrechnungen is None:
        msg = "Der Neubeginn nur für angerechnete Bestandteile braucht die Anrechnungen."
        raise ValueError(msg)

    def rechne(auswahl: Sequence[Ereignis]) -> Verjaehrungsergebnis:
        return _berechne(
            bestandteile,
            auswahl,
            stichtag,
            kalender,
            haushalt_land,
            verbraucherdarlehen,
            einstellungen,
            abschnitte,
            anrechnungen,
        )

    betroffen = any(
        e.titel_id is not None
        and e.titel_id in behauptete_titel
        and e.datum is not None
        and e.datum <= stichtag
        for e in ereignisse
    )
    variante = einstellungen.p28_behaupteter_titel
    if not betroffen or variante is BehaupteterTitel.MIT_TITEL:
        return rechne(ereignisse)
    ohne = [e for e in ereignisse if e.titel_id is None or e.titel_id not in behauptete_titel]
    if variante is BehaupteterTitel.OHNE_TITEL:
        return rechne(ohne)
    return replace(rechne(ereignisse), ohne_behauptete_titel=rechne(ohne))


def _berechne(
    bestandteile: Sequence[Bestandteil],
    ereignisse: Sequence[Ereignis],
    stichtag: date,
    kalender: Feiertagskalender,
    haushalt_land: str,
    verbraucherdarlehen: bool,
    einstellungen: Verjaehrungseinstellungen,
    abschnitte: Sequence[Abschnitt],
    anrechnungen: Sequence[Anrechnungszeile] | None,
) -> Verjaehrungsergebnis:
    """Eine Variante der Verjährung aus genau diesen Ereignissen (Kap. 5.5)."""
    erfasst = sorted(
        (e for e in ereignisse if e.datum is not None and e.datum <= stichtag),
        key=lambda e: e.datum or date.min,
    )
    warnungen: list[str] = []
    titel = _titel(erfasst, kalender, haushalt_land, warnungen)
    mahnverfahren = _hemmung_mahnverfahren(erfasst, titel)
    eintraege: list[Verjaehrung] = []
    uebernommen = any(e.typ is Ereignistyp.STAND_UEBERNOMMEN for e in ereignisse)
    for b in bestandteile:
        if b.entstanden_am is not None and b.entstanden_am > stichtag:
            continue
        if b.art is Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT:
            eintraege.append(_unaufgeteilt(b, titel))
            continue
        hemmungen = list(mahnverfahren)
        ohne_entstehung = False
        if verbraucherdarlehen:
            verzug = _hemmung_verzug(erfasst, titel, b, ersatzdatum=not uebernommen)
            ohne_entstehung = verzug is None
            hemmungen.extend(verzug or [])
        for gegenstand, fall, lauf, zinsen_bis in _gegenstaende(
            b, titel, abschnitte, verbraucherdarlehen
        ):
            if lauf is None or ohne_entstehung:
                fehlt = _fehlt(b, fall, ohne_entstehung=ohne_entstehung)
                if fall is Verjaehrungsfall.NICHT_TITULIERT and b.faellig_am is None:
                    warnungen.append(f"{b.kennung}: Fälligkeit fehlt; keine Verjährung berechnet.")
                elif fehlt is Fehlend.ENTSTEHUNG and ohne_entstehung:
                    warnungen.append(f"{b.kennung}: Entstehung fehlt; keine Verjährung berechnet.")
                eintraege.append(
                    Verjaehrung(
                        gegenstand, b.kennung, fall, None, None, fehlt=fehlt, zinsen_bis=zinsen_bis
                    )
                )
                continue
            neubeginn = _neubeginn_ereignisse(erfasst, b, gegenstand, einstellungen, anrechnungen)
            eintrag = _verjaehrung(
                gegenstand,
                b.kennung,
                fall,
                lauf,
                hemmungen,
                neubeginn,
                kalender,
                haushalt_land,
                einstellungen,
            )
            eintraege.append(replace(eintrag, zinsen_bis=zinsen_bis))
    return Verjaehrungsergebnis(tuple(eintraege), tuple(dict.fromkeys(warnungen)))


# --- Titel ------------------------------------------------------------------------------------


def _titel(
    erfasst: Sequence[Ereignis], kalender: Feiertagskalender, land: str, warnungen: list[str]
) -> _Titel:
    """Tag, ab dem die Forderung tituliert ist (Rechtskraft oder Errichtung), und ihr Fall.

    Eine erfasste Rechtskraft hat Vorrang. Sonst wird beim Vollstreckungsbescheid die Rechtskraft
    aus Zustellung plus Einspruchsfrist berechnet, wenn kein Einspruch erfasst ist (§ 700 Abs. 1,
    § 339 Abs. 1 ZPO): rechtskräftig mit dem Tag nach dem Ende der Einspruchsfrist.

    Der Kostenfestsetzungsbeschluss zählt nur, wenn kein anderer Titel erfasst ist. Seine
    Rechtskraft wird aus Zustellung plus Frist der sofortigen Beschwerde berechnet (§ 104 Abs. 3,
    § 569 Abs. 1 ZPO: zwei Wochen, Notfrist), wenn keine Beschwerde erfasst ist (Entscheidung vom
    21.11.2026).
    """

    def erstes(typ: Ereignistyp) -> Ereignis | None:
        return next((e for e in erfasst if e.typ is typ), None)

    kfb = erstes(Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS)
    nur_kfb = kfb is not None and not any(
        erstes(t) is not None
        for t in (
            Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
            Ereignistyp.ZUSTELLUNG_URTEIL,
            Ereignistyp.ERRICHTUNG_TITEL,
        )
    )
    if (rechtskraft := erstes(Ereignistyp.RECHTSKRAFT)) is not None:
        fall = (
            Verjaehrungsfall.KOSTENFESTSETZUNGSBESCHLUSS
            if nur_kfb
            else Verjaehrungsfall.RECHTSKRAEFTIG_FESTGESTELLT
        )
        return _Titel(rechtskraft.datum, fall)
    vb = erstes(Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID)
    if vb is not None and vb.datum is not None:
        if erstes(Ereignistyp.EINSPRUCH) is not None:
            warnungen.append("Einspruch erfasst, Rechtskraft fehlt: Verjährung offen.")
            return _Titel(None, None, unbekannt=True)
        ende = fristende(
            vb.datum, Dauer(2, Einheit.WOCHEN), Fristart.NOTFRIST, kalender, vb.gericht_land or land
        )
        return _Titel(
            ende + EIN_TAG,
            Verjaehrungsfall.RECHTSKRAEFTIG_FESTGESTELLT,
            "Rechtskraft berechnet aus Zustellung und Einspruchsfrist.",
        )
    if (errichtung := erstes(Ereignistyp.ERRICHTUNG_TITEL)) is not None:
        return _Titel(errichtung.datum, Verjaehrungsfall.VERGLEICH_URKUNDE)
    if erstes(Ereignistyp.ZUSTELLUNG_URTEIL) is not None:
        warnungen.append("Urteil erfasst, Rechtskraft fehlt: Verjährung offen.")
        return _Titel(None, None, unbekannt=True)
    if kfb is not None and kfb.datum is not None:
        if any(erstes(t) is not None for t in _RECHTSBEHELF_KFB):
            warnungen.append(
                "Rechtsbehelf gegen den Kostenfestsetzungsbeschluss erfasst, Rechtskraft fehlt:"
                " Verjährung offen."
            )
            return _Titel(None, None, unbekannt=True)
        ende = fristende(
            kfb.datum,
            Dauer(2, Einheit.WOCHEN),
            Fristart.NOTFRIST,
            kalender,
            kfb.gericht_land or land,
        )
        return _Titel(
            ende + EIN_TAG,
            Verjaehrungsfall.KOSTENFESTSETZUNGSBESCHLUSS,
            "Rechtskraft berechnet aus Zustellung und Frist der sofortigen Beschwerde.",
        )
    return _Titel(None, None)


# --- Gegenstände --------------------------------------------------------------------------------


def _unaufgeteilt(b: Bestandteil, titel: _Titel) -> Verjaehrung:
    """Eine nicht aufgeteilte Nebenforderung: keine Verjährung, erst nach der Aufteilung (E-65).

    Kosten und Zinsen verjähren nach Kap. 5.5 verschieden; welcher Teil der Summe welcher Fall
    ist, sagt erst die Aufteilung. Der Fall nennt nur, ob ein Titel sie erfasst.
    """
    erfasst = titel.datum is not None and (
        b.entstanden_am is None or b.entstanden_am <= titel.datum
    )
    fall = titel.fall if erfasst and titel.fall is not None else Verjaehrungsfall.NICHT_TITULIERT
    return Verjaehrung(b.kennung, b.kennung, fall, None, None, fehlt=Fehlend.AUFTEILUNG)


def _fehlt(b: Bestandteil, fall: Verjaehrungsfall, *, ohne_entstehung: bool) -> Fehlend | None:
    """Die Angabe, ohne die sich die Verjährung nicht berechnen lässt (E-65); ``None``, wenn
    etwas anderes fehlt, etwa die Rechtskraft."""
    if ohne_entstehung:
        return Fehlend.ENTSTEHUNG
    if fall is Verjaehrungsfall.NICHT_TITULIERT and b.faellig_am is None:
        return Fehlend.FAELLIGKEIT
    if fall is Verjaehrungsfall.KOSTEN_ZWANGSVOLLSTRECKUNG and b.entstanden_am is None:
        return Fehlend.ENTSTEHUNG
    return None


def _gegenstaende(
    b: Bestandteil, titel: _Titel, abschnitte: Sequence[Abschnitt], verbraucherdarlehen: bool
) -> Iterable[tuple[str, Verjaehrungsfall, _Lauf | None, date | None]]:
    """Gegenstände eines Bestandteils mit Fall und regelmäßigem Lauf (ohne Lauf: offen), bei Zinsen
    mit dem letzten Tag, bis zu dem sie dazugehören."""
    if b.art is Bestandteilart.KOSTEN_VOLLSTRECKUNG:
        fall = Verjaehrungsfall.KOSTEN_ZWANGSVOLLSTRECKUNG
        yield b.kennung, fall, _ab_ereignis(b.entstanden_am, fall), None
    elif (
        titel.datum is not None
        and titel.fall is not None
        and (b.entstanden_am is None or b.entstanden_am <= titel.datum)
    ):
        lauf = _ab_ereignis(titel.datum, titel.fall)
        if lauf is not None and titel.hinweis:
            lauf.hinweise.append(titel.hinweis)
        yield b.kennung, titel.fall, lauf, None
    elif titel.unbekannt:
        yield b.kennung, Verjaehrungsfall.RECHTSKRAEFTIG_FESTGESTELLT, None, None
        return
    else:
        start = _kenntnis(b)
        fall = Verjaehrungsfall.NICHT_TITULIERT
        entstanden = b.entstanden_am or b.faellig_am
        regel = _ab_jahresschluss(start.year, fall, entstanden) if start else None
        yield b.kennung, fall, regel, None
    yield from _zinsen(b, titel, abschnitte, verbraucherdarlehen)


def _zinsen(
    b: Bestandteil, titel: _Titel, abschnitte: Sequence[Abschnitt], verbraucherdarlehen: bool
) -> Iterable[tuple[str, Verjaehrungsfall, _Lauf | None, date | None]]:
    """Zinsen eines Bestandteils: bis zur Titulierung mit dem Titel; danach je Kalenderjahr
    der Entstehung (§ 197 Abs. 2 BGB), bei Verbraucherdarlehen 30 Jahre (§ 497 Abs. 3 BGB)."""
    tage = [(a.von, a.bis) for a in abschnitte if a.bestandteil == b.kennung and a.zins > 0]
    if not tage:
        return
    if titel.datum is not None and titel.fall is not None:
        if any(von <= titel.datum for von, _ in tage):
            yield (
                f"{b.kennung}: Zinsen bis Titulierung",
                titel.fall,
                _ab_ereignis(titel.datum, titel.fall),
                titel.datum,
            )
        danach = [(max(von, titel.datum + EIN_TAG), bis) for von, bis in tage if bis > titel.datum]
        if not danach:
            return
        if verbraucherdarlehen:
            fall = Verjaehrungsfall.VERBRAUCHERDARLEHEN_ZINSEN
            yield (
                f"{b.kennung}: Zinsen ab Titulierung",
                fall,
                _ab_ereignis(titel.datum, fall),
                date.max,
            )
            return
        fall = Verjaehrungsfall.LAUFENDE_ZINSEN
    else:
        danach = tage
        fall = Verjaehrungsfall.NICHT_TITULIERT
    jahre = sorted({j for von, bis in danach for j in range(von.year, bis.year + 1)})
    for jahr in jahre:
        erster = min(
            max(von, date(jahr, 1, 1)) for von, bis in danach if von.year <= jahr <= bis.year
        )
        regel = _ab_jahresschluss(jahr, fall, erster)
        yield f"{b.kennung}: Zinsen {jahr}", fall, regel, date(jahr, 12, 31)


def _kenntnis(b: Bestandteil) -> date | None:
    """Fälligkeit; die Kenntnis des Gläubigers gilt mit ihr als gegeben, wenn nichts anderes
    erfasst ist (Entscheidung vom 20.11.2026)."""
    if b.faellig_am is None:
        return None
    return max(b.faellig_am, b.kenntnis_am or b.faellig_am)


def _ab_ereignis(tag: date | None, fall: Verjaehrungsfall) -> _Lauf | None:
    """Beginn mit einem Ereignis (§ 201 BGB, § 187 Abs. 1 BGB): der Tag selbst zählt nicht."""
    if tag is None:
        return None
    return _Lauf(tag + EIN_TAG, _plus_jahre(tag, fall.jahre), fall.jahre)


def _ab_jahresschluss(jahr: int, fall: Verjaehrungsfall, entstanden: date | None) -> _Lauf:
    """Beginn mit dem Schluss des Jahres (§ 199 Abs. 1 BGB)."""
    return _Lauf(
        date(jahr + 1, 1, 1),
        date(jahr + fall.jahre, 12, 31),
        fall.jahre,
        entstanden=entstanden,
    )


def _plus_jahre(tag: date, jahre: int) -> date:
    return fristende(tag, Dauer(jahre, Einheit.JAHRE), Fristart.INFORMATION)


# --- Hemmung und Neubeginn ---------------------------------------------------------------------


def _hemmung_mahnverfahren(erfasst: Sequence[Ereignis], titel: _Titel) -> list[_Hemmung]:
    """§ 204 Abs. 1 Nr. 3, Abs. 2 BGB: ab Zustellung des Mahnbescheids; endet mit der
    Rechtskraft des Vollstreckungsbescheids, sonst sechs Monate nach der Beendigung ohne Titel
    oder der letzten Verfahrenshandlung. Ohne solches Ereignis dauert sie an."""
    hemmungen: list[_Hemmung] = []
    for mb in (e for e in erfasst if e.typ is Ereignistyp.ZUSTELLUNG_MAHNBESCHEID):
        if mb.datum is None:
            continue
        grund = "gehemmt durch das Mahnverfahren (§ 204 Abs. 1 Nr. 3, Abs. 2 BGB)"
        if titel.datum is not None and titel.datum >= mb.datum:
            hemmungen.append(_Hemmung(mb.datum, titel.datum, grund))
            continue
        ende = [
            e.datum
            for e in erfasst
            if e.typ in _ENDE_MAHNVERFAHREN and e.datum and e.datum >= mb.datum
        ]
        bis = fristende(max(ende), Dauer(6, Einheit.MONATE), Fristart.INFORMATION) if ende else None
        hemmungen.append(_Hemmung(mb.datum, bis, grund))
    return hemmungen


def _hemmung_verzug(
    erfasst: Sequence[Ereignis], titel: _Titel, b: Bestandteil, *, ersatzdatum: bool = True
) -> list[_Hemmung] | None:
    """§ 497 Abs. 3 BGB: ab Verzug bis zur Titulierung, höchstens zehn Jahre ab Entstehung.

    Fehlt die Entstehung, zählen die zehn Jahre ab dem Verzug. Bei einer übernommenen Akte
    (``ersatzdatum`` falsch) setzt das Programm kein Ersatzdatum ein (E-65): dann ``None``,
    die Verjährung des Bestandteils wird nicht berechnet.
    """
    verzug = next((e for e in erfasst if e.typ is Ereignistyp.VERZUG_EINGETRETEN), None)
    if verzug is None or verzug.datum is None:
        return []
    if b.entstanden_am is None and not ersatzdatum:
        return None
    grenze = _plus_jahre(b.entstanden_am or verzug.datum, 10)
    bis = min(titel.datum, grenze) if titel.datum is not None else grenze
    return [_Hemmung(verzug.datum, bis, "gehemmt ab Verzug (§ 497 Abs. 3 BGB)")]


def _neubeginn_ereignisse(
    erfasst: Sequence[Ereignis],
    b: Bestandteil,
    gegenstand: str,
    einstellungen: Verjaehrungseinstellungen,
    anrechnungen: Sequence[Anrechnungszeile] | None,
) -> list[date]:
    """Tage mit Neubeginn nach § 212 Abs. 1 BGB für diesen Gegenstand (P-02, P-17)."""
    zinsen = gegenstand != b.kennung
    tage: list[date] = []
    for e in erfasst:
        if e.typ not in _NEUBEGINN or e.datum is None:
            continue
        if e.zurueckgegeben and not einstellungen.p17_ruecklastschrift_neubeginn:
            continue
        if (
            e.typ is Ereignistyp.ZAHLUNG
            and einstellungen.p02_neubeginn is NeubeginnUmfang.ANGERECHNETE
            and not _angerechnet(e.datum, b.kennung, zinsen, anrechnungen or ())
        ):
            continue
        tage.append(e.datum)
    return tage


def _angerechnet(
    tag: date, kennung: str, zinsen: bool, anrechnungen: Sequence[Anrechnungszeile]
) -> bool:
    return any(
        z.zahlung.datum == tag
        and z.bestandteil == kennung
        and z.angerechnet > 0
        and ((z.gruppe is Gruppe.ZINSEN) == zinsen)
        for z in anrechnungen
    )


# --- Lauf ---------------------------------------------------------------------------------------


def _verjaehrung(
    gegenstand: str,
    kennung: str,
    fall: Verjaehrungsfall,
    lauf: _Lauf,
    hemmungen: Sequence[_Hemmung],
    neubeginn: Sequence[date],
    kalender: Feiertagskalender,
    land: str,
    einstellungen: Verjaehrungseinstellungen,
) -> Verjaehrung:
    for tag in sorted(neubeginn):
        ende, _ = _mit_hemmung(lauf.beginn, lauf.grundende, hemmungen)
        vor_beginn = tag < lauf.beginn - EIN_TAG
        if vor_beginn and not (
            einstellungen.neubeginn_vor_beginn
            and lauf.entstanden is not None
            and tag >= lauf.entstanden
        ):
            continue  # vor Beginn der Verjährung
        if ende is not None and tag > ende:
            break  # Verjährung schon eingetreten (§ 212 BGB setzt eine laufende voraus)
        neu = _Lauf(tag + EIN_TAG, _plus_jahre(tag, lauf.jahre), lauf.jahre, tag, lauf.hinweise)
        neu_ende, _ = _mit_hemmung(neu.beginn, neu.grundende, hemmungen)
        if vor_beginn or ende is None or neu_ende is None or neu_ende >= ende:
            lauf = neu
    ende, tage = _mit_hemmung(lauf.beginn, lauf.grundende, hemmungen)
    hinweise = list(lauf.hinweise)
    if lauf.neubeginn is not None:
        hinweise.append(f"Neubeginn am {datum_text(lauf.neubeginn)} (§ 212 Abs. 1 BGB).")
    for h in hemmungen:
        if _ueberlappt(h, lauf.beginn, ende):
            hinweise.append(h.grund + ("" if h.bis else ", noch nicht beendet"))
    if ende is not None and einstellungen.p01_193_bgb:
        ende = _paragraf_193(ende, kalender, land)
    return Verjaehrung(
        gegenstand,
        kennung,
        fall,
        lauf.beginn,
        ende,
        tage,
        lauf.neubeginn,
        warnstufen(ende, Fristart.INFORMATION) if ende else (),
        tuple(dict.fromkeys(hinweise)),
    )


def _mit_hemmung(
    beginn: date, grundende: date, hemmungen: Sequence[_Hemmung]
) -> tuple[date | None, int]:
    """Ende nach § 209 BGB: um die gehemmten Tage zwischen Beginn und Ende verschoben. Dauert eine
    Hemmung an, die in die Frist fällt, gibt es kein Ende."""
    ende = grundende
    tage = 0
    while True:
        if any(h.bis is None and h.von <= ende for h in hemmungen):
            return None, tage
        gesamt = _gehemmte_tage(beginn, ende, hemmungen)
        if gesamt == tage:
            return ende, tage
        tage = gesamt
        ende = grundende + timedelta(days=tage)


def _gehemmte_tage(beginn: date, ende: date, hemmungen: Sequence[_Hemmung]) -> int:
    """Gehemmte Tage zwischen ``beginn`` und ``ende``, beide eingeschlossen, ohne Doppelzählung."""
    tage: set[date] = set()
    for h in hemmungen:
        if h.bis is None:
            continue
        von, bis = max(h.von, beginn), min(h.bis, ende)
        tag = von
        while tag <= bis:
            tage.add(tag)
            tag += EIN_TAG
    return len(tage)


def _ueberlappt(h: _Hemmung, beginn: date, ende: date | None) -> bool:
    bis = h.bis or date.max
    return h.von <= (ende or date.max) and bis >= beginn


def _paragraf_193(ende: date, kalender: Feiertagskalender, land: str) -> date:
    """§ 193 BGB: Ende an Samstag, Sonntag oder Feiertag am Leistungsort -> nächster Werktag.

    Nach E-36 zählen hier auch Feiertage, die nur in Teilen des Landes gelten (später).

    Raises:
        StammdatenFehlenError: wenn das Ende nach dem Feiertagskalender liegt (Fehler statt
            Schätzung, Entscheidung vom 21.11.2026).
    """
    while (
        ende.weekday() >= SAMSTAG
        or kalender.ist_feiertag(ende, land)
        or kalender.regionaler_feiertag(ende, land) is not None
    ):
        ende += EIN_TAG
    return ende
