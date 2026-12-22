# SPDX-License-Identifier: AGPL-3.0-or-later
"""Status, Merkmale und Nachwirkungs-Aufgaben einer Akte (Fachkonzept Kap. 6).

Der Status wird aus Ereignissen und der Restschuld berechnet und nie gespeichert (Entscheidung
vom 20.11.2026). Wie bei Fristen und Verjährung zählen nur Ereignisse mit Datum bis zum Stichtag;
ein Ereignis ``zahlung``, dessen Buchung storniert ist, liefert der Aufrufer nicht (E-26).

Ablauf:

1. Status aus den Ereignissen: ``offen``, ``mahnverfahren`` ab Zustellung des Mahnbescheids
   und zurück nach ``offen``, wenn das Mahnverfahren ohne Titel endet, ``tituliert`` ab einem
   Titel-Ereignis.
2. Ist die Restschuld 0,00 € und wurde sie durch Zahlungen oder einen Erlass erreicht (E-58),
   entstehen die Nachwirkungs-Aufgaben. Solange eine von ihnen offen ist, ist die Akte in der
   ``nachwirkung``; sind alle erledigt, die keine Information sind, ist sie ``ausgeglichen``,
   also bereit zum Schließen (Entscheidung vom 21.11.2026).
3. ``geschlossen`` setzt der Nutzer mit dem Ereignis ``akte_geschlossen``, frühestens wenn die
   Restschuld 0,00 € ist und alle Nachwirkungs-Aufgaben erledigt sind. Informationen bleiben
   sichtbar.
4. Rückweg (E-37): Steigt die Restschuld wieder über 0,00 €, gilt wieder der Status aus 1.
5. Als irrtümlich angelegt geschlossen (E-46, Entscheidung vom 08.12.2026): Ab dem Ereignis
   ``akte_irrtuemlich`` ist die Akte ``geschlossen``, ohne Merkmale, Nachwirkungs-Aufgaben und
   Warnungen. Alle ihre Buchungen sind dann storniert; Schritte 1 bis 4 entfallen.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from app.module.verbindlichkeiten.berechnung import Ergebnis
from app.module.verbindlichkeiten.domain import (
    VERGLEICHSEREIGNISSE,
    Ereignis,
    Ereignistyp,
    Zahlung,
)
from app.module.verbindlichkeiten.fristen import Dauer, Einheit, Fristart, fristende

EIN_TAG = timedelta(days=1)
HINWEIS_IRRTUEMLICH = "Als irrtümlich angelegt geschlossen; alle Buchungen sind storniert."
HINWEIS_VOLLSTRECKUNG_TROTZ_ERFUELLUNG = (
    "Der Gläubiger vollstreckt nach dem Ausgleich weiter. Dagegen kommen die "
    "Vollstreckungsabwehrklage (§ 767 ZPO) und die einstweilige Einstellung der "
    "Zwangsvollstreckung (§ 769 ZPO) in Betracht. Anwaltliche Hilfe wird empfohlen."
)

_TITEL = {
    Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
    Ereignistyp.ZUSTELLUNG_URTEIL,
    Ereignistyp.ERRICHTUNG_TITEL,
    Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
}
_VOLLSTRECKUNG = {
    Ereignistyp.VOLLSTRECKUNGSANTRAG,
    Ereignistyp.VOLLSTRECKUNGSHANDLUNG,
    Ereignistyp.VOLLSTRECKUNGSMASSNAHME_BEGONNEN,
}


class Status(StrEnum):
    """Lebenszyklus einer Akte (Kap. 6), in seiner Reihenfolge."""

    OFFEN = "offen"
    MAHNVERFAHREN = "mahnverfahren"
    TITULIERT = "tituliert"
    NACHWIRKUNG = "nachwirkung"
    AUSGEGLICHEN = "ausgeglichen"
    GESCHLOSSEN = "geschlossen"


class Merkmal(StrEnum):
    """Merkmale unabhängig vom Status (Kap. 6), abgeleitet aus Ereignissen."""

    RATENPLAN_AKTIV = "ratenplan_aktiv"
    VOLLSTRECKUNG_AKTIV = "vollstreckung_aktiv"
    BESTRITTEN = "bestritten"
    SCHULDNERVERZEICHNIS_EINGETRAGEN = "schuldnerverzeichnis_eingetragen"
    VERJAEHRUNG_EINGEWANDT = "verjaehrung_eingewandt"
    # Ab M9b (E-57): Fristen und Verjährung laufen weiter, Warnungen bleiben.
    RUHEND = "ruhend"
    # Ab M9b (E-58): außergerichtlicher Vergleich; er ändert weder Status noch Restschuld.
    VERGLEICH_OFFEN = "vergleich_offen"
    VERGLEICH_VEREINBART = "vergleich_vereinbart"
    # Ab 19.12.2026 (E-65): Stand übernommen, Angaben noch nicht vollständig.
    STAND_UEBERNOMMEN = "stand_uebernommen"


class Aufgabentyp(StrEnum):
    """Nachwirkungs-Aufgaben bei Ausgleich (Kap. 6), in der Reihenfolge des Fachkonzepts."""

    QUITTUNG_ANFORDERN = "quittung_anfordern"
    TITEL_HERAUSVERLANGEN = "titel_herausverlangen"
    VORZEITIGE_LOESCHUNG = "vorzeitige_loeschung"
    AUSKUNFTEI_PRUEFEN = "auskunftei_pruefen"
    AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN = "auskunftei_loeschdatum_ueberwachen"

    @property
    def norm(self) -> str:
        return _NORM[self]

    @property
    def information(self) -> bool:
        """Eine Information ist nie zu erledigen und hindert das Schließen nicht."""
        return self is Aufgabentyp.AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN


_NORM = {
    Aufgabentyp.QUITTUNG_ANFORDERN: "§ 368 BGB",
    Aufgabentyp.TITEL_HERAUSVERLANGEN: "§ 371 BGB analog; § 757 Abs. 1 ZPO",
    Aufgabentyp.VORZEITIGE_LOESCHUNG: "§ 882e Abs. 3 Nr. 1 ZPO",
    Aufgabentyp.AUSKUNFTEI_PRUEFEN: "Art. 15 DSGVO",
    Aufgabentyp.AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN: (
        "Verhaltensregeln der Auskunfteien (Code of Conduct)"
    ),
}
_ERLEDIGT_DURCH = {
    Aufgabentyp.QUITTUNG_ANFORDERN: Ereignistyp.QUITTUNG_ERHALTEN,
    Aufgabentyp.TITEL_HERAUSVERLANGEN: Ereignistyp.TITEL_ERHALTEN,
    Aufgabentyp.AUSKUNFTEI_PRUEFEN: Ereignistyp.ERLEDIGT_GEMELDET_AUSKUNFTEI,
}


@dataclass(frozen=True, slots=True)
class Aufgabe:
    """Eine Nachwirkungs-Aufgabe. ``faellig_ab`` fehlt, wo es kein Datum gibt."""

    typ: Aufgabentyp
    faellig_ab: date | None
    erledigt_am: date | None = None

    @property
    def norm(self) -> str:
        return self.typ.norm

    @property
    def information(self) -> bool:
        return self.typ.information


@dataclass(frozen=True, slots=True)
class Statusergebnis:
    status: Status
    merkmale: frozenset[Merkmal]
    aufgaben: tuple[Aufgabe, ...] = ()
    ausgeglichen_am: date | None = None
    hinweise: tuple[str, ...] = ()
    warnungen: tuple[str, ...] = ()


def status_berechnen(
    ereignisse: Sequence[Ereignis], stichtag: date, ergebnis: Ergebnis
) -> Statusergebnis:
    """Status, Merkmale und Nachwirkungs-Aufgaben zum ``stichtag`` (Kap. 6).

    ``ergebnis`` ist die Berechnung zum selben Stichtag (``berechne``); aus ihr kommen Restschuld
    und Ausgleichstag. Eine als irrtümlich angelegt geschlossene Akte ist ab diesem Tag
    ``geschlossen``, ohne Merkmale, Aufgaben und Warnungen (E-46).
    """
    if irrtuemlich_am(ereignisse, stichtag) is not None:
        return status_irrtuemlich()
    erfasst = _bis(ereignisse, stichtag)
    grundstatus = _grundstatus(erfasst)
    merkmale = _merkmale(erfasst, stichtag, tilgende_erlasse(ergebnis))
    if stand_uebernommen(ereignisse):
        merkmale = merkmale | {Merkmal.STAND_UEBERNOMMEN}
    if erledigt_uebernommen_am(ereignisse, stichtag) is not None:
        # Erledigt übernommen (E-65): geschlossen mit dem Stand, ohne Nachwirkungs-Aufgaben.
        return Statusergebnis(Status.GESCHLOSSEN, merkmale, hinweise=(HINWEIS_ERLEDIGT,))
    warnungen: list[str] = []
    schliessen = [e.datum for e in erfasst if e.typ is Ereignistyp.AKTE_GESCHLOSSEN and e.datum]

    ausgeglichen_am = _ausgleichstag(ergebnis)
    if ausgeglichen_am is None:
        if schliessen:
            warnungen.append(
                "Die Akte ist nicht geschlossen: Die Restschuld liegt über 0,00\u00a0€."
            )
        return Statusergebnis(grundstatus, merkmale, warnungen=tuple(warnungen))

    aufgaben = _aufgaben(erfasst, ausgeglichen_am, grundstatus, stichtag)
    hinweise: list[str] = []
    if _vollstreckung_nach_ausgleich(erfasst, ausgeglichen_am, merkmale):
        hinweise.append(HINWEIS_VOLLSTRECKUNG_TROTZ_ERFUELLUNG)

    status = Status.AUSGEGLICHEN if _darf_schliessen(aufgaben, stichtag) else Status.NACHWIRKUNG
    gueltig = [tag for tag in schliessen if tag >= ausgeglichen_am]
    if any(_darf_schliessen(aufgaben, tag) for tag in gueltig):
        status = Status.GESCHLOSSEN
    elif gueltig:
        warnungen.append(
            "Schließen nicht wirksam: Am Tag des Schließens waren Nachwirkungs-Aufgaben offen."
        )
    return Statusergebnis(
        status, merkmale, aufgaben, ausgeglichen_am, tuple(hinweise), tuple(warnungen)
    )


HINWEIS_ERLEDIGT = (
    "Erledigt übernommen: Die Akte ist mit ihrem letzten Stand geschlossen, ohne Aufgaben zur"
    " Nachwirkung."
)


def stand_uebernommen(ereignisse: Sequence[Ereignis]) -> bool:
    """Ob das Merkmal ``stand_uebernommen`` gilt (E-65): Die Übernahme hat es gesetzt, und kein
    ``als_vollstaendig_markiert`` hat es beendet.

    Gesetzt wird es nur einmal, von der Übernahme; beendet nur, solange es gilt. Deshalb kommt
    es auf die Reihenfolge der beiden nicht an. Das Merkmal hängt nicht am Stichtag: Es sagt, ob
    die Angaben der Akte vollständig sind, und gilt deshalb für jeden Stichtag gleich.
    """
    typen = {e.typ for e in ereignisse}
    return (
        Ereignistyp.STAND_UEBERNOMMEN in typen
        and Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT not in typen
    )


def erledigt_uebernommen_am(ereignisse: Sequence[Ereignis], stichtag: date) -> date | None:
    """Tag, an dem eine erledigt übernommene Akte geschlossen ist, wenn er bis zum ``stichtag``
    liegt (E-65)."""
    return min(
        (
            e.datum
            for e in ereignisse
            if e.typ is Ereignistyp.ERLEDIGT_UEBERNOMMEN
            and e.datum is not None
            and e.datum <= stichtag
        ),
        default=None,
    )


def status_irrtuemlich() -> Statusergebnis:
    """Status einer als irrtümlich angelegt geschlossenen Akte: ``geschlossen``, ohne Merkmale,
    Aufgaben und Warnungen (E-46)."""
    return Statusergebnis(Status.GESCHLOSSEN, frozenset(), hinweise=(HINWEIS_IRRTUEMLICH,))


def irrtuemlich_am(ereignisse: Sequence[Ereignis], stichtag: date) -> date | None:
    """Tag, an dem die Akte als irrtümlich angelegt geschlossen wurde, wenn er bis zum
    ``stichtag`` liegt (E-46)."""
    return min(
        (
            e.datum
            for e in ereignisse
            if e.typ is Ereignistyp.AKTE_IRRTUEMLICH and e.datum is not None and e.datum <= stichtag
        ),
        default=None,
    )


def _grundstatus(erfasst: Sequence[Ereignis]) -> Status:
    """Status vor dem Ausgleich: ``tituliert`` mit einem Titel-Ereignis, sonst
    ``mahnverfahren`` mit der Zustellung eines Mahnbescheids, sonst ``offen`` (Kap. 6).

    Endet das Mahnverfahren ohne Titel, ist die Akte wieder ``offen``, bis ein neuer Mahnbescheid
    zugestellt wird (Entscheidung vom 21.11.2026)."""
    if any(e.typ in _TITEL for e in erfasst):
        return Status.TITULIERT
    if _zuletzt(
        erfasst, Ereignistyp.ZUSTELLUNG_MAHNBESCHEID, Ereignistyp.MAHNVERFAHREN_OHNE_TITEL_BEENDET
    ):
        return Status.MAHNVERFAHREN
    return Status.OFFEN


def _ausgleichstag(ergebnis: Ergebnis) -> date | None:
    """Ausgleichstag, wenn die Restschuld 0,00 € ist (Kap. 6, E-58).

    Das ist die Wertstellung der letzten Zahlung, die auf einen Bestandteil angerechnet wurde,
    oder der Tag des letzten Erlasses, wenn er später liegt. Es zählen nur Zahlungen und Erlasse,
    die etwas angerechnet oder erlassen haben. Ohne Zahlung und ohne Erlass ist eine Restschuld
    von 0,00 € kein Ausgleich.
    """
    if ergebnis.gesamt != 0:
        return None
    tage = [z.zahlung.datum for z in ergebnis.anrechnungen if z.bestandteil and z.angerechnet > 0]
    tage += [z.erlass.datum for z in ergebnis.erlasse if z.erlassen > 0]
    return max(tage, default=None)


def tilgende_erlasse(ergebnis: Ergebnis) -> frozenset[date]:
    """Tage der Erlasse, mit denen die Restschuld 0,00 € erreicht (Kap. 6, E-58).

    Nur ein Erlass, der etwas erlassen hat, zählt. Ob ein Erlass tilgt, hängt nur an der
    Berechnung bis zu seinem Tag; jede Berechnung zu einem späteren Stichtag liefert ihn gleich.
    """
    return frozenset(
        w.erlass.datum
        for w in ergebnis.erlasswirkungen
        if w.erlassen > 0 and w.restschuld_danach == 0
    )


def _merkmale(
    erfasst: Sequence[Ereignis], stichtag: date, tilgende_erlasse: frozenset[date]
) -> frozenset[Merkmal]:
    merkmale: set[Merkmal] = set()
    if _zuletzt(erfasst, Ereignistyp.RATENPLAN_VEREINBART, Ereignistyp.RATENPLAN_BEENDET):
        merkmale.add(Merkmal.RATENPLAN_AKTIV)
    if _zuletzt(erfasst, Ereignistyp.FORDERUNG_BESTRITTEN, Ereignistyp.BESTREITEN_BEENDET):
        merkmale.add(Merkmal.BESTRITTEN)
    begonnen = sum(e.typ is Ereignistyp.VOLLSTRECKUNGSMASSNAHME_BEGONNEN for e in erfasst)
    aufgehoben = sum(e.typ is Ereignistyp.VOLLSTRECKUNGSMASSNAHME_AUFGEHOBEN for e in erfasst)
    if begonnen > aufgehoben:
        merkmale.add(Merkmal.VOLLSTRECKUNG_AKTIV)
    if _eintragung(erfasst, stichtag) is not None:
        merkmale.add(Merkmal.SCHULDNERVERZEICHNIS_EINGETRAGEN)
    if any(e.typ is Ereignistyp.VERJAEHRUNG_EINGEWANDT for e in erfasst):
        merkmale.add(Merkmal.VERJAEHRUNG_EINGEWANDT)
    if _ruht(erfasst):
        merkmale.add(Merkmal.RUHEND)
    if _offenes_angebot(erfasst, stichtag) is not None:
        merkmale.add(Merkmal.VERGLEICH_OFFEN)
    if _vereinbarung(erfasst, tilgende_erlasse) is not None:
        merkmale.add(Merkmal.VERGLEICH_VEREINBART)
    return frozenset(merkmale)


def offenes_vergleichsangebot(ereignisse: Sequence[Ereignis], stichtag: date) -> Ereignis | None:
    """Das ``vergleich_angeboten``, das am ``stichtag`` das Merkmal ``vergleich_offen`` setzt;
    sonst ``None`` (Kap. 6, E-58).

    Maßgeblich ist das letzte von ``vergleich_angeboten``, ``vergleich_vereinbart`` und
    ``vergleich_gescheitert`` bis zum Stichtag. Ein Angebot mit „gültig bis“ endet mit Ablauf
    dieses Tags.
    """
    return _offenes_angebot(_bis(ereignisse, stichtag), stichtag)


def vereinbarter_vergleich(
    ereignisse: Sequence[Ereignis], stichtag: date, ergebnis: Ergebnis
) -> Ereignis | None:
    """Das ``vergleich_vereinbart``, das am ``stichtag`` das Merkmal ``vergleich_vereinbart``
    setzt; sonst ``None`` (Kap. 6, E-58).

    Maßgeblich ist das letzte von ``vergleich_vereinbart``, ``vergleich_gescheitert`` und einem
    ``erlass``, mit dem die Restschuld 0,00 € erreicht, bis zum Stichtag; ein neues Angebot
    beendet die Vereinbarung nicht. ``ergebnis`` ist die Berechnung zum selben Stichtag; aus ihr
    kommt, welcher Erlass die Restschuld auf 0,00 € bringt.
    """
    return vereinbarung_am(ereignisse, stichtag, tilgende_erlasse(ergebnis))


def vereinbarung_am(
    ereignisse: Sequence[Ereignis], stichtag: date, tilgende: frozenset[date]
) -> Ereignis | None:
    """Wie ``vereinbarter_vergleich``, mit den Tagen der tilgenden Erlasse statt der Berechnung
    (Kap. 6, E-58); ``tilgende`` liefert ``tilgende_erlasse``."""
    return _vereinbarung(_bis(ereignisse, stichtag), tilgende)


def erlass_vorschlagen(
    ereignisse: Sequence[Ereignis],
    zahlungen: Sequence[Zahlung],
    stichtag: date,
    ergebnis: Ergebnis,
) -> Ereignis | None:
    """Die Vereinbarung, deren Vergleichsbetrag bezahlt ist, solange noch etwas offen ist; dann
    schlägt das Programm vor, den Rest zu erlassen (Kap. 6, E-58). Sonst ``None``.

    Gezählt werden die Zahlungen ab dem Tag der Vereinbarung bis zum ``stichtag``; ``zahlungen``
    sind die nicht stornierten der Akte. Ein Erlass ist keine Zahlung und zählt nicht. Erfasst
    wird der Erlass nur, wenn der Nutzer ihn ausdrücklich erfasst.
    """
    vereinbart = vereinbarter_vergleich(ereignisse, stichtag, ergebnis)
    if vereinbart is None or vereinbart.datum is None or vereinbart.betrag is None:
        return None
    if ergebnis.gesamt <= 0:
        return None
    gezahlt = sum(
        (z.betrag for z in zahlungen if vereinbart.datum <= z.datum <= stichtag), Decimal(0)
    )
    return vereinbart if gezahlt >= vereinbart.betrag else None


def _offenes_angebot(erfasst: Sequence[Ereignis], stichtag: date) -> Ereignis | None:
    letztes = next((e for e in reversed(erfasst) if e.typ in VERGLEICHSEREIGNISSE), None)
    if letztes is None or letztes.typ is not Ereignistyp.VERGLEICH_ANGEBOTEN:
        return None
    if letztes.gueltig_bis is not None and stichtag > letztes.gueltig_bis:
        return None
    return letztes


def _vereinbarung(
    erfasst: Sequence[Ereignis], tilgende_erlasse: frozenset[date]
) -> Ereignis | None:
    letztes = next(
        (
            e
            for e in reversed(erfasst)
            if e.typ in (Ereignistyp.VERGLEICH_VEREINBART, Ereignistyp.VERGLEICH_GESCHEITERT)
            or (e.typ is Ereignistyp.ERLASS and e.datum in tilgende_erlasse)
        ),
        None,
    )
    if letztes is None or letztes.typ is not Ereignistyp.VERGLEICH_VEREINBART:
        return None
    return letztes


def ruht_am(ereignisse: Sequence[Ereignis], stichtag: date) -> bool:
    """Ruht die Akte am ``stichtag``? Maßgeblich ist das letzte von ``akte_ruht`` und
    ``akte_wieder_aufgenommen`` bis zum Stichtag (Kap. 6, E-57).

    Das Merkmal ``ruhend`` hängt nur an den Ereignissen; Listen brauchen es auch dort, wo die
    Berechnung fehlt.
    """
    return _ruht(_bis(ereignisse, stichtag))


def _ruht(erfasst: Sequence[Ereignis]) -> bool:
    return _zuletzt(erfasst, Ereignistyp.AKTE_RUHT, Ereignistyp.AKTE_WIEDER_AUFGENOMMEN)


def _bis(ereignisse: Sequence[Ereignis], stichtag: date) -> list[Ereignis]:
    """Ereignisse mit Datum bis zum ``stichtag``, nach Datum; an einem Tag bleibt die
    Reihenfolge der Akte."""
    return sorted(
        (e for e in ereignisse if e.datum is not None and e.datum <= stichtag),
        key=lambda e: e.datum or date.min,
    )


def laufendes_bestreiten(ereignisse: Sequence[Ereignis], stichtag: date) -> Ereignis | None:
    """Das ``forderung_bestritten``, das am ``stichtag`` das Merkmal ``bestritten`` setzt; sonst
    ``None`` (Kap. 6). Die Oberfläche zeigt seinen Umfang und Betrag am Merkmal (E-57).

    ``ereignisse`` steht in der Reihenfolge der Akte; maßgeblich ist das letzte von
    ``forderung_bestritten`` und ``bestreiten_beendet`` bis zum Stichtag.
    """
    letztes = next(
        (
            e
            for e in reversed(_bis(ereignisse, stichtag))
            if e.typ in (Ereignistyp.FORDERUNG_BESTRITTEN, Ereignistyp.BESTREITEN_BEENDET)
        ),
        None,
    )
    if letztes is None or letztes.typ is not Ereignistyp.FORDERUNG_BESTRITTEN:
        return None
    return letztes


def _zuletzt(erfasst: Sequence[Ereignis], beginn: Ereignistyp, ende: Ereignistyp) -> bool:
    """Ist das letzte Ereignis der beiden Typen ``beginn``?"""
    letztes = next((e for e in reversed(erfasst) if e.typ in (beginn, ende)), None)
    return letztes is not None and letztes.typ is beginn


def _eintragung(erfasst: Sequence[Ereignis], tag: date) -> Ereignis | None:
    """Eintragungsanordnung, die am ``tag`` im Schuldnerverzeichnis steht.

    Die Eintragung endet mit dem Ereignis ``loeschung_schuldnerverzeichnis`` oder von Amts wegen
    nach Ablauf von drei Jahren seit dem Tag der Eintragungsanordnung (§ 882e Abs. 1 ZPO).
    """
    for e in reversed(erfasst):
        if e.datum is None or e.datum > tag:
            continue
        if e.typ is Ereignistyp.LOESCHUNG_SCHULDNERVERZEICHNIS:
            return None
        if e.typ is Ereignistyp.EINTRAGUNGSANORDNUNG:
            return e if tag <= _loeschfrist(e.datum) else None
    return None


def _loeschfrist(anordnung: date) -> date:
    """Letzter Tag der Eintragung nach § 882e Abs. 1 ZPO."""
    return fristende(anordnung, Dauer(3, Einheit.JAHRE), Fristart.INFORMATION)


def _aufgaben(
    erfasst: Sequence[Ereignis], ausgeglichen_am: date, grundstatus: Status, stichtag: date
) -> tuple[Aufgabe, ...]:
    """Nachwirkungs-Aufgaben bei Ausgleich (Kap. 6).

    - Quittung anfordern (§ 368 BGB).
    - Titel herausverlangen (§ 371 BGB analog; § 757 Abs. 1 ZPO), nur bei Titel.
    - Vorzeitige Löschung im Schuldnerverzeichnis beantragen (§ 882e Abs. 3 Nr. 1 ZPO), nur wenn
      am Tag des Ausgleichs eingetragen.
    - Erledigungsmeldung bei Auskunfteien prüfen (Art. 15 DSGVO), frühestens vier Wochen nach
      Ausgleich.
    - Löschdatum der Auskunftei überwachen: Information ohne Datum, solange die Löschfristen der
      Auskunfteien zurückgestellt sind (Kap. 5.4).

    Erledigt ist eine Aufgabe durch ihr Ereignis am Tag des Ausgleichs oder danach.
    """

    def erledigt(typ: Ereignistyp) -> date | None:
        return next(
            (e.datum for e in erfasst if e.typ is typ and e.datum and e.datum >= ausgeglichen_am),
            None,
        )

    aufgaben = [
        Aufgabe(
            Aufgabentyp.QUITTUNG_ANFORDERN,
            ausgeglichen_am,
            erledigt(_ERLEDIGT_DURCH[Aufgabentyp.QUITTUNG_ANFORDERN]),
        )
    ]
    if grundstatus is Status.TITULIERT:
        aufgaben.append(
            Aufgabe(
                Aufgabentyp.TITEL_HERAUSVERLANGEN,
                ausgeglichen_am,
                erledigt(_ERLEDIGT_DURCH[Aufgabentyp.TITEL_HERAUSVERLANGEN]),
            )
        )
    eintragung = _eintragung(erfasst, ausgeglichen_am)
    if eintragung is not None and eintragung.datum is not None:
        geloescht = [erledigt(Ereignistyp.LOESCHUNG_SCHULDNERVERZEICHNIS)]
        von_amts_wegen = _loeschfrist(eintragung.datum) + EIN_TAG
        if von_amts_wegen <= stichtag:
            geloescht.append(von_amts_wegen)
        aufgaben.append(
            Aufgabe(
                Aufgabentyp.VORZEITIGE_LOESCHUNG,
                ausgeglichen_am,
                min((t for t in geloescht if t is not None), default=None),
            )
        )
    aufgaben.append(
        Aufgabe(
            Aufgabentyp.AUSKUNFTEI_PRUEFEN,
            fristende(ausgeglichen_am, Dauer(4, Einheit.WOCHEN), Fristart.INFORMATION),
            erledigt(_ERLEDIGT_DURCH[Aufgabentyp.AUSKUNFTEI_PRUEFEN]),
        )
    )
    aufgaben.append(Aufgabe(Aufgabentyp.AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN, None))
    return tuple(aufgaben)


def _darf_schliessen(aufgaben: Sequence[Aufgabe], tag: date) -> bool:
    """Alle Aufgaben, die keine Information sind, am ``tag`` erledigt."""
    return all(
        a.information or (a.erledigt_am is not None and a.erledigt_am <= tag) for a in aufgaben
    )


def _vollstreckung_nach_ausgleich(
    erfasst: Sequence[Ereignis], ausgeglichen_am: date, merkmale: frozenset[Merkmal]
) -> bool:
    """Vollstreckt der Gläubiger trotz Erfüllung weiter (Kap. 6, Eskalation)?"""
    if Merkmal.VOLLSTRECKUNG_AKTIV in merkmale:
        return True
    return any(e.typ in _VOLLSTRECKUNG and e.datum and e.datum > ausgeglichen_am for e in erfasst)
