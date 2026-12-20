# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherung erstellen (Fachkonzept 11.1, E-44).

Eine Sicherung umfasst Datenbank und Dokumente in einer Datei (Aufbau: ``format.py``). Sie
entsteht ohne Anmeldung: Der Dump wird an den öffentlichen Sicherungsschlüssel verschlüsselt,
die Dokumente sind es schon.

Datenbank und Dokumente passen zueinander:

1. Eine Transaktion (REPEATABLE READ) sperrt ``dokument`` im Modus SHARE, bevor sie etwas
   liest. Bis zum Ende kann kein Dokument entstehen oder verschwinden; eine Anfrage, die das
   will, wartet. Eine Datei entsteht vor ihrer Zeile und verschwindet nach ihr (Kap. 11.1).
2. Dieselbe Transaktion exportiert ihren Snapshot; ``pg_dump`` liest genau ihn. Kopf, Liste
   der Dokumente und Dump stammen also aus demselben Stand.

Nicht gesichert werden die Zeilen von ``sitzung``: Nach einer Wiederherstellung meldet sich
jeder neu an, und kein umschlossener Sitzungs-DEK verlässt den Rechner. Ebenso fehlen die
Zeilen von ``sicherungsauftrag``: Sie gehören zum Betrieb dieses Rechners, und ein Auftrag,
der beim Sichern noch lief, wäre nach dem Wiederherstellen für immer unterwegs. Auch
``sicherungsstand`` fehlt: Den Stand übernimmt die Wiederherstellung aus dem laufenden Bestand
(``stand.py``). Die Zeilen von ``geraetesperre`` und ``fehlversuch`` fehlen ebenso: Zähler und
Sperren je Gerät gehören zum Betrieb dieses Rechners (Fachkonzept 11.1). Auch ``einladung``
fehlt: Sonst öffnete ein einmal gesehener Code den Umschlag in einer älteren Sicherung auch nach
seinem Ablauf (E-51).

Geschrieben wird erst unter einem Zwischennamen, dann umbenannt; danach greift die
Aufbewahrung (``aufbewahrung.py``).

