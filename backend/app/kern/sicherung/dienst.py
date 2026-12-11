# SPDX-License-Identifier: AGPL-3.0-or-later
"""Der Dienst ``sicherung``: Aufträge sofort, dazu täglich sichern (Fachkonzept 11.1, E-44).

Er läuft dauerhaft im selben Image wie das Backend, mit der Eigentümerrolle und dem
Sicherungsziel, und schreibt dorthin wie ``sichern.sh``. Die Laufzeitrolle bekommt dafür keine
Rechte und keinen Zugriff auf das Ziel (E-19).

Ablauf:

1. Verbinden, ``LISTEN sicherungsauftrag``. Aufträge, die noch ``laeuft`` zeigen, hat ein
   früherer Lauf nicht beendet; sie werden ``fehlgeschlagen``.
2. Alle offenen Aufträge auf einmal übernehmen und dafür genau eine Sicherung erstellen
   (Variante C). Sie entsteht nach der Übernahme, enthält also jede Änderung, die einen dieser
   Aufträge ausgelöst hat.
3. Ist die tägliche Sicherung fällig (``zeitplan.py``), sie erstellen. Scheitert sie, folgt der
   nächste Versuch frühestens nach ``NEUER_TAGESVERSUCH``.
4. Auf die nächste Meldung warten, höchstens ``wartezeit``, dann weiter mit 2. Die tägliche
   Sicherung beginnt also spätestens ``wartezeit`` nach ihrem Termin.

Nach jedem Versuch vermerkt der Dienst Zeitpunkt und Ergebnis in ``sicherungsstand``
(``stand.py``); daraus warnt die Oberfläche, wenn die Sicherung ausbleibt.

Bricht die Verbindung ab (etwa beim Wiederherstellen), verbindet sich der Dienst nach kurzer
Pause neu. Meldungen nennen nur Dateinamen und IDs.
"""

import sys
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from datetime import time as uhrzeit_t
from pathlib import Path
from typing import Final, cast

import psycopg
from psycopg.rows import TupleRow
from sqlalchemy import URL, Engine, update
from sqlalchemy.exc import OperationalError

from app.kern.db import erzeuge_engine
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherung.erstellen import SicherungNichtMoeglichError, erstelle_sicherung
from app.kern.sicherung.format import dateiname
from app.kern.sicherung.modelle import Sicherungsauftrag
from app.kern.sicherung.stand import vermerke, vermerke_still
from app.kern.sicherung.werkzeuge import WerkzeugError
from app.kern.sicherung.zeitplan import STANDARD_UHRZEIT, ist_faellig, juengste_sicherung

KANAL: Final = "sicherungsauftrag"
WARTEZEIT: Final = timedelta(seconds=60)
"""Zeit bis zum nächsten Blick in die Tabelle, falls eine Meldung verloren ging."""
NEUER_VERSUCH: Final = timedelta(seconds=5)
NEUER_TAGESVERSUCH: Final = timedelta(hours=1)
"""Pause nach einer gescheiterten täglichen Sicherung, etwa wenn das NAS nicht erreichbar ist."""
ABGEBROCHEN: Final = "Der Sicherungsdienst wurde während der Sicherung beendet."
UNERWARTET: Final = "Die Sicherung ist an einem unerwarteten Fehler gescheitert."


