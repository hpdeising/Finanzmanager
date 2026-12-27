# SPDX-License-Identifier: AGPL-3.0-or-later
"""Excel-Dateien für Tests, Zelle für Zelle beschrieben (Fachkonzept Kap. 8, 12; E-79).

Die Tests schreiben den Rohwert selbst, damit er genau so in der Datei steht wie bei Excel.
"""

import csv
import io
import zipfile
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from xml.sax.saxutils import escape, quoteattr

ALT = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""Anfang einer Datei .xls und einer Datei mit Passwort."""
MIT_PASSWORT = ALT + b"\x00" * 500 + "EncryptedPackage".encode("utf-16-le") + b"\x00" * 500

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYP = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_KOPF = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


@dataclass(frozen=True, slots=True)
class Roh:
    """Zelle mit Zahl oder Datum: Rohwert und Zahlenformat."""

    wert: str
    format: str = "General"
    typ: str | None = None
    formel: str | None = None


type Zelle = str | Roh | None
type Zeile = Sequence[Zelle]


@dataclass(frozen=True, slots=True)
class Blatt:
    zeilen: Sequence[Zeile]
    name: str = "Tabelle1"
    zustand: str | None = None
    nummern: Sequence[int] | None = None
    """Nummern der Zeilen, wenn sie nicht lückenlos sind."""


@dataclass(slots=True)
class _Stile:
    formate: list[str] = field(default_factory=lambda: ["General"])

    def nummer(self, code: str) -> int:
        if code not in self.formate:
            self.formate.append(code)
        return self.formate.index(code)


def spaltenname(nummer: int) -> str:
    name = ""
    while nummer:
        nummer, rest = divmod(nummer - 1, 26)
        name = chr(65 + rest) + name
    return name


def _zelle(ort: str, zelle: Zelle, texte: dict[str, int], stile: _Stile) -> str:
    if zelle is None:
        return ""
    if isinstance(zelle, str):
        return f'<c r="{ort}" t="s"><v>{texte.setdefault(zelle, len(texte))}</v></c>'
    typ = "" if zelle.typ is None else f' t="{zelle.typ}"'
    formel = "" if zelle.formel is None else f"<f>{escape(zelle.formel)}</f>"
    if zelle.typ == "inlineStr":
        inhalt = f"<is><t>{escape(zelle.wert)}</t></is>"
    else:
        inhalt = f"{formel}<v>{escape(zelle.wert)}</v>"
    return f'<c r="{ort}" s="{stile.nummer(zelle.format)}"{typ}>{inhalt}</c>'


def _blatt(blatt: Blatt, texte: dict[str, int], stile: _Stile) -> str:
    nummern = blatt.nummern or range(1, len(blatt.zeilen) + 1)
    zeilen = "".join(
        f'<row r="{n}">'
        + "".join(
            _zelle(f"{spaltenname(s)}{n}", zelle, texte, stile) for s, zelle in enumerate(zeile, 1)
        )
        + "</row>"
        for n, zeile in zip(nummern, blatt.zeilen, strict=True)
    )
    return f'{_KOPF}<worksheet xmlns="{_NS}"><sheetData>{zeilen}</sheetData></worksheet>'


def teile_der_mappe(*blaetter: Blatt, ab_1904: bool = False) -> dict[str, str]:
    """Die Dateien im Archiv, nach Namen."""
    texte: dict[str, int] = {}
    stile = _Stile()
    inhalte = [_blatt(b, texte, stile) for b in blaetter]
    liste = "".join(
        f'<sheet name={quoteattr(b.name)} sheetId="{n}" r:id="rId{n}"'
        + ("" if b.zustand is None else f' state="{b.zustand}"')
        + "/>"
        for n, b in enumerate(blaetter, 1)
    )
    beziehungen = "".join(
        f'<Relationship Id="rId{n}" Type="{_REL}/worksheet" Target="worksheets/sheet{n}.xml"/>'
        for n in range(1, len(blaetter) + 1)
    )
    ende = len(blaetter)
    formate = "".join(
        f'<numFmt numFmtId="{164 + n}" formatCode={quoteattr(code)}/>'
        for n, code in enumerate(stile.formate)
    )
    xf = "".join(f'<xf numFmtId="{164 + n}"/>' for n in range(len(stile.formate)))
    eintraege = "".join(f'<si><t xml:space="preserve">{escape(t)}</t></si>' for t in texte)
    pakete = "http://schemas.openxmlformats.org/package/2006"
    return {
        "[Content_Types].xml": (
            f'{_KOPF}<Types xmlns="{pakete}/content-types">'
            f'<Override PartName="/xl/workbook.xml" ContentType="{_TYP}.sheet.main+xml"/></Types>'
        ),
        "_rels/.rels": (
            f'{_KOPF}<Relationships xmlns="{pakete}/relationships">'
            f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            f'{_KOPF}<workbook xmlns="{_NS}" xmlns:r="{_REL}">'
            f"<workbookPr{' date1904=' + chr(34) + '1' + chr(34) if ab_1904 else ''}/>"
            f"<sheets>{liste}</sheets></workbook>"
        ),
        "xl/_rels/workbook.xml.rels": (
            f'{_KOPF}<Relationships xmlns="{pakete}/relationships">{beziehungen}'
            f'<Relationship Id="rId{ende + 1}" Type="{_REL}/sharedStrings"'
            ' Target="sharedStrings.xml"/>'
            f'<Relationship Id="rId{ende + 2}" Type="{_REL}/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/sharedStrings.xml": f'{_KOPF}<sst xmlns="{_NS}">{eintraege}</sst>',
        "xl/styles.xml": (
            f'{_KOPF}<styleSheet xmlns="{_NS}"><numFmts>{formate}</numFmts>'
            f'<cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs>{xf}</cellXfs></styleSheet>'
        ),
        **{f"xl/worksheets/sheet{n}.xml": inhalt for n, inhalt in enumerate(inhalte, 1)},
    }


def packe(teile: Mapping[str, str | bytes]) -> bytes:
    ziel = io.BytesIO()
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as archiv:
        for name, inhalt in teile.items():
            archiv.writestr(name, inhalt)
    return ziel.getvalue()


def mappe(*blaetter: Blatt, ab_1904: bool = False) -> bytes:
    return packe(teile_der_mappe(*blaetter, ab_1904=ab_1904))


def tabelle(*zeilen: Zeile) -> bytes:
    """Datei mit einem Blatt."""
    return mappe(Blatt(zeilen))


def falsch_gelesen(text: str, zeichensatz: str = "cp1252") -> str:
    """UTF-8 mit dem falschen Zeichensatz gelesen; Bytes ohne Zeichen bleiben Steuerzeichen."""
    return "".join(
        z if (z := bytes([b]).decode(zeichensatz, "ignore")) else chr(b) for b in text.encode()
    )


# --- Eine CSV-Datei, wie Excel sie nach dem Öffnen speichert ------------------------------------


def nicht_aufgeteilt(daten: bytes, *, trennzeichen: str = ";") -> bytes:
    """Alles steht in Spalte A; nur am Trennzeichen von Excel ist geteilt."""
    return tabelle(*(zeile.split(trennzeichen) for zeile in daten.decode().splitlines()))


def aufgeteilt(
    daten: bytes, *, trennzeichen: str = ",", wandle: Callable[[str, str], Zelle] | None = None
) -> bytes:
    """Jedes Feld in seiner Zelle; ``wandle`` bekommt Überschrift und Text und sagt, was Excel
    daraus macht."""
    kopf, *zeilen = csv.reader(io.StringIO(daten.decode()), delimiter=trennzeichen)
    return tabelle(
        kopf,
        *(
            [
                (wandle(spalte, text) if wandle else text) if text else None
                for spalte, text in zip(kopf, zeile, strict=True)
            ]
            for zeile in zeilen
            if zeile
        ),
    )


def tageszahl(zeitpunkt: datetime) -> str:
    """Rohwert, unter dem Excel einen Zeitpunkt speichert."""
    abstand = zeitpunkt - datetime(1899, 12, 30)  # noqa: DTZ001 - Excel kennt keine Zeitzone.
    return repr(abstand.days + abstand.seconds / 86_400)


def englisches_excel(
    zahlen: Collection[str], tage: Mapping[str, str] = MappingProxyType({})
) -> Callable[[str, str], Zelle]:
    """Was Excel mit Dezimalpunkt aus Zahlen und Tagen macht; ``tage`` nennt je Überschrift die
    Schreibweise."""

    def wandle(spalte: str, text: str) -> Zelle:
        if spalte in zahlen:
            return Roh(repr(float(text)))
        if spalte in tage:
            return Roh(tageszahl(datetime.strptime(text, tage[spalte])), "m/d/yy h:mm")  # noqa: DTZ007
        return text

    return wandle
