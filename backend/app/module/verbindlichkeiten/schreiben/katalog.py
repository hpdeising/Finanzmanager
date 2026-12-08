# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die Schreiben V-01 bis V-06 (Fachkonzept Kap. 9).

Jedes Schreiben hat eine Word-Vorlage unter ``vorlagen/verbindlichkeiten/``, eine Art von
Empfänger und eigene Felder, die der Nutzer je Schreiben ausfüllt. Die Rechtsgrundlage steht
so im Text, wie sie in Kap. 9 genannt ist; andere Normen nennt kein Schreiben.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.kern.dokumente import REGISTER, Vorlage

V06_HINWEIS: Final = (
    "Dieses Schreiben ist ein Entwurf. Ob eine Forderung verjährt ist, hängt von Umständen ab, "
    "die das Programm nur so weit kennt, wie Sie sie erfasst haben, zum Beispiel Zahlungen, "
    "Anerkenntnisse, Verhandlungen oder Vollstreckungsmaßnahmen. Das Programm ersetzt keine "
    "Rechtsberatung. Lassen Sie den Entwurf vor dem Versand prüfen: von einer "
    "Schuldnerberatungsstelle – Verbraucherzentralen, Wohlfahrtsverbände und viele Städte und "
    "Kreise beraten in der Regel kostenlos – oder von einer Rechtsanwältin oder einem "
    "Rechtsanwalt; bei geringem Einkommen können Sie beim Amtsgericht Beratungshilfe beantragen."
)
"""Hinweis zu V-06 im Wortlaut der Entscheidung vom 06.12.2026: Deckblatt und Bestätigung."""


class Empfaengerart(StrEnum):
    GLAEUBIGER = "glaeubiger"
    VOLLSTRECKUNGSGERICHT = "vollstreckungsgericht"
    AUSKUNFTEI = "auskunftei"


class Feldtyp(StrEnum):
    TEXT = "text"
    MEHRZEILIG = "mehrzeilig"
    DATUM = "datum"
    BETRAG = "betrag"
    JA_NEIN = "ja_nein"


@dataclass(frozen=True, slots=True)
class Feld:
    """Eine Angabe, die der Nutzer je Schreiben macht; ``name`` ist der Platzhalter."""

    name: str
    beschriftung: str
    typ: Feldtyp
    pflicht: bool = False


@dataclass(frozen=True, slots=True)
class Schreibenart:
    """Ein Schreiben aus Kap. 9.

    ``bestaetigung`` ist der Text, den der Nutzer vor dem Erzeugen ausdrücklich bestätigt;
    ``mindestens_eins`` nennt Ja-Nein-Felder, von denen mindestens eines gesetzt sein muss.
    """

    nummer: str
    titel: str
    empfaenger: Empfaengerart
    grundlage: str | None
    felder: tuple[Feld, ...] = ()
    bestaetigung: str | None = None
    mindestens_eins: tuple[str, ...] = ()

    @property
    def vorlage(self) -> Vorlage:
        return REGISTER.vorlage(f"verbindlichkeiten.{self.nummer.lower().replace('-', '')}")


SCHREIBEN: Final = (
    Schreibenart("V-01", "Anforderung einer Forderungsaufstellung", Empfaengerart.GLAEUBIGER, None),
    Schreibenart(
        "V-02",
        "Ratenzahlungsangebot mit Tilgungsbestimmung",
        Empfaengerart.GLAEUBIGER,
        "§ 366 Abs. 1 BGB",
        felder=(
            Feld("rate", "Monatliche Rate", Feldtyp.BETRAG, pflicht=True),
            Feld("beginn", "Erste Rate am", Feldtyp.DATUM, pflicht=True),
        ),
    ),
    Schreibenart(
        "V-03",
        "Anforderung von Quittung und Herausgabe des Titels",
        Empfaengerart.GLAEUBIGER,
        "§§ 368, 371 BGB analog",
        felder=(
            Feld("ausgleich_am", "Vollständig beglichen am", Feldtyp.DATUM, pflicht=True),
            Feld("titel", "Vollstreckungstitel (Art, Gericht, Datum, Aktenzeichen)", Feldtyp.TEXT),
        ),
    ),
    Schreibenart(
        "V-04",
        "Antrag auf vorzeitige Löschung aus dem Schuldnerverzeichnis",
        Empfaengerart.VOLLSTRECKUNGSGERICHT,
        "§ 882e Abs. 3 Nr. 1 ZPO",
        felder=(
            Feld(
                "dr_aktenzeichen",
                "DR-Aktenzeichen des Gerichtsvollziehers",
                Feldtyp.TEXT,
                pflicht=True,
            ),
            Feld("gerichtsvollzieher", "Gerichtsvollzieher", Feldtyp.TEXT, pflicht=True),
            Feld(
                "eintragungsanordnung_am",
                "Datum der Eintragungsanordnung",
                Feldtyp.DATUM,
                pflicht=True,
            ),
            Feld("glaeubiger", "Gläubiger", Feldtyp.TEXT, pflicht=True),
            # Freiwillig; hilft dem Gericht bei der Zuordnung (Vorgabe vom 08.12.2026).
            Feld("geburtsdatum", "Geburtsdatum", Feldtyp.DATUM),
            Feld("nachweis_quittung", "Quittung des Gläubigers liegt bei", Feldtyp.JA_NEIN),
            Feld(
                "nachweis_titel",
                "Kopie des zurückgegebenen Vollstreckungstitels liegt bei",
                Feldtyp.JA_NEIN,
            ),
        ),
        mindestens_eins=("nachweis_quittung", "nachweis_titel"),
    ),
    Schreibenart(
        "V-05",
        "Antrag auf Datenkopie",
        Empfaengerart.AUSKUNFTEI,
        "Art. 15 DSGVO",
        felder=(
            Feld("geburtsdatum", "Geburtsdatum", Feldtyp.DATUM),
            Feld("fruehere_anschrift", "Frühere Anschrift", Feldtyp.TEXT),
        ),
    ),
    Schreibenart(
        "V-06",
        "Erhebung der Einrede der Verjährung",
        Empfaengerart.GLAEUBIGER,
        "§ 214 Abs. 1 BGB",
        bestaetigung=V06_HINWEIS,
    ),
)

for _art in SCHREIBEN:
    _name = _art.nummer.lower().replace("-", "")
    REGISTER.melde_an(
        Vorlage(f"verbindlichkeiten.{_name}", _art.titel, f"verbindlichkeiten/{_art.nummer}.docx")
    )


def schreibenart(nummer: str) -> Schreibenart:
    """Schreiben zur Nummer, z. B. ``V-01``.

    Raises:
        LookupError: bei einer unbekannten Nummer.
    """
    for art in SCHREIBEN:
        if art.nummer == nummer:
            return art
    msg = f"Kein Schreiben {nummer}."
    raise LookupError(msg)