def _melde(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _auftraege(anzahl: int) -> str:
    return "1 Auftrag" if anzahl == 1 else f"{anzahl} Aufträge"


def raeume_haengende_auf(owner: Engine) -> int:
    """Aufträge, die ein früherer Lauf begonnen und nicht beendet hat, als gescheitert melden."""
    with owner.begin() as verbindung:
        ids = verbindung.execute(
            update(Sicherungsauftrag)
            .where(Sicherungsauftrag.status == "laeuft")
            .values(status="fehlgeschlagen", beendet_am=jetzt(), fehler=ABGEBROCHEN)
            .returning(Sicherungsauftrag.id)
        ).scalars()
        return len(list(ids))


def _uebernimm(owner: Engine) -> list[uuid.UUID]:
    with owner.begin() as verbindung:
        return list(
            verbindung.execute(
                update(Sicherungsauftrag)
                .where(Sicherungsauftrag.status == "offen")
                .values(status="laeuft", begonnen_am=jetzt())
                .returning(Sicherungsauftrag.id)
            ).scalars()
        )


def _beende(owner: Engine, ids: list[uuid.UUID], *, datei: str | None, fehler: str | None) -> None:
    with owner.begin() as verbindung:
        verbindung.execute(
            update(Sicherungsauftrag)
            .where(Sicherungsauftrag.id.in_(ids), Sicherungsauftrag.status == "laeuft")
            .values(
                status="fertig" if fehler is None else "fehlgeschlagen",
                beendet_am=jetzt(),
                datei=datei,
                fehler=fehler,
            )
        )


def _freier_zeitpunkt(ziel: Path) -> datetime:
    """Jetzt, oder die nächste Sekunde, wenn es eine Sicherung dieser Sekunde schon gibt."""
    zeitpunkt = jetzt()
    while (ziel / dateiname(zeitpunkt)).exists():
        rest = timedelta(seconds=1) - timedelta(microseconds=zeitpunkt.microsecond)
        time.sleep(rest.total_seconds())
        zeitpunkt = jetzt()
    return zeitpunkt


def bearbeite_auftraege(
    owner: Engine, *, owner_url: str | URL, ablage: Path | None, ziel: Path
) -> list[uuid.UUID]:
    """Alle offenen Aufträge übernehmen und mit einer Sicherung erledigen.

    Gibt die IDs der übernommenen Aufträge zurück; leer, wenn keiner offen war.
    """
    ids = _uebernimm(owner)
    if not ids:
        return ids
    try:
        zeitpunkt = _freier_zeitpunkt(ziel)
        ergebnis = erstelle_sicherung(
            owner_url=owner_url, ablage=ablage, ziel=ziel, zeitpunkt=zeitpunkt
        )
    except (SicherungNichtMoeglichError, WerkzeugError) as fehler:
        _beende(owner, ids, datei=None, fehler=str(fehler))
        vermerke_still(owner_url, fehler)
        _melde(f"Sicherung gescheitert ({_auftraege(len(ids))}): {fehler}")
    except Exception as fehler:  # Der Dienst läuft weiter, der Auftrag scheitert.
        _beende(owner, ids, datei=None, fehler=UNERWARTET)
        vermerke_still(owner_url, fehler)
        _melde(f"Sicherung gescheitert ({type(fehler).__name__}).")
    except BaseException:
        _beende(owner, ids, datei=None, fehler=ABGEBROCHEN)
        raise
    else:
        _beende(owner, ids, datei=ergebnis.pfad.name, fehler=None)
        vermerke(owner_url, "erfolg", zeitpunkt=zeitpunkt)
        _melde(f"Gesichert: {ergebnis.pfad.name} ({_auftraege(len(ids))}).")
        for pfad in ergebnis.geloescht:
            _melde(f"Nach der Aufbewahrung gelöscht: {pfad.name}")
    return ids


def sichere_taeglich(
    *,
    owner_url: str | URL,
    ablage: Path | None,
    ziel: Path,
    uhrzeit: uhrzeit_t,
    nicht_vor: datetime | None,
) -> datetime | None:
    """Die tägliche Sicherung erstellen, wenn sie fällig ist und ``nicht_vor`` vorbei ist.

    Gibt zurück, wann nach einem Fehlschlag frühestens der nächste Versuch kommt; sonst
    ``None``. Die Meldung nennt den Grund, bei unerwarteten Fehlern nur dessen Art.
    """
    zeitpunkt = jetzt()
    if nicht_vor is not None and zeitpunkt < nicht_vor:
        return nicht_vor
    try:
        # Auch das Nachsehen im Ziel kann scheitern, etwa wenn das NAS nicht erreichbar ist.
        if not ist_faellig(juengste=juengste_sicherung(ziel), jetzt=zeitpunkt, uhrzeit=uhrzeit):
            return None
        gesichert_am = _freier_zeitpunkt(ziel)
        ergebnis = erstelle_sicherung(
            owner_url=owner_url, ablage=ablage, ziel=ziel, zeitpunkt=gesichert_am
        )
    except (SicherungNichtMoeglichError, WerkzeugError) as fehler:
        vermerke_still(owner_url, fehler)
        _melde(f"Tägliche Sicherung gescheitert: {fehler}")
    except Exception as fehler:  # Der Dienst läuft weiter.
        vermerke_still(owner_url, fehler)
        _melde(f"Tägliche Sicherung gescheitert ({type(fehler).__name__}).")
    else:
        vermerke(owner_url, "erfolg", zeitpunkt=gesichert_am)
        _melde(f"Täglich gesichert: {ergebnis.pfad.name}.")
        for pfad in ergebnis.geloescht:
            _melde(f"Nach der Aufbewahrung gelöscht: {pfad.name}")
        return None
    naechster = zeitpunkt + NEUER_TAGESVERSUCH
    _melde(f"Nächster Versuch frühestens {naechster:%Y-%m-%d %H:%M} UTC.")
    return naechster


def laufe(
    *,
    owner_url: str | URL,
    ablage: Path | None,
    ziel: Path,
    uhrzeit: uhrzeit_t = STANDARD_UHRZEIT,
    wartezeit: timedelta = WARTEZEIT,
    weiter: Callable[[], bool] = lambda: True,
) -> None:
    """Aufträge und tägliche Sicherung abarbeiten, bis ``weiter`` ``False`` liefert."""
    nicht_vor: datetime | None = None
    while weiter():
        owner = erzeuge_engine(owner_url)
        try:
            with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as verbindung:
                verbindung.exec_driver_sql(f"LISTEN {KANAL}")
                lauscher = cast(
                    "psycopg.Connection[TupleRow]", verbindung.connection.driver_connection
                )
                haengend = raeume_haengende_auf(owner)
                if haengend:
                    _melde(f"Abgebrochene Aufträge als gescheitert gemeldet: {haengend}")
                while weiter():
                    bearbeite_auftraege(owner, owner_url=owner_url, ablage=ablage, ziel=ziel)
                    nicht_vor = sichere_taeglich(
                        owner_url=owner_url,
                        ablage=ablage,
                        ziel=ziel,
                        uhrzeit=uhrzeit,
                        nicht_vor=nicht_vor,
                    )
                    for _ in lauscher.notifies(timeout=wartezeit.total_seconds(), stop_after=1):
                        pass
        except (OperationalError, psycopg.OperationalError):
            sekunden = NEUER_VERSUCH.seconds
            _melde(f"Keine Verbindung zur Datenbank; neuer Versuch in {sekunden} Sekunden.")
            time.sleep(NEUER_VERSUCH.total_seconds())
        finally:
            owner.dispose()
