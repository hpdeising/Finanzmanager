# SPDX-License-Identifier: AGPL-3.0-or-later
"""Euro-Referenzkurse der Europäischen Zentralbank laden und speichern (Fachkonzept Kap. 5.7,
11.1; E-75).

Belegt aus den Seiten der EZB, Stand 27.12.2026:

- Kurse und Dateien: https://www.ecb.europa.eu/stats/policy_and_exchange_rates/
  euro_reference_exchange_rates/html/index.en.html
  „usually updated at around 16:00 CET every working day, except on TARGET closing days“,
  „published for information purposes only“. ``eurofxref-hist-90d.xml`` reicht 90 Tage zurück,
  ``eurofxref-hist.xml`` bis 1999. Aufbau: ``<Cube time="JJJJ-MM-TT">`` mit
  ``<Cube currency="USD" rate="1.0000"/>``, Einheiten je Euro.
- Weiterverwendung: https://www.ecb.europa.eu/stats/ecb_statistics/
  governance_and_quality_framework/html/usage_policy.en.html
  kostenlos, wenn die Quelle genannt wird und die Statistik unverändert bleibt.

Beide Dateien enthalten immer alle Währungen. Die Anfrage verrät deshalb keine, und die EZB
erfährt nur die IP-Adresse.
"""

import asyncio
import re
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from typing import Final
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.geld import betrag, stueck_speicherbar
from app.kern.sprachmodell import Ausgang, Grenzen
from app.module.depot.db import WechselkursStandZeile, WechselkursZeile
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError, nur_kursabruffehler
from app.module.depot.kursabruf.umrechnung import FRIST, Referenzkurse

ADRESSE: Final = "https://www.ecb.europa.eu/stats/eurofxref/"
LETZTE_90_TAGE: Final = "eurofxref-hist-90d.xml"
ALLE: Final = "eurofxref-hist.xml"
REICHT_ZURUECK: Final = timedelta(days=80)
"""Bis dahin genügt sicher die kleine Datei; ihr ältester Tag kann nach Feiertagen später liegen."""

# Zusammen mit den Grenzen des Kursabrufs kürzer als die Wartezeit von nginx (120 s).
GRENZEN: Final = Grenzen(ohne_daten=20, gesamt=25, bytes_hoechstens=32 * 1024 * 1024)
ZEILEN_JE_BEFEHL: Final = 5_000

_NAMENSRAUM: Final = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}"
_WURZEL: Final = "{http://www.gesmes.org/xml/2002-08-01}Envelope"
_CUBE: Final = f"{_NAMENSRAUM}Cube"
_KUERZEL: Final = re.compile(r"[A-Z]{3}")

Tage = dict[date, dict[str, Decimal]]


def lies(daten: bytes) -> Tage:
    """Referenzkurse je Tag. Eine Datei in anderer Form wird ganz verworfen.

    Raises:
        KursabrufError: auch bei einem Dokumenttyp, Entitäten und doppelten Angaben.
    """
    try:
        wurzel = fromstring(daten, forbid_dtd=True, forbid_entities=True, forbid_external=True)
        huelle = wurzel.find(_CUBE)
        if wurzel.tag != _WURZEL or huelle is None or len(huelle) == 0:
            raise ValueError
        tage: Tage = {}
        for eintrag in huelle:
            tag = date.fromisoformat(eintrag.attrib["time"])
            kurse: dict[str, Decimal] = {}
            for zelle in eintrag:
                kuerzel = zelle.attrib["currency"]
                kurs = stueck_speicherbar(betrag(zelle.attrib["rate"]))
                if not _KUERZEL.fullmatch(kuerzel) or kuerzel in kurse or kurs <= 0:
                    raise ValueError
                kurse[kuerzel] = kurs
            if tag in tage or not kurse:
                raise ValueError
            tage[tag] = kurse
    except (ParseError, DefusedXmlException, KeyError, ValueError):
        raise KursabrufError(Abrufart.WECHSELKURS) from None
    return tage


