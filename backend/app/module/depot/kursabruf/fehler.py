# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehler beim Kursabruf, in eigenen Worten (Fachkonzept 11.1, E-73).

Texte des Anbieters gelangen weder in die Oberfläche noch in ein Protokoll: Sie können die URL
mit dem Schlüssel zitieren. Jede Art hat eine feste Meldung; nur Währungen und Tage werden
genannt, und ein Kürzel der Quelle nur, wenn es aus drei Buchstaben besteht.
"""

import re
from collections.abc import Generator
from contextlib import contextmanager
from enum import StrEnum
from typing import Final

from app.kern.sprachmodell import AnbieterError, Fehlerart
from app.kern.wechselkurse import NICHT_ABRUFBAR

_WAEHRUNG: Final = re.compile(r"[A-Za-z]{3}")


class Abrufart(StrEnum):
    """Was schiefging; der Wert steht in Protokollen, in der Datenbank und in der Antwort."""

    SCHLUESSEL = "schluessel"
    GRENZE = "grenze"
    TARIF = "tarif"
    KENNUNG = "kennung"
    WAEHRUNG = "waehrung"
    WAEHRUNG_ANDERS = "waehrung_anders"
    REFERENZKURS = "referenzkurs"
    WECHSELKURS = "wechselkurs"
    KEIN_KURS = "kein_kurs"
    ANTWORT = "antwort"
    GESTOERT = "gestoert"
    ABGELEHNT = "abgelehnt"
    NICHT_ERREICHBAR = "nicht_erreichbar"
    ZERTIFIKAT = "zertifikat"
    ADRESSE = "adresse"
    WEITERLEITUNG = "weiterleitung"
    ZEIT = "zeit"
    GROESSE = "groesse"


MELDUNGEN: Final[dict[Abrufart, str]] = {
    Abrufart.SCHLUESSEL: (
        "Der Anbieter nimmt den API-Schlüssel nicht an. Prüfe ihn unter „Kursabruf“."
    ),
    Abrufart.GRENZE: (
        "Die Grenze deines Tarifs beim Anbieter ist erreicht. Versuche es später noch einmal, bei"
        " einer Tagesgrenze morgen."
    ),
    Abrufart.TARIF: "Dein Tarif beim Anbieter enthält dieses Wertpapier nicht.",
    Abrufart.KENNUNG: (
        "Der Anbieter kennt diese Kennung nicht. Ordne das Wertpapier unter „Kursabruf“ neu zu."
    ),
    Abrufart.WAEHRUNG: (
        "Die Quelle nennt {waehrung}. Diese Währung kennt das Programm nicht, deshalb übernimmt es"
        " den Kurs nicht."
    ),
    Abrufart.WAEHRUNG_ANDERS: (
        "Die Quelle nennt Kurse in {waehrung}, erwartet ist {erwartet}. Übernommen wurde nichts."
        " Teste den Kurs unter „Kursabruf“ und speichere die Zuordnung neu."
    ),
    Abrufart.REFERENZKURS: (
        "Die Europäische Zentralbank (EZB) nennt keinen Referenzkurs für {waehrung}. Prüfe zuerst,"
        " ob es das richtige Wertpapier ist: Vergleiche ISIN und Währung mit deiner Abrechnung."
        " Stimmt beides, trage unter „Wechselkurse ansehen und eintragen“ deinen eigenen Kurs ein,"
        " vom {tag} oder früher. Geschätzt wird nichts."
    ),
    Abrufart.WECHSELKURS: NICHT_ABRUFBAR,
    Abrufart.KEIN_KURS: "Die Quelle nennt für dieses Wertpapier keinen aktuellen Kurs.",
    Abrufart.ANTWORT: "Die Antwort der Quelle war nicht lesbar.",
    Abrufart.GESTOERT: "Die Quelle ist gerade gestört. Versuche es später noch einmal.",
    Abrufart.ABGELEHNT: "Die Quelle hat die Abfrage abgelehnt.",
    Abrufart.NICHT_ERREICHBAR: "Die Quelle ist nicht erreichbar.",
    Abrufart.ZERTIFIKAT: "Das Zertifikat der Quelle ist nicht gültig. Es wurde nichts gesendet.",
    Abrufart.ADRESSE: (
        "Diese Adresse ist gesperrt. Erlaubt sind HTTPS-Adressen und im Heimnetz oder auf diesem"
        " Rechner auch HTTP; einen Dienst auf diesem Rechner erreichst du über"
        " host.docker.internal, nicht über localhost."
    ),
    Abrufart.WEITERLEITUNG: (
        "Die Quelle leitet auf eine andere Adresse weiter. Weiterleitungen folgt der Finanzmanager"
        " nicht."
    ),
    Abrufart.ZEIT: "Die Quelle hat zu lange nicht geantwortet.",
    Abrufart.GROESSE: "Die Antwort der Quelle war zu groß.",
}

# Diese Fehler träfen jedes weitere Wertpapier genauso; der Abruf hält an.
ANHALTEN: Final = frozenset(
    {
        Abrufart.SCHLUESSEL,
        Abrufart.GRENZE,
        Abrufart.GESTOERT,
        Abrufart.NICHT_ERREICHBAR,
        Abrufart.ZERTIFIKAT,
        Abrufart.ADRESSE,
        Abrufart.WEITERLEITUNG,
        Abrufart.ZEIT,
    }
)

_AUS_DEM_NETZ: Final[dict[Fehlerart, Abrufart]] = {
    Fehlerart.NICHT_ERREICHBAR: Abrufart.NICHT_ERREICHBAR,
    Fehlerart.ZERTIFIKAT: Abrufart.ZERTIFIKAT,
    Fehlerart.ADRESSE: Abrufart.ADRESSE,
    Fehlerart.WEITERLEITUNG: Abrufart.WEITERLEITUNG,
    Fehlerart.ZEIT: Abrufart.ZEIT,
    Fehlerart.GROESSE: Abrufart.GROESSE,
}


class KursabrufError(Exception):
    """Eine Abfrage ist gescheitert; ``str()`` ist eine feste Meldung ohne Daten."""

    def __init__(
        self,
        art: Abrufart,
        *,
        waehrung: str | None = None,
        erwartet: str | None = None,
        tag: str | None = None,
    ) -> None:
        """``waehrung`` ist bei ``WAEHRUNG`` das Kürzel der Quelle, sonst ein Name."""
        if art is Abrufart.WAEHRUNG:
            lesbar = waehrung is not None and _WAEHRUNG.fullmatch(waehrung)
            waehrung = f"Kurse in „{waehrung}“" if lesbar else "keine lesbare Währung"
        super().__init__(MELDUNGEN[art].format(waehrung=waehrung, erwartet=erwartet, tag=tag))
        self.art = art


@contextmanager
def nur_kursabruffehler() -> Generator[None]:
    """Fehler des Netzes in die des Kursabrufs übersetzen, ohne Ursache und damit ohne Adresse."""
    try:
        yield
    except AnbieterError as fehler:
        art = _AUS_DEM_NETZ.get(fehler.art, Abrufart.ANTWORT)
    else:
        return
    raise KursabrufError(art) from None
