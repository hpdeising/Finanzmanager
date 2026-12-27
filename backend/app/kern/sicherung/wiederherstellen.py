# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherung wiederherstellen (Fachkonzept 11.1, E-44).

Ablauf; bis Schritt 5 bleibt der laufende Bestand unberührt:

1. Öffnen: Passwort oder Wiederherstellungsschlüssel zum Zeitpunkt der Sicherung öffnet einen
   Umschlag aus dem Kopf, der DEK den privaten Sicherungsschlüssel, dieser den Dump.
2. Dokumentdateien in ``.wiederherstellung`` in der Ablage auspacken.
3. Eine Prüfdatenbank anlegen (Bootstrap) und den Dump als Eigentümerrolle in einer
   Transaktion einspielen. ``pg_restore`` legt Trigger und Fremdschlüssel erst nach den Daten
   an; keiner der Trigger auf ``buchung``, ``posting`` und ``konto_sperre`` greift, und
   ``erfasst_am`` und ``erfasst_txid`` bleiben, wie sie waren (E-44, früher T-03). Danach
   auf den neuesten Stand migrieren.
4. Prüflauf (``pruefung.py``). Scheitert eine Prüfung, wird die Prüfdatenbank gelöscht, und
   es wird nicht umgeschaltet. Brächte die Sicherung Benutzer zurück, die im laufenden Bestand
   entfernt sind, wird nur mit Zustimmung umgeschaltet (``rueckkehr.py``, E-56). Dann
   übernimmt die Prüfdatenbank den Stand der Sicherung aus dem laufenden Bestand
   (``stand.py``); die Sicherung selbst enthält ihn nicht. Zuletzt trägt sich die
   Wiederherstellung ins Audit-Log der Prüfdatenbank ein.
5. Umschalten: Datenbanken umbenennen, Dateien tauschen; scheitert der Tausch, werden die
   Namen zurückgesetzt. Erst danach verschwinden der alte Bestand und die alten Dateien.

Die Anwendung muss dabei stehen (``wiederherstellen.sh`` hält das Backend an). Alle Sitzungen
enden, weil die Sicherung keine enthält.

