# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehler beim Gespräch mit einem Anbieter, in eigenen Worten (Fachkonzept 11.1, E-66).

Die Texte der Anbieter gelangen weder in die Oberfläche noch in ein Protokoll: Sie können Teile
der Anfrage zitieren. Jede Art hat eine feste Meldung.
"""

import enum
from typing import Final


class Fehlerart(enum.StrEnum):
    """Was schiefging; der Wert steht in Protokollen und in der Antwort der API."""

    SCHLUESSEL = "schluessel"
    GUTHABEN = "guthaben"
    MODELL = "modell"
    DENKAUFWAND = "denkaufwand"
    WERKZEUGE = "werkzeuge"
    ZU_LANG = "zu_lang"
    BILD = "bild"
    PDF = "pdf"
    UEBERLASTET = "ueberlastet"
    NICHT_ERREICHBAR = "nicht_erreichbar"
    ZERTIFIKAT = "zertifikat"
    ADRESSE = "adresse"
    WEITERLEITUNG = "weiterleitung"
    KEIN_DIENST = "kein_dienst"
    ZEIT = "zeit"
    GROESSE = "groesse"
    ANTWORT = "antwort"
    ABGELEHNT = "abgelehnt"


MELDUNGEN: Final[dict[Fehlerart, str]] = {
    Fehlerart.SCHLUESSEL: (
        "Der Anbieter nimmt den API-Schlüssel nicht an. Prüfe ihn auf der Seite „Zugang“."
    ),
    Fehlerart.GUTHABEN: (
        "Beim Anbieter ist das Guthaben aufgebraucht oder ein Limit erreicht. Prüfe dort dein"
        " Konto oder versuche es später noch einmal."
    ),
    Fehlerart.MODELL: (
        "Der Anbieter kennt dieses Modell nicht, oder dein Schlüssel darf es nicht nutzen. Wähle"
        " auf der Seite „Zugang“ ein anderes."
    ),
    Fehlerart.DENKAUFWAND: (
        "Das Modell unterstützt diesen Denkaufwand nicht. Wähle auf der Seite „Zugang“ einen"
        " anderen oder „Standard des Anbieters“."
    ),
    Fehlerart.WERKZEUGE: (
        "Das Modell kann keine Werkzeuge nutzen; ohne sie sieht es die Akte nicht. Wähle auf der"
        " Seite „Zugang“ ein anderes."
    ),
    Fehlerart.ZU_LANG: ("Das Gespräch ist für dieses Modell zu lang. Beginne ein neues Gespräch."),
    Fehlerart.BILD: (
        "Das Modell nimmt keine Bilder oder eingescannten Dokumente an. Wähle auf der Seite"
        " „Zugang“ ein anderes."
    ),
    Fehlerart.PDF: (
        "Dieser Anbieter nimmt eingescannte PDFs nicht an. Lade die Seiten als Bild (JPEG oder"
        " PNG) hoch oder wähle auf der Seite „Zugang“ einen anderen Anbieter."
    ),
    Fehlerart.UEBERLASTET: (
        "Der Anbieter ist gerade überlastet oder gestört. Versuche es später noch einmal."
    ),
    Fehlerart.NICHT_ERREICHBAR: "Die eingestellte Adresse ist nicht erreichbar.",
    Fehlerart.ZERTIFIKAT: (
        "Das Zertifikat der eingestellten Adresse ist nicht gültig. Es wurde nichts gesendet."
    ),
    Fehlerart.ADRESSE: (
        "Diese Adresse ist gesperrt. Erlaubt sind HTTPS-Adressen und im Heimnetz oder auf diesem"
        " Rechner auch HTTP; ein Modell auf diesem Rechner erreichst du über"
        " host.docker.internal, nicht über localhost."
    ),
    Fehlerart.WEITERLEITUNG: (
        "Die eingestellte Adresse leitet auf eine andere weiter. Weiterleitungen folgt der"
        " Finanzmanager nicht; trag die richtige Adresse ein."
    ),
    Fehlerart.KEIN_DIENST: (
        "Unter der eingestellten Adresse antwortet kein passender Dienst. Prüfe die Adresse; oft"
        " endet sie auf /v1."
    ),
    Fehlerart.ZEIT: "Die Antwort hat zu lange gedauert und wurde abgebrochen.",
    Fehlerart.GROESSE: "Die Antwort war zu groß und wurde abgebrochen.",
    Fehlerart.ANTWORT: "Die Antwort des Anbieters war nicht lesbar.",
    Fehlerart.ABGELEHNT: "Der Anbieter hat die Anfrage abgelehnt.",
}


class AnbieterError(Exception):
    """Ein Aufruf beim Anbieter ist gescheitert; ``str()`` ist die feste Meldung."""

    def __init__(self, art: Fehlerart) -> None:
        super().__init__(MELDUNGEN[art])
        self.art = art