Gesichert wird nur in ein Ziel, in dem die Markierung ``MARKIERUNG`` liegt. ``install.sh`` und
``ausprobieren`` legen sie an, wenn sie das Ziel anlegen oder geprüft haben; der Dienst und
``sichern`` legen sie nie an. Fehlt sie, ist die Platte oder das NAS nicht eingehängt und das
Ziel ein leerer Ordner auf der Systemplatte, oder das Ziel ist falsch gewählt (Kap. 11.1).
"""

import contextlib
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final

from sqlalchemy import URL, Connection, select, text

from app.kern.db import erzeuge_engine
from app.kern.dokumente.modelle import Dokument
from app.kern.haushalt import Haushalt
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherheit.modelle import Benutzer, DekUmschlag, SchluesselUmschlag
from app.kern.sicherung.aufbewahrung import raeume_auf
from app.kern.sicherung.format import (
    DekUmschlagKopf,
    Kopf,
    UmschlagKopf,
    dateiname,
    info,
    schreibe,
)
from app.kern.sicherung.modelle import Sicherungsschluessel
from app.kern.sicherung.schluessel import verschluessele
from app.kern.sicherung.werkzeuge import fuehre_aus, pg_werkzeuge

SICHERUNGEN_VARIABLE: Final = "FINANZMANAGER_SICHERUNGEN"
MARKIERUNG: Final = "finanzmanager-sicherungsziel.txt"
"""Markierung des Ziels; derselbe Name in install.sh, ausprobieren, sichern und update.sh."""
ZIEL_OHNE_MARKIERUNG: Final = (
    "Ziel nicht eingehängt oder falsch gewählt: Im Ziel der Sicherungen fehlt die Markierung"
    f" {MARKIERUNG}; es wurde nichts gesichert. Ist die Platte oder das NAS verbunden? Sonst"
    " das Ziel mit install.sh neu festlegen (Testbetrieb: ausprobieren)."
)


class SicherungNichtMoeglichError(RuntimeError):
    """Es fehlt etwas, das eine Sicherung braucht; die Meldung sagt, was."""


class ZielOhneMarkierungError(SicherungNichtMoeglichError):
    """Im Ziel fehlt die Markierung: nicht eingehängt oder falsch gewählt."""


@dataclass(frozen=True, slots=True)
class Ergebnis:
    pfad: Path
    dokumente: int
    geloescht: list[Path] = field(default_factory=list[Path])


def server_hauptversion(verbindung: Connection) -> int:
    return int(verbindung.execute(text("SHOW server_version_num")).scalar_one()) // 10000


def _kopf(verbindung: Connection, zeitpunkt: datetime, dokumente: int) -> Kopf:
    haushalte = verbindung.execute(select(Haushalt.id)).scalars().all()
    if len(haushalte) != 1:
        msg = "Es ist kein Haushalt eingerichtet; es gibt nichts zu sichern."
        raise SicherungNichtMoeglichError(msg)
    haushalt_id = haushalte[0]
    schluessel = verbindung.execute(
        select(Sicherungsschluessel.oeffentlich, Sicherungsschluessel.privat).where(
            Sicherungsschluessel.haushalt_id == haushalt_id
        )
    ).one_or_none()
    if schluessel is None:
        msg = (
            "Der Haushalt hat noch keinen Sicherungsschlüssel. Er entsteht bei der nächsten"
            " Anmeldung; danach sichern."
        )
        raise SicherungNichtMoeglichError(msg)
    # Die Umschläge der aktiven Benutzer (E-56); entfernte Benutzer öffnen neue Sicherungen nicht.
    # Den Umschlag eines Sprachmodells trägt der Kopf nicht: Ein Zugangstoken öffnet nie eine
    # Sicherung (Fachkonzept 11.1, M9c).
    aktiv = (Benutzer.haushalt_id == haushalt_id) & Benutzer.deaktiviert_am.is_(None)
    umschlaege = verbindung.execute(
        select(SchluesselUmschlag)
        .join(Benutzer, Benutzer.id == SchluesselUmschlag.benutzer_id)
        .where(aktiv, SchluesselUmschlag.art != "sprachmodell")
        .order_by(SchluesselUmschlag.benutzer_id, SchluesselUmschlag.art)
    ).all()
    dek_umschlaege = verbindung.execute(
        select(DekUmschlag)
        .join(Benutzer, Benutzer.id == DekUmschlag.benutzer_id)
        .where(aktiv)
        .order_by(DekUmschlag.benutzer_id, DekUmschlag.schluesselversion)
    ).all()
    revision = verbindung.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    return Kopf(
        erstellt_am=zeitpunkt,
        revision=revision,
        haushalt_id=haushalt_id,
        umschlaege=[
            UmschlagKopf(
                benutzer_id=u.benutzer_id,
                art=u.art,
                inhalt=u.inhalt,
                salz=u.salz,
                kdf_speicher=u.kdf_speicher,
                kdf_durchlaeufe=u.kdf_durchlaeufe,
                kdf_parallel=u.kdf_parallel,
                umschlag=u.umschlag,
            )
            for u in umschlaege
        ],
        dek_umschlaege=[
            DekUmschlagKopf(
                benutzer_id=d.benutzer_id,
                schluesselversion=d.schluesselversion,
                umschlag=d.umschlag,
            )
            for d in dek_umschlaege
        ],
        sicherungsschluessel=schluessel.oeffentlich,
        privat=schluessel.privat,
        dokumente=dokumente,
    )


def _dateien(ablage: Path | None, dokument_ids: list[uuid.UUID]) -> list[tuple[uuid.UUID, Path]]:
    if not dokument_ids:
        return []
    if ablage is None:
        msg = "Es gibt Dokumente, aber keine Ablage (FINANZMANAGER_DOKUMENTE)."
        raise SicherungNichtMoeglichError(msg)
    dateien = [(dokument_id, ablage / str(dokument_id)) for dokument_id in dokument_ids]
    fehlend = [str(d) for d, pfad in dateien if not pfad.is_file()]
    if fehlend:
        msg = f"Zu diesen Dokumenten fehlt die Datei in der Ablage: {', '.join(fehlend)}."
        raise SicherungNichtMoeglichError(msg)
    return dateien


def _uebergib_an_eigentuemer(pfad: Path, verzeichnis: Path) -> None:
    """Als root (Werkzeug-Container) die Datei dem Eigentümer des Zielverzeichnisses geben."""
    if os.geteuid() != 0:
        return
    stat = verzeichnis.stat()
    # Manche Bind-Mounts (Docker Desktop) erlauben chown nicht; dort gehört die Datei ohnehin
    # dem Benutzer des Rechners.
    with contextlib.suppress(PermissionError):
        os.chown(pfad, stat.st_uid, stat.st_gid)


def erstelle_sicherung(
    *,
    owner_url: str | URL,
    ablage: Path | None,
    ziel: Path,
    zeitpunkt: datetime | None = None,
) -> Ergebnis:
    """Sicherung nach ``ziel`` schreiben und danach die Aufbewahrung anwenden.

    Raises:
        ZielOhneMarkierungError: ohne Markierung im Ziel.
        SicherungNichtMoeglichError: ohne Haushalt, Sicherungsschlüssel oder Dokumentdatei,
            oder wenn es die Datei schon gibt.
        WerkzeugError: wenn ``pg_dump`` fehlt, zu alt ist oder scheitert.
    """
    # os.path.isfile statt Path.is_file: Auch ein nicht erreichbares NAS zählt als „fehlt“.
    if not os.path.isfile(ziel / MARKIERUNG):
        raise ZielOhneMarkierungError(ZIEL_OHNE_MARKIERUNG)
    zeitpunkt = zeitpunkt or jetzt()
    endgueltig = ziel / dateiname(zeitpunkt)
    zwischen = ziel / f".{endgueltig.name}.neu"
    if endgueltig.exists():
        msg = f"Die Sicherung {endgueltig.name} gibt es schon."
        raise SicherungNichtMoeglichError(msg)
    engine = erzeuge_engine(owner_url)
    try:
        with (
            engine.connect().execution_options(isolation_level="REPEATABLE READ") as verbindung,
            verbindung.begin(),
        ):
            # Vor jedem Lesen: LOCK nimmt noch keinen Snapshot, der folgt erst danach.
            verbindung.execute(text("LOCK TABLE public.dokument IN SHARE MODE"))
            snapshot = verbindung.execute(text("SELECT pg_export_snapshot()")).scalar_one()
            werkzeuge = pg_werkzeuge(server_hauptversion(verbindung))
            dokument_ids = list(
                verbindung.execute(select(Dokument.id).order_by(Dokument.id)).scalars()
            )
            kopf = _kopf(verbindung, zeitpunkt, len(dokument_ids))
            dateien = _dateien(ablage, dokument_ids)
            dump = fuehre_aus(
                werkzeuge.pg_dump,
                [
                    "--format=custom",
                    f"--snapshot={snapshot}",
                    "--exclude-table-data=public.sitzung",
                    "--exclude-table-data=public.sicherungsauftrag",
                    "--exclude-table-data=public.sicherungsstand",
                    "--exclude-table-data=public.geraetesperre",
                    "--exclude-table-data=public.fehlversuch",
                    "--exclude-table-data=public.einladung",
                    "--no-password",
                ],
                owner_url,
            )
            kopf_bytes = kopf.als_bytes()
            chiffrat = verschluessele(kopf.sicherungsschluessel, dump, info(kopf_bytes))
            deskriptor = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(deskriptor, "wb") as datei:
                    schreibe(datei, kopf_bytes, chiffrat, dateien)
                    datei.flush()
                    os.fsync(datei.fileno())
                _uebergib_an_eigentuemer(zwischen, ziel)
                zwischen.replace(endgueltig)
            except BaseException:
                zwischen.unlink(missing_ok=True)
                raise
    finally:
        engine.dispose()
    return Ergebnis(pfad=endgueltig, dokumente=len(dateien), geloescht=raeume_auf(ziel))
