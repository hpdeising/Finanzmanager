# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eingaben der Schnittstelle in Objekte der Domain umwandeln, mit derselben Prüfung.

Die Routen und die Übernahme aus anderen Programmen (E-63) nutzen dieselben Funktionen: Ein
Ereignis aus einem Paket prüft das Programm je Typ genau wie eines aus der Oberfläche. Die
Prüfung selbst steckt in den Objekten der Domain; Fehler sind ``EingabeUngueltigError`` und
nennen Felder, nie Werte.
"""

import uuid
from datetime import time

from app.module.verbindlichkeiten.akten.titel import Titelangaben
from app.module.verbindlichkeiten.api.schemas import (
    BestandteilEingabe,
    EreignisAngaben,
    Parameter,
    SchriftverkehrEingabe,
    TitelEingabe,
    WiedervorlageEingabe,
    ZinsregelSchema,
)
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Schriftverkehr,
    Wiedervorlage,
    Zinsregel,
)


def uhrzeit(text: str | None) -> time | None:
    """Uhrzeit aus HH:MM, ohne Zeitzone (Kap. 4.5, Freigabe vom 15.12.2026)."""
    return None if text is None else time.fromisoformat(text)


def aktenparameter(p: Parameter) -> Aktenparameter:
    """Rechenparameter der Akte (Kap. 4.5, 5.2)."""
    return Aktenparameter(
        anrechnung=p.anrechnung,
        reihenfolge=tuple(p.reihenfolge) if p.reihenfolge is not None else None,
        tageszaehlung=p.tageszaehlung,
        zinsbeginn=p.zinsbeginn,
        zahltag=p.zahltag,
        teilung=p.teilung,
        teilungstage=frozenset(p.teilungstage),
    )


def zinsregel(eingabe: ZinsregelSchema) -> Zinsregel:
    """Zinsregel eines Bestandteils (Kap. 5.2)."""
    return Zinsregel(
        eingabe.typ, ab=eingabe.ab, bis=eingabe.bis, aufschlag=eingabe.aufschlag, satz=eingabe.satz
    )


def bestandteil(eingabe: BestandteilEingabe) -> Bestandteil:
    """Bestandteil mit seinen Zinsregeln (Kap. 4.5)."""
    return Bestandteil(
        eingabe.kennung,
        eingabe.art,
        eingabe.betrag,
        [zinsregel(r) for r in eingabe.zinsregeln],
        eingabe.entstanden_am,
        faellig_am=eingabe.faellig_am,
        kenntnis_am=eingabe.kenntnis_am,
    )


def ereignis(
    eingabe: EreignisAngaben, *, vertreter_id: uuid.UUID | None, titel_id: uuid.UUID | None
) -> Ereignis:
    """Ereignis ohne Buchung, geprüft je Typ (Kap. 4.5; E-57 bis E-59).

    Raises:
        EingabeUngueltigError: wenn die Angaben nicht zum Typ passen.
    """
    if eingabe.typ is Ereignistyp.FORDERUNG_BESTRITTEN and eingabe.umfang is None:
        # Ein neues Bestreiten nennt seinen Umfang (E-57); ältere ohne Umfang bleiben gültig.
        msg = "Beim Bestreiten fehlt der Umfang: ganz oder teilweise."
        raise EingabeUngueltigError(msg)
    return Ereignis(
        eingabe.typ,
        eingabe.datum,
        versaeumnisurteil=eingabe.versaeumnisurteil,
        bekanntgabe_am=eingabe.bekanntgabe_am,
        gericht_land=eingabe.gericht_land,
        rate=eingabe.rate,
        dr_aktenzeichen=eingabe.dr_aktenzeichen,
        gerichtsvollzieher=eingabe.gerichtsvollzieher,
        vertreter_id=vertreter_id,
        titel_id=titel_id,
        uhrzeit=uhrzeit(eingabe.uhrzeit),
        umfang=eingabe.umfang,
        bestritten_betrag=eingabe.bestritten_betrag,
        von=eingabe.von,
        betrag=eingabe.betrag,
        gueltig_bis=eingabe.gueltig_bis,
        zahlbar_bis=eingabe.zahlbar_bis,
        bestandteile=tuple(eingabe.bestandteile),
    )


def schriftverkehr(eingabe: SchriftverkehrEingabe) -> Schriftverkehr:
    """Schriftverkehr an der Akte oder am Gläubiger (E-57)."""
    return Schriftverkehr(
        eingabe.datum,
        eingabe.richtung,
        eingabe.text,
        art=eingabe.art,
        uhrzeit=uhrzeit(eingabe.uhrzeit),
    )


def titelangaben(eingabe: TitelEingabe) -> Titelangaben:
    """Titel der Akte (E-59)."""
    return Titelangaben(
        art=eingabe.art,
        stelle=eingabe.stelle,
        aktenzeichen=eingabe.aktenzeichen,
        nachweis=eingabe.nachweis,
        land=eingabe.land,
        erlassen_am=eingabe.erlassen_am,
    )


def wiedervorlage(eingabe: WiedervorlageEingabe) -> Wiedervorlage:
    """Wiedervorlage an der Akte oder am Gläubiger (E-57)."""
    return Wiedervorlage(
        betreff=eingabe.betreff,
        kategorie=eingabe.kategorie,
        faellig_am=eingabe.faellig_am,
        erledigt_am=eingabe.erledigt_am,
        notiz=eingabe.notiz,
    )