async def lade(ausgang: Ausgang, ab: date, heute: date) -> tuple[date, Tage]:
    """Referenzkurse mindestens ab ``ab`` holen, mit dem Tag, von dem an sie lückenlos sind.

    Aus der vollständigen Datei bleiben nur die Jahre ab ``ab``.

    Raises:
        KursabrufError: wenn die EZB nicht erreichbar oder ihre Antwort nicht lesbar ist.
    """
    alle = ab < heute - REICHT_ZURUECK
    with nur_kursabruffehler():
        async with (
            ausgang.verbinde(GRENZEN) as leitung,
            leitung.sende(
                "GET", ADRESSE + (ALLE if alle else LETZTE_90_TAGE), kopf={"Accept": "text/xml"}
            ) as (status, stuecke),
        ):
            if status != 200:
                raise KursabrufError(Abrufart.WECHSELKURS)
            daten = b"".join([stueck async for stueck in stuecke])
    tage = await asyncio.to_thread(lies, daten)  # die ganze Datei braucht gut eine Sekunde
    if max(tage) > heute:
        raise KursabrufError(Abrufart.WECHSELKURS)
    if not alle:
        return min(tage), tage
    von = date(ab.year, 1, 1)
    return von, {tag: kurse for tag, kurse in tage.items() if tag >= von}


def speichere(
    session: Session, von: date, tage: Mapping[date, Mapping[str, Decimal]], heute: date
) -> None:
    """Neue Tage anlegen und vermerken, von wann bis wann nun alle vorliegen."""
    zeilen = [
        {"tag": tag, "waehrung": waehrung, "kurs": kurs}
        for tag, kurse in sorted(tage.items())
        for waehrung, kurs in kurse.items()
    ]
    for ab in range(0, len(zeilen), ZEILEN_JE_BEFEHL):
        session.execute(
            insert(WechselkursZeile)
            .values(zeilen[ab : ab + ZEILEN_JE_BEFEHL])
            .on_conflict_do_nothing()
        )
    session.execute(insert(WechselkursStandZeile).values(id=1).on_conflict_do_nothing())
    stand = session.scalars(select(WechselkursStandZeile).with_for_update()).one()
    bis = max(tage, default=von)
    if stand.von is not None and stand.bis is not None and von <= stand.bis and stand.von <= bis:
        von, bis = min(von, stand.von), max(bis, stand.bis)
    stand.von, stand.bis, stand.geladen_tag = von, bis, heute
    session.flush()


def vorhandene(
    session: Session, tage: Iterable[date], waehrungen: Iterable[str], heute: date
) -> Referenzkurse:
    """Gespeicherte Referenzkurse, die für Kurse von diesen Tagen in Frage kommen."""
    stand = session.get(WechselkursStandZeile, 1, populate_existing=True)
    gefragt = set(tage)
    if stand is None or stand.von is None or not gefragt:
        return Referenzkurse()
    im_zeitraum = WechselkursZeile.tag.between(min(gefragt) - FRIST, max(gefragt))
    kurse: Tage = {
        tag: {}
        for tag in session.scalars(select(WechselkursZeile.tag).where(im_zeitraum).distinct())
    }
    for zeile in session.scalars(
        select(WechselkursZeile).where(im_zeitraum, WechselkursZeile.waehrung.in_(set(waehrungen)))
    ):
        kurse[zeile.tag][zeile.waehrung] = zeile.kurs
    return Referenzkurse(stand.von, stand.bis, stand.geladen_tag == heute, kurse)


def belege_versuch(session: Session, heute: date) -> bool:
    """Den Tag für das Laden von selbst vermerken; ``False``, wenn es heute schon versucht wurde.
    Das gilt für die ganze Installation."""
    eintrag = insert(WechselkursStandZeile).values(id=1, versuch_tag=heute)
    return (
        session.scalar(
            eintrag.on_conflict_do_update(
                index_elements=["id"],
                set_={"versuch_tag": eintrag.excluded.versuch_tag},
                where=WechselkursStandZeile.versuch_tag.is_distinct_from(heute),
            ).returning(WechselkursStandZeile.id)
        )
        is not None
    )
