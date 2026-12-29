# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine Tabelle aus CSV oder Excel lesen (Fachkonzept Kap. 8, E-79).

Wer die Tabelle nutzt, merkt vom Format der Datei nichts: Er fragt je Zeile nach dem Text, der Zahl
oder dem Datum einer Spalte und bekommt den Text, der in der CSV stand. Lässt er sich aus einer
Zelle nicht eindeutig wiederherstellen, ist das ein Fehler. Meldungen nennen Zeile und Spalte, nie
den Wert.
"""

import csv
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Final

from app.kern.geld import aus_gleitkomma
from app.kern.import_.excel import Blatt, Mappe, Zellart, Zelle, ist_excel, lies_mappe
from app.kern.import_.umsatz import ImportUngueltigError

_BOM: Final = "\ufeff"
_NEU_LADEN: Final = "Lade die Datei neu herunter und wähle sie, ohne sie vorher zu öffnen."
_SEKUNDEN_JE_TAG: Final = 86_400
_TOLERANZ: Final = Decimal("0.001")
"""So genau, in Sekunden, speichert Excel einen Zeitpunkt mindestens."""
_AB_1900: Final = datetime(1899, 12, 30)  # noqa: DTZ001 - Excel kennt keine Zeitzone.
_AB_1904: Final = datetime(1904, 1, 1)  # noqa: DTZ001
_MAERZ_1900: Final = 61
"""Vorher zählt Excel einen 29. Februar 1900 mit, den es nicht gab."""
_LETZTER_TAG: Final = 2_957_003
"""Der 31. Dezember 9999, ab 1904 gezählt; später endet der Kalender von Python."""


class KodierungError(ImportUngueltigError):
    """Die Datei passt nicht zur gewählten Kodierung."""


@dataclass(frozen=True, slots=True)
class Importdatei:
    """Hochgeladene Datei, nur im Speicher; eine Excel-Datei ist schon gelesen."""

    daten: bytes = field(repr=False)
    mappe: Mappe | None = field(default=None, repr=False)
    """Nur bei Excel."""
    blatt: int | None = None
    """Nummer des Blatts, das die Person gewählt hat."""


type Dateiinhalt = bytes | Importdatei


def oeffne(daten: Dateiinhalt, blatt: int | None = None) -> Importdatei:
    """Raises:
    ImportUngueltigError: bei einer Excel-Datei, die sich nicht lesen lässt oder das Blatt nicht
        hat.
    """
    if isinstance(daten, Importdatei):
        return daten
    if not ist_excel(daten):
        return Importdatei(daten)
    mappe = lies_mappe(daten)
    if blatt is not None and all(b.nummer != blatt for b in mappe.blaetter):
        msg = "Das gewählte Blatt gibt es in der Datei nicht. Wähle ein anderes."
        raise ImportUngueltigError(msg)
    return Importdatei(daten, mappe, blatt)


def lies_blaetter(datei: Importdatei) -> tuple[Blatt, ...]:
    """Blätter, unter denen die Person wählen kann; bei CSV keine."""
    return () if datei.mappe is None else datei.mappe.blaetter


# --- Zeile --------------------------------------------------------------------------------------


def _fehler(spalte: str, was: str) -> ImportUngueltigError:
    return ImportUngueltigError(f"Spalte „{spalte}“: {was}")


def _umgewandelt(spalte: str) -> ImportUngueltigError:
    return _fehler(
        spalte,
        f"Excel hat den Inhalt umgewandelt; was vorher dastand, ist nicht eindeutig. {_NEU_LADEN}",
    )


@dataclass(frozen=True, slots=True)
class Tabellenzeile:
    """Eine Zeile unter den Überschriften. Eine fehlende Spalte ist leer."""

    nummer: int
    """Nummer der Zeile in der Datei."""
    felder: Mapping[str, str | Zelle] = field(repr=False)
    ueberzaehlig: bool = False
    """Ob die Zeile mehr Spalten hat als die Überschriften."""
    fehler: str | None = None
    """Warum sich die ganze Zeile nicht lesen lässt."""
    ab_1904: bool = False
    andere_schreibweise: bool = False
    """Ob Excel Zahlen anders liest, als die Datei sie schreibt; aus „1.500“ wird dann 1,5."""

    def _feld(self, spalte: str) -> str | Zelle:
        if self.fehler is not None:
            raise ImportUngueltigError(self.fehler)
        feld = self.felder.get(spalte, "")
        if isinstance(feld, str):
            return feld.strip()
        if feld.art is Zellart.FORMEL:
            raise _fehler(
                spalte, f"Hier steht eine Formel; das Programm rechnet sie nicht aus. {_NEU_LADEN}"
            )
        return feld

    def text(self, spalte: str) -> str:
        """Raises:
        ImportUngueltigError: wenn die Zelle keinen Text enthält.
        """
        feld = self._feld(spalte)
        if isinstance(feld, str):
            return feld
        raise _umgewandelt(spalte)

    def zahl(self, spalte: str, *, stellen: int, dezimaltrennzeichen: str = ".") -> str:
        """Zahl als Text; ``stellen`` nennt die möglichen Nachkommastellen (E-79).

        Raises:
            ImportUngueltigError: wenn der ursprüngliche Wert einer Zelle nicht eindeutig ist.
        """
        feld = self._feld(spalte)
        if isinstance(feld, str):
            return feld
        if feld.art is not Zellart.ZAHL:
            raise _umgewandelt(spalte)
        try:
            wert = aus_gleitkomma(feld.wert, stellen)
        except ValueError:
            raise _umgewandelt(spalte) from None
        if self.andere_schreibweise and wert and (abs(wert) < 1_000 or wert != int(wert)):
            raise _umgewandelt(spalte)
        return format(wert, "f").replace(".", dezimaltrennzeichen)

    def datum(self, spalte: str, schreibweise: str) -> str:
        """Datum oder Zeitpunkt als Text in der ``schreibweise`` von ``strftime`` (E-79).

        Raises:
            ImportUngueltigError: wenn der ursprüngliche Wert einer Zelle nicht eindeutig ist.
        """
        feld = self._feld(spalte)
        if isinstance(feld, str):
            return feld
        text = _datumstext(feld, schreibweise, ab_1904=self.ab_1904)
        if text is None:
            raise _umgewandelt(spalte)
        return text

    def umgewandelt(self, spalte: str) -> bool:
        """Ob Excel den Text der CSV in eine Zahl oder ein Datum umgewandelt hat."""
        return isinstance(self.felder.get(spalte), Zelle)

    @property
    def leer(self) -> bool:
        return self.fehler is None and not any(
            isinstance(f, Zelle) or f.strip() for f in self.felder.values()
        )


def _zeitpunkt(zelle: Zelle, *, ab_1904: bool) -> datetime | None:
    """Excel zählt Tage; die Uhrzeit ist der Bruchteil. Vor März 1900 zählt es falsch."""
    if zelle.art is not Zellart.DATUM:
        return None
    try:
        tage = Decimal(zelle.wert)
    except InvalidOperation:
        return None
    if not (0 if ab_1904 else _MAERZ_1900) <= tage < _LETZTER_TAG:
        return None
    ganze = int(tage)
    genau = (tage - ganze) * _SEKUNDEN_JE_TAG
    sekunden = int(genau + Decimal("0.5"))
    if abs(genau - sekunden) > _TOLERANZ:
        return None
    return (_AB_1904 if ab_1904 else _AB_1900) + timedelta(ganze, sekunden)


def _datumstext(zelle: Zelle, schreibweise: str, *, ab_1904: bool) -> str | None:
    """Wie das Datum in der CSV stand; ``None``, wenn das nicht eindeutig ist."""
    zeitpunkt = _zeitpunkt(zelle, ab_1904=ab_1904)
    if zeitpunkt is None:
        return None
    if not schreibweise.startswith("%Y") and "." not in schreibweise:
        # 04/03/2025 kann der 4. März oder der 3. April gewesen sein.
        vertauschbar = zeitpunkt.day <= 12 and zeitpunkt.day != zeitpunkt.month
        if vertauschbar or "%Y" not in schreibweise:
            return None
    try:
        text = zeitpunkt.strftime(schreibweise)
        zurueck = datetime.strptime(text, schreibweise)  # noqa: DTZ007
        # Ginge etwa eine Uhrzeit verloren, stand etwas anderes in der CSV.
        return text if zurueck.replace(year=zeitpunkt.year) == zeitpunkt else None
    except ValueError:
        return None


# --- Lesen --------------------------------------------------------------------------------------


def lies_tabelle(
    daten: Dateiinhalt,
    *,
    kodierung: str,
    trennzeichen: str,
    kopfzeilen_ueberspringen: int = 0,
    erwartet: Sequence[str] = (),
    bereite_vor: Callable[[str], str] | None = None,
) -> tuple[tuple[str, ...], list[Tabellenzeile]]:
    """Überschriften und Zeilen; leere Zeilen fallen weg.

    Bei Excel zählt das Blatt, dessen Überschriften alle ``erwartet`` enthalten. ``bereite_vor``
    ändert den Text einer Zeile, bevor er an den Trennzeichen geteilt wird; bei Excel nur, wenn die
    ganze Zeile in Spalte A steht.

    Raises:
        KodierungError: wenn die Kodierung nicht passt.
        ImportUngueltigError: wenn die Datei beschädigt ist oder die Person ein Blatt wählen muss.
    """
    datei = oeffne(daten)
    if datei.mappe is None:
        try:
            text = datei.daten.decode(kodierung)
        except (UnicodeDecodeError, LookupError) as fehler:
            msg = f"Die Datei passt nicht zur Kodierung des Profils ({kodierung})."
            raise KodierungError(msg) from fehler
        zeilen = text.removeprefix(_BOM).splitlines()[kopfzeilen_ueberspringen:]
        zeilen = _vorbereitet(zeilen, bereite_vor)
        return _aus_text(zeilen, trennzeichen, davor=kopfzeilen_ueberspringen)

    def passt(blatt: Blatt) -> bool:
        kopf = _kopf(blatt, trennzeichen, kopfzeilen_ueberspringen)
        return set(erwartet) <= set(kopf)

    blatt = _waehle(datei, passt)
    if not blatt.zeichen_eindeutig:
        msg = f"Umlaute und Sonderzeichen sind in der Excel-Datei zum Teil verfälscht. {_NEU_LADEN}"
        raise ImportUngueltigError(msg)
    beginn, kopfzellen = _kopfzeile(blatt, kopfzeilen_ueberspringen)
    if _nicht_aufgeteilt(kopfzellen, trennzeichen) is not None:
        return _setze_zusammen(blatt, trennzeichen, beginn, bereite_vor)
    return _aus_blatt(blatt, beginn, kopfzellen, ab_1904=datei.mappe.ab_1904)


def _vorbereitet(zeilen: list[str], bereite_vor: Callable[[str], str] | None) -> list[str]:
    return zeilen if bereite_vor is None else [bereite_vor(z) for z in zeilen]


def pruefe_schreibweise(
    zeilen: Sequence[Tabellenzeile], spalten: Collection[str | None], dezimaltrennzeichen: str
) -> list[Tabellenzeile]:
    """Kennzeichnet die Zeilen, wenn Excel die Zahlen in ``spalten`` anders liest, als die Datei sie
    schreibt (E-79). Dann blieb eine Zahl mit deren Dezimaltrennzeichen als Text stehen."""
    zahl = re.compile(rf"[+-]?[0-9.,]*{re.escape(dezimaltrennzeichen)}[0-9]+")
    felder = [z.felder.get(s, "") for z in zeilen for s in spalten if s is not None]
    anders = any(isinstance(f, Zelle) for f in felder) and any(
        isinstance(f, str) and zahl.fullmatch(f.strip()) for f in felder
    )
    return [replace(z, andere_schreibweise=anders) for z in zeilen] if anders else list(zeilen)


def ueberschriften(daten: Dateiinhalt, trennzeichen: str = ",") -> list[list[str]]:
    """Die erste Zeile, bei Excel die jedes Blatts, das infrage kommt. CSV muss in UTF-8
    vorliegen, sonst ist die Liste leer."""
    datei = oeffne(daten)
    if datei.mappe is not None:
        zeilen = [
            _kopf(b, trennzeichen, 0)
            for b in datei.mappe.blaetter
            if datei.blatt in (None, b.nummer)
        ]
    else:
        try:
            erste = datei.daten.split(b"\n", 1)[0].decode("utf-8-sig")
        except UnicodeDecodeError:
            return []
        zeilen = [_teile(erste, trennzeichen)]
    return [[s.strip() for s in zeile] for zeile in zeilen]


def hat_ueberschriften(daten: Dateiinhalt, kopf: Sequence[str], trennzeichen: str = ",") -> bool:
    """Ob die erste Zeile genau diese Überschriften nennt, in beliebiger Reihenfolge; bei Excel, ob
    es ein solches Blatt gibt. CSV muss in UTF-8 vorliegen."""
    return any(nennt_genau(zeile, kopf) for zeile in ueberschriften(daten, trennzeichen))


def nennt_genau(gefunden: Sequence[str], kopf: Sequence[str]) -> bool:
    return sorted(s.strip() for s in gefunden) == sorted(kopf)


def _teile(zeile: str, trennzeichen: str) -> list[str]:
    try:
        return [s for z in csv.reader([zeile.strip()], delimiter=trennzeichen) for s in z]
    except csv.Error:
        return []


def _aus_text(
    zeilen: Sequence[str],
    trennzeichen: str,
    *,
    davor: int,
    fehler: Mapping[int, str] | None = None,
) -> tuple[tuple[str, ...], list[Tabellenzeile]]:
    """``davor`` ist die Zahl der Zeilen vor den Überschriften, ``fehler`` nennt Zeilen, die nicht
    lesbar sind; sie stehen in ``zeilen`` leer."""
    leser = csv.DictReader((f"{z}\n" for z in zeilen), delimiter=trennzeichen)
    ergebnis = [Tabellenzeile(nummer, {}, fehler=grund) for nummer, grund in (fehler or {}).items()]
    try:
        spalten = tuple(leser.fieldnames or ())
        for zeile in leser:
            zu_viel = zeile.pop(None, None)  # pyright: ignore[reportArgumentType, reportCallIssue]
            gelesen = Tabellenzeile(
                davor + leser.line_num,
                {s: w or "" for s, w in zeile.items()},
                ueberzaehlig=zu_viel is not None,
            )
            if not gelesen.leer:
                ergebnis.append(gelesen)
    except csv.Error:
        msg = "Die Datei ist beschädigt. Lade sie neu herunter."
        raise ImportUngueltigError(msg) from None
    return spalten, sorted(ergebnis, key=lambda z: z.nummer)


# --- Excel --------------------------------------------------------------------------------------


def _waehle(datei: Importdatei, passt: Callable[[Blatt], bool]) -> Blatt:
    """Das gewählte Blatt, sonst das einzige, sonst das einzige mit passenden Überschriften."""
    blaetter = [b for b in lies_blaetter(datei) if datei.blatt in (None, b.nummer)]
    if len(blaetter) > 1:
        blaetter = [b for b in blaetter if passt(b)] or blaetter
    if len(blaetter) != 1:
        msg = "Die Excel-Datei hat mehrere Blätter. Wähle das Blatt mit den Umsätzen oder Kursen."
        raise ImportUngueltigError(msg)
    return blaetter[0]


def _kopfzeile(blatt: Blatt, ueberspringen: int) -> tuple[int, Mapping[int, Zelle]]:
    """Nummer und Zellen der ersten Zeile mit Inhalt."""
    leer: tuple[int, Mapping[int, Zelle]] = (0, {})
    return next(((n, z) for n, z in blatt.zeilen.items() if n > ueberspringen), leer)


def _nicht_aufgeteilt(zellen: Mapping[int, Zelle], trennzeichen: str) -> str | None:
    """Kopfzeile der CSV, wenn sie als ein Text in Spalte A steht."""
    if set(zellen) != {1} or zellen[1].art is not Zellart.TEXT:
        return None
    text = zellen[1].wert.removeprefix(_BOM)
    return text if trennzeichen in text else None


def _ueberschriften(zellen: Mapping[int, Zelle]) -> dict[int, str]:
    return {
        spalte: zelle.wert.removeprefix(_BOM)
        for spalte, zelle in zellen.items()
        if zelle.art is Zellart.TEXT
    }


def _kopf(blatt: Blatt, trennzeichen: str, ueberspringen: int) -> list[str]:
    _, zellen = _kopfzeile(blatt, ueberspringen)
    ganze = _nicht_aufgeteilt(zellen, trennzeichen)
    return list(_ueberschriften(zellen).values()) if ganze is None else _teile(ganze, trennzeichen)


def _aus_blatt(
    blatt: Blatt, beginn: int, kopfzellen: Mapping[int, Zelle], *, ab_1904: bool
) -> tuple[tuple[str, ...], list[Tabellenzeile]]:
    kopf = _ueberschriften(kopfzellen)
    letzte = max(kopfzellen, default=0)
    ergebnis = [
        Tabellenzeile(
            nummer,
            {
                kopf[s]: z.wert if z.art is Zellart.TEXT else z
                for s, z in zellen.items()
                if s in kopf
            },
            ueberzaehlig=max(zellen) > letzte,
            ab_1904=ab_1904,
        )
        for nummer, zellen in blatt.zeilen.items()
        if nummer > beginn
    ]
    return tuple(kopf.values()), [z for z in ergebnis if not z.leer]


def _setze_zusammen(
    blatt: Blatt, trennzeichen: str, beginn: int, bereite_vor: Callable[[str], str] | None
) -> tuple[tuple[str, ...], list[Tabellenzeile]]:
    """Texte Zeile für Zeile zur CSV zusammensetzen. Geteilt sein kann eine Zeile nur am
    Trennzeichen von Excel, das nicht das der Datei ist."""
    von_excel = {",": ";", ";": ","}.get(trennzeichen)
    zeilen = {n: z for n, z in blatt.zeilen.items() if n >= beginn}
    texte = [""] * (max(zeilen) - beginn + 1)
    fehler: dict[int, str] = {}
    for nummer, zellen in zeilen.items():
        teile = [zellen.get(s) for s in range(1, max(zellen) + 1)]
        lesbar = all(
            t is None or (t.art is Zellart.TEXT and "\n" not in t.wert and "\r" not in t.wert)
            for t in teile
        )
        if not lesbar or (len(teile) > 1 and von_excel is None):
            fehler[nummer] = (
                "Excel hat einen Teil der Zeile umgewandelt; was vorher dastand, ist nicht"
                f" eindeutig. {_NEU_LADEN}"
            )
            continue
        texte[nummer - beginn] = (von_excel or "").join("" if t is None else t.wert for t in teile)
    texte[0] = texte[0].removeprefix(_BOM)
    texte = _vorbereitet(texte, bereite_vor)
    return _aus_text(texte, trennzeichen, davor=beginn - 1, fehler=fehler)
