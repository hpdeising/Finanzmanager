# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depots für die Tests der Auswertung aufbauen, ohne Datenbank. Alles ist erfunden."""

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from app.module.depot.bestand import NULL, Vorgang, Vorgangsart, Wertpapierart, rechne_bestand
from app.module.depot.inhalt import Depot, Kursstand, Position, Vorgangsdaten, Wertpapier

STICHTAG = date(2026, 6, 30)


def papier(
    name: str,
    kurs: str | None,
    art: Wertpapierart = Wertpapierart.ETF,
    kurstag: date = STICHTAG,
) -> Wertpapier:
    stand = None if kurs is None else Kursstand(uuid.uuid4(), kurstag, Decimal(kurs))
    return Wertpapier(uuid.uuid4(), "ZZ00TESTWLT0", art, name, stand)


def vorgang(
    p: Wertpapier | None,
    art: Vorgangsart,
    tag: date,
    *,
    storniert: bool = False,
    **werte: str,
) -> Vorgangsdaten:
    zahl = {name: Decimal(wert) for name, wert in werte.items()}
    return Vorgangsdaten(
        id=uuid.uuid4(),
        art=art,
        tag=tag,
        laufnummer=1,
        wertpapier_id=None if p is None else p.id,
        stueck=zahl.get("stueck"),
        betrag=zahl.get("betrag"),
        gebuehr=zahl.get("gebuehr", NULL),
        steuer=zahl.get("steuer", NULL),
        neu=zahl.get("neu"),
        alt=zahl.get("alt"),
        einstand=zahl.get("einstand"),
        angeschafft_am=None,
        fremdwaehrung=None,
        umrechnungskurs=None,
        notiz=None,
        nicht_lesbar=False,
        buchung_id=None,
        storniert=storniert,
    )


def depot(
    papiere: Sequence[Wertpapier],
    vorgaenge: Sequence[Vorgangsdaten],
    *,
    stichtag: date = STICHTAG,
    ziel: str | None = None,
    grenze: str | None = None,
) -> Depot:
    def bestand(p: Wertpapier) -> Position:
        geltend = [
            Vorgang(
                v.id,
                v.art,
                v.tag,
                nummer,
                v.stueck or NULL,
                v.betrag or NULL,
                v.gebuehr,
                v.steuer,
                v.neu,
                v.alt,
                v.einstand,
            )
            for nummer, v in enumerate(vorgaenge)
            if v.wertpapier_id == p.id and not v.storniert
        ]
        return Position(p, rechne_bestand(geltend, stichtag))

    return Depot(
        id=uuid.uuid4(),
        name="Altersvorsorge",
        bank=None,
        nicht_lesbar=False,
        geschlossen_am=None,
        positionen=tuple(bestand(p) for p in papiere),
        vorgaenge=tuple(vorgaenge),
        ausschuettungen=(),
        ausschuettungen_je_jahr=(),
        sparplaene=(),
        ziel_monat=None if ziel is None else Decimal(ziel),
        anteil_grenze=None if grenze is None else Decimal(grenze),
    )