Die Wiederherstellungsprobe (``nur_pruefen``, ``wiederherstellen.sh --nur-pruefen``) endet nach
Schritt 4 und räumt Prüfdatenbank und ausgepackte Dateien wieder weg, auch wenn alles bestanden
ist. Sie berührt weder den laufenden Bestand noch die Sitzungen; die Anwendung läuft weiter.
"""

import os
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Final

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql
from psycopg.rows import TupleRow
from sqlalchemy import URL

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import psycopg_verbindung, richte_datenbank_ein
from app.kern.db.engine import lies_adresse
from app.kern.module import lade_module
from app.kern.sicherheit.schluessel import (
    KdfParameter,
    dek_info,
    leite_ab,
    normalisiere_wiederherstellungsschluessel,
    oeffne,
    oeffne_dek_mit,
    zusatzdaten,
)
from app.kern.sicherheit.sprachmodell import schalte_alle_ab
from app.kern.sicherung.erstellen import server_hauptversion
from app.kern.sicherung.format import Kopf, SicherungUngueltigError, info
from app.kern.sicherung.format import oeffne as oeffne_archiv
from app.kern.sicherung.pruefung import STICHPROBE, pruefe_wiederherstellung
from app.kern.sicherung.rueckkehr import Rueckkehr, vermerke, zurueckkehrende
from app.kern.sicherung.schluessel import entschluessele, oeffne_privat
from app.kern.sicherung.stand import uebernimm_stand
from app.kern.sicherung.werkzeuge import fuehre_aus, pg_werkzeuge

ALEMBIC_INI: Final = Path(__file__).resolve().parents[3] / "alembic.ini"
AUSGEPACKT: Final = ".wiederherstellung"
VORHER: Final = ".vorher"


class GeheimnisFalschError(ValueError):
    """Weder Passwort noch Wiederherstellungsschlüssel aus der Zeit der Sicherung."""


class PruefungFehlgeschlagenError(RuntimeError):
    def __init__(self, befunde: list[str]) -> None:
        super().__init__("Der Prüflauf ist gescheitert; es wurde nicht umgeschaltet.")
        self.befunde = befunde


class RueckkehrAbgelehntError(RuntimeError):
    """Die Sicherung brächte entfernte Benutzer zurück, und niemand hat zugestimmt (E-56)."""

    def __init__(self, zurueck: list[Rueckkehr]) -> None:
        super().__init__("Nicht wiederhergestellt; der Finanzmanager ist unverändert.")
        self.zurueck = zurueck


Zustimmung = Callable[[list[Rueckkehr]], bool]
"""Fragt, ob trotz zurückkehrender, inzwischen entfernter Benutzer umgeschaltet wird."""


@dataclass(frozen=True, slots=True)
class Bericht:
    revision: str
    """Stand der Migrationen in der Sicherung; danach ist die Datenbank auf dem neuesten."""
    dokumente: int
    entschluesselt: int
    umgeschaltet: bool
    """``False`` nach einer Wiederherstellungsprobe: Der laufende Bestand ist unverändert."""
    zurueck: list[Rueckkehr] = field(default_factory=list[Rueckkehr])
    """Benutzer, die im laufenden Bestand entfernt sind und mit der Sicherung zurückkehren;
    nach einer Probe: zurückkehren würden."""


def oeffne_dek(kopf: Kopf, geheimnis: str, *, nur_schluessel: bool = False) -> bytes | None:
    """DEK aus einem Umschlag des Kopfs; ``None``, wenn das Geheimnis keinen öffnet."""
    geoeffnet = _oeffne_dek(kopf, geheimnis, nur_schluessel=nur_schluessel)
    return None if geoeffnet is None else geoeffnet[0]


def _oeffne_dek(
    kopf: Kopf, geheimnis: str, *, nur_schluessel: bool
) -> tuple[bytes, uuid.UUID] | None:
    """DEK und der Benutzer, dessen Umschlag das Geheimnis öffnet.

    Umschläge ab Version 2 des Kopfs umschließen meist den privaten Schlüssel des Benutzers;
    der öffnet dann seinen HPKE-Umschlag des DEK (E-56).

    Als Wiederherstellungsschlüssel zählt die Eingabe in jeder Schreibweise, die auch die
    Anmeldung annimmt (E-42). Mit ``nur_schluessel`` zählen nur die Umschläge des
    Wiederherstellungsschlüssels, nicht die des Passworts.
    """
    kanonisch = normalisiere_wiederherstellungsschluessel(geheimnis)
    for umschlag in kopf.umschlaege:
        if nur_schluessel and umschlag.art == "passwort":
            continue
        eingabe = geheimnis if umschlag.art == "passwort" else kanonisch
        if eingabe is None:
            continue
        parameter = KdfParameter(
            speicher=umschlag.kdf_speicher,
            durchlaeufe=umschlag.kdf_durchlaeufe,
            parallel=umschlag.kdf_parallel,
        )
        roh = oeffne(
            leite_ab(eingabe, umschlag.salz, parameter),
            umschlag.umschlag,
            zusatzdaten(umschlag.art, umschlag.benutzer_id, umschlag.inhalt),
        )
        if roh is None:
            continue
        if umschlag.inhalt == "dek":
            return roh, umschlag.benutzer_id
        dek = _dek_mit_privat(kopf, umschlag.benutzer_id, roh)
        if dek is not None:
            return dek, umschlag.benutzer_id
    return None


def _dek_mit_privat(kopf: Kopf, benutzer_id: uuid.UUID, privat: bytes) -> bytes | None:
    """DEK aus dem HPKE-Umschlag des Benutzers im Kopf, neueste Schlüsselversion zuerst (E-51)."""
    eigene = sorted(
        (d for d in kopf.dek_umschlaege if d.benutzer_id == benutzer_id),
        key=lambda d: d.schluesselversion,
        reverse=True,
    )
    for zeile in eigene:
        kontext = dek_info(kopf.haushalt_id, benutzer_id, zeile.schluesselversion)
        dek = oeffne_dek_mit(privat, zeile.umschlag, kontext)
        if dek is not None:
            return dek
    return None


def _alembic(verbindung: object) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["connection"] = verbindung
    return config


def bekannte_revisionen() -> set[str]:
    skripte = ScriptDirectory.from_config(Config(ALEMBIC_INI))
    return {skript.revision for skript in skripte.walk_revisions()}


def _gib_der_ablage(pfad: Path, ablage: Path, modus: int) -> None:
    """Rechte wie in der Ablage (Kap. 11.1); als root auch deren Eigentümer."""
    os.chmod(pfad, modus)
    if os.geteuid() == 0:
        stat = ablage.stat()
        os.chown(pfad, stat.st_uid, stat.st_gid)


def _packe_aus_nach(ablage: Path) -> Path:
    ziel = ablage / AUSGEPACKT
    shutil.rmtree(ziel, ignore_errors=True)
    ziel.mkdir(mode=0o700)
    _gib_der_ablage(ziel, ablage, 0o700)
    return ziel


def _schreibe_dokument(ziel: Path, ablage: Path, name: str, quelle: IO[bytes]) -> None:
    pfad = ziel / name
    deskriptor = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(deskriptor, "wb") as datei:
        shutil.copyfileobj(quelle, datei)
        datei.flush()
        os.fsync(datei.fileno())
    _gib_der_ablage(pfad, ablage, 0o600)


def _beende_verbindungen(admin: psycopg.Connection[TupleRow], datenbank: str) -> None:
    admin.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
        " WHERE datname = %s AND pid <> pg_backend_pid()",
        (datenbank,),
    )


def _benenne_um(admin: psycopg.Connection[TupleRow], von: str, nach: str) -> None:
    _beende_verbindungen(admin, von)
    admin.execute(
        sql.SQL("ALTER DATABASE {} RENAME TO {}").format(sql.Identifier(von), sql.Identifier(nach))
    )


def _loesche_datenbank(admin: psycopg.Connection[TupleRow], datenbank: str) -> None:
    admin.execute(
        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(datenbank))
    )


def _tausche_dateien(ablage: Path, ausgepackt: Path) -> None:
    """Alte Dateien nach ``.vorher``, ausgepackte in die Ablage; bei Fehler zurück."""
    vorher = ablage / VORHER
    shutil.rmtree(vorher, ignore_errors=True)
    vorher.mkdir(mode=0o700)
    alt = [p for p in ablage.iterdir() if not p.is_dir() or p.is_symlink()]
    verschoben_alt: list[Path] = []
    verschoben_neu: list[Path] = []
    try:
        for pfad in alt:
            pfad.rename(vorher / pfad.name)
            verschoben_alt.append(pfad)
        for pfad in sorted(ausgepackt.iterdir()):
            pfad.rename(ablage / pfad.name)
            verschoben_neu.append(pfad)
    except BaseException:
        for pfad in verschoben_neu:
            (ablage / pfad.name).rename(pfad)
        for pfad in verschoben_alt:
            (vorher / pfad.name).rename(pfad)
        raise
    shutil.rmtree(vorher)
    ausgepackt.rmdir()


def _raeume_probe_weg(admin_ziel: URL, pruef: str, ausgepackt: Path | None) -> None:
    with psycopg_verbindung(admin_ziel) as admin:
        _loesche_datenbank(admin, pruef)
    if ausgepackt is not None:
        shutil.rmtree(ausgepackt, ignore_errors=True)


def _zurueckkehrende(live_url: URL, pruef_url: URL) -> list[Rueckkehr]:
    live = erzeuge_engine(live_url)
    pruef = erzeuge_engine(pruef_url)
    try:
        with live.connect() as laufend, pruef.connect() as wiederhergestellt:
            return zurueckkehrende(laufend, wiederhergestellt)
    finally:
        live.dispose()
        pruef.dispose()


def _bereite_umschalten_vor(
    live_url: URL,
    pruef_url: URL,
    *,
    haushalt_id: uuid.UUID,
    handelnder: uuid.UUID,
    zurueck: list[Rueckkehr],
) -> None:
    """Stand aus dem laufenden Bestand übernehmen (``stand.py``), die Wiederherstellung ins
    Audit-Log eintragen (``rueckkehr.py``) und alle Zugänge von Sprachmodellen und
    Zugangsdaten für fremde Dienste löschen, in einer Transaktion der Prüfdatenbank. Eine ältere
    Sicherung bringt so keinen widerrufenen Zugang zurück (Fachkonzept 11.1, M9c, M9j)."""
    live = erzeuge_engine(live_url)
    pruef = erzeuge_engine(pruef_url)
    try:
        with live.connect() as von, pruef.begin() as nach:
            uebernimm_stand(von, nach)
            vermerke(nach, haushalt_id=haushalt_id, handelnder=handelnder, zurueck=zurueck)
            schalte_alle_ab(nach)
    finally:
        live.dispose()
        pruef.dispose()


def stelle_wieder_her(
    datei: Path,
    geheimnis: str,
    *,
    admin_url: str | URL,
    owner_url: str | URL,
    ablage: Path | None,
    nur_pruefen: bool = False,
    nur_schluessel: bool = False,
    zustimmung: Zustimmung | None = None,
) -> Bericht:
    """Sicherung einspielen, prüfen und erst dann umschalten; mit ``nur_pruefen`` nie.

    Brächte die Sicherung Benutzer zurück, die im laufenden Bestand entfernt sind, fragt
    ``zustimmung`` mit ihnen nach; ohne Zustimmung, auch ohne ``zustimmung``, wird nicht
    umgeschaltet (E-56). Die Probe fragt nicht; ihr Bericht nennt sie.

    Mit ``nur_schluessel`` öffnet nur der Wiederherstellungsschlüssel die Sicherung, nicht das
    Passwort. So beweist die Probe im Installer, dass der aufgeschriebene Schlüssel taugt
    (Fachkonzept 11.1).

    Raises:
        SicherungUngueltigError: wenn die Datei keine lesbare Sicherung ist, von einer neueren
            Version stammt oder Dokumente enthält, aber keine Ablage eingerichtet ist.
        GeheimnisFalschError: wenn das Geheimnis keinen Umschlag des Kopfs öffnet.
        PruefungFehlgeschlagenError: mit den Befunden; dann ist nichts umgeschaltet.
            Auch die Probe meldet so ihre Befunde.
        RueckkehrAbgelehntError: wenn entfernte Benutzer zurückkämen und niemand zustimmt;
            dann ist nichts umgeschaltet.
        WerkzeugError: wenn ``pg_restore`` fehlt, zu alt ist oder scheitert.
    """
    # Die Stichprobe geht die verschlüsselten Texte der Module durch (E-62); im Dienst
    # ``werkzeug`` läuft nur der Kern, deshalb meldet er die Module hier an.
    lade_module()
    owner = lies_adresse(owner_url)
    if not owner.database:
        msg = "Die Adresse der Eigentümerrolle nennt keine Datenbank."
        raise ValueError(msg)
    live = owner.database
    pruef = f"{live}_wiederherstellung"
    alt = f"{live}_vorher"

    with oeffne_archiv(datei) as inhalt:
        kopf = inhalt.kopf
        if kopf.revision not in bekannte_revisionen():
            msg = "Die Sicherung stammt von einer neueren Version des Finanzmanagers."
            raise SicherungUngueltigError(msg)
        geoeffnet = _oeffne_dek(kopf, geheimnis, nur_schluessel=nur_schluessel)
        if geoeffnet is None and nur_schluessel:
            msg = (
                "Das ist nicht der Wiederherstellungsschlüssel aus der Zeit der Sicherung."
                " Bitte den aufgeschriebenen Schlüssel prüfen."
            )
            raise GeheimnisFalschError(msg)
        if geoeffnet is None:
            msg = (
                "Weder Passwort noch Wiederherstellungsschlüssel aus der Zeit der Sicherung."
                " Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige"
                " Wiederherstellungsschlüssel."
            )
            raise GeheimnisFalschError(msg)
        dek, handelnder = geoeffnet
        privat = oeffne_privat(kopf.haushalt_id, dek, kopf.privat)
        dump = (
            None
            if privat is None
            else entschluessele(privat, inhalt.datenbank, info(inhalt.kopf_bytes))
        )
        if dump is None:
            raise SicherungUngueltigError(
                "Die Sicherung ist beschädigt: Der Dump lässt sich nicht öffnen."
            )
        if kopf.dokumente and ablage is None:
            msg = "Die Sicherung enthält Dokumente, aber es gibt keine Ablage."
            raise SicherungUngueltigError(msg)
        ausgepackt: Path | None = None
        if ablage is not None:
            ausgepackt = _packe_aus_nach(ablage)
            for dokument_id, quelle in inhalt.dokumente():
                _schreibe_dokument(ausgepackt, ablage, str(dokument_id), quelle)

    admin_ziel = lies_adresse(admin_url)
    try:
        with psycopg_verbindung(admin_ziel) as admin:
            _loesche_datenbank(admin, pruef)
        richte_datenbank_ein(admin_ziel, datenbank=pruef)
        pruef_url = owner.set(database=pruef)
        engine = erzeuge_engine(pruef_url)
        try:
            with engine.connect() as verbindung:
                werkzeuge = pg_werkzeuge(server_hauptversion(verbindung))
            fuehre_aus(
                werkzeuge.pg_restore,
                ["--dbname", pruef, "--single-transaction", "--exit-on-error", "--no-password"],
                pruef_url,
                eingabe=dump,
            )
            with engine.begin() as verbindung:
                command.upgrade(_alembic(verbindung), "head")
            with engine.connect() as verbindung:
                befunde = pruefe_wiederherstellung(verbindung, kopf, dek, ausgepackt)
        finally:
            engine.dispose()
        if befunde:
            raise PruefungFehlgeschlagenError(befunde)
        zurueck = _zurueckkehrende(owner, pruef_url)
        if not nur_pruefen:
            if zurueck and (zustimmung is None or not zustimmung(zurueck)):
                raise RueckkehrAbgelehntError(zurueck)
            _bereite_umschalten_vor(
                owner,
                pruef_url,
                haushalt_id=kopf.haushalt_id,
                handelnder=handelnder,
                zurueck=zurueck,
            )
    except BaseException:
        _raeume_probe_weg(admin_ziel, pruef, ausgepackt)
        raise
    bericht = Bericht(
        revision=kopf.revision,
        dokumente=kopf.dokumente,
        entschluesselt=min(kopf.dokumente, STICHPROBE),
        umgeschaltet=not nur_pruefen,
        zurueck=zurueck,
    )
    if nur_pruefen:
        _raeume_probe_weg(admin_ziel, pruef, ausgepackt)
        return bericht

    with psycopg_verbindung(admin_ziel) as admin:
        _loesche_datenbank(admin, alt)
        _benenne_um(admin, live, alt)
        try:
            _benenne_um(admin, pruef, live)
        except BaseException:
            _benenne_um(admin, alt, live)
            raise
        if ablage is not None and ausgepackt is not None:
            try:
                _tausche_dateien(ablage, ausgepackt)
            except BaseException:
                _benenne_um(admin, live, pruef)
                _benenne_um(admin, alt, live)
                raise
        _loesche_datenbank(admin, alt)
    return bericht
