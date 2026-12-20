# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüflauf einer Wiederherstellung, bevor sie umschaltet (Fachkonzept 11.1, E-44).

Geprüft wird die eingespielte Prüfdatenbank zusammen mit den ausgepackten Dokumentdateien:

1. Invarianten des Buchungskerns (``app.kern.ledger.invarianten``).
2. Haushalt und Sicherungsschlüssel stimmen mit dem Kopf der Sicherung überein.
3. Abgleich Dokumente ↔ Dateien: zu jeder Zeile genau eine Datei passender Größe, keine Datei
   ohne Zeile.
4. Stichprobe: Bis zu ``STICHPROBE`` zufällig gewählte Dokumente werden mit dem DEK
   entschlüsselt; Tag, Größe und SHA-256 müssen stimmen. Entstand die Sicherung während eines
   Schlüsselwechsels (E-52), öffnet der alte DEK aus ``schluesselwechsel`` die Dokumente, die
   noch nicht neu verschlüsselt sind. Dazu kommen bis zu ``texte.STICHPROBE`` zufällig gewählte
   Texte aus den Tabellen, die Module beim Kern angemeldet haben (E-62); jeder muss sich öffnen
   lassen. Dafür müssen die Module geladen sein (``app.kern.module``).
5. Umschläge aller aktiven Benutzer (E-56): Der Kopf trägt genau die Umschläge aus der
   Datenbank, jeder aktive Benutzer hat einen für sein Passwort, und wer seinen privaten
   Schlüssel umschlossen hat, hat einen HPKE-Umschlag des DEK der neuesten Schlüsselversion.
   Geöffnet wird dabei nur der Umschlag dessen, der wiederherstellt; die der anderen öffnet
   nur ihr eigenes Geheimnis. So zeigt die Prüfung, dass jeder Benutzer der Sicherung sie und
   danach den Finanzmanager öffnen kann, soweit das ohne sein Geheimnis prüfbar ist.

Jeder Befund nennt nur Regel und ID, nie Inhalte (CLAUDE.md, Logs).
"""

import hashlib
import secrets
import uuid
from pathlib import Path
from typing import Final

from sqlalchemy import Connection, func, select

from app.kern.dokumente.modelle import Dokument
from app.kern.dokumente.verschluesselung import NONCE_LAENGE, TAG_LAENGE, entschluessele
from app.kern.haushalt import Haushalt
from app.kern.ledger.invarianten import pruefe_invarianten
from app.kern.sicherheit.modelle import (
    Benutzer,
    DekUmschlag,
    SchluesselUmschlag,
    Schluesselwechsel,
)
from app.kern.sicherheit.schluesselbund import oeffne_alten_dek
from app.kern.sicherung.format import Kopf, UmschlagKopf
from app.kern.sicherung.modelle import Sicherungsschluessel
from app.kern.texte import stichprobe as stichprobe_texte

STICHPROBE: Final = 5
_ZUSCHLAG: Final = NONCE_LAENGE + TAG_LAENGE


def _stichprobe(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(ids) <= STICHPROBE:
        return ids
    return secrets.SystemRandom().sample(ids, STICHPROBE)


def _schluessel(verbindung: Connection, haushalt_id: uuid.UUID, dek: bytes) -> dict[int, bytes]:
    """DEK je Schlüsselversion, die es in der Sicherung gibt; ohne Wechsel leer."""
    wechsel = verbindung.execute(
        select(Schluesselwechsel).where(
            Schluesselwechsel.haushalt_id == haushalt_id, Schluesselwechsel.beendet_am.is_(None)
        )
    ).one_or_none()
    if wechsel is None:
        return {}
    alter = oeffne_alten_dek(
        haushalt_id=haushalt_id,
        dek=dek,
        alte_version=wechsel.alte_version,
        neue_version=wechsel.neue_version,
        alter_dek=wechsel.alter_dek,
    )
    schluessel = {wechsel.neue_version: dek}
    if alter is not None:
        schluessel[wechsel.alte_version] = alter
    return schluessel


def pruefe_umschlaege(verbindung: Connection, kopf: Kopf) -> list[str]:
    """Umschläge aller aktiven Benutzer gegen den Kopf und die Schlüsselversion (E-56)."""
    befunde: list[str] = []
    aktiv = set(
        verbindung.execute(
            select(Benutzer.id).where(
                Benutzer.haushalt_id == kopf.haushalt_id, Benutzer.deaktiviert_am.is_(None)
            )
        ).scalars()
    )
    # Je Benutzer und Art in derselben Form wie im Kopf; was der Kopf nicht trägt (etwa
    # ``umschlossen_am`` oder den Umschlag eines Sprachmodells, M9c), zählt nicht. Zugänge von
    # Sprachmodellen schaltet die Wiederherstellung ohnehin ab.
    in_der_datenbank = {
        (u.benutzer_id, u.art): UmschlagKopf.model_validate(u, from_attributes=True)
        for u in verbindung.execute(
            select(SchluesselUmschlag).where(
                SchluesselUmschlag.benutzer_id.in_(aktiv), SchluesselUmschlag.art != "sprachmodell"
            )
        )
    }
    im_kopf = {(u.benutzer_id, u.art): u for u in kopf.umschlaege}
    abweichend = {
        benutzer_id
        for benutzer_id, art in in_der_datenbank.keys() | im_kopf.keys()
        if in_der_datenbank.get((benutzer_id, art)) != im_kopf.get((benutzer_id, art))
    }
    for benutzer_id in sorted(abweichend):
        befunde.append(f"Die Umschläge des Benutzers {benutzer_id} passen nicht zum Kopf.")
    mit_passwort = {benutzer_id for benutzer_id, art in in_der_datenbank if art == "passwort"}
    for benutzer_id in sorted(aktiv - mit_passwort):
        befunde.append(f"Der Benutzer {benutzer_id} hat keinen Umschlag für sein Passwort.")

    zustellungen = {
        (d.benutzer_id, d.schluesselversion): d.umschlag
        for d in verbindung.execute(select(DekUmschlag).where(DekUmschlag.benutzer_id.in_(aktiv)))
    }
    if zustellungen != {
        (d.benutzer_id, d.schluesselversion): d.umschlag for d in kopf.dek_umschlaege
    }:
        befunde.append("Die Umschläge des DEK passen nicht zum Kopf.")
    neueste = verbindung.execute(
        select(func.max(DekUmschlag.schluesselversion))
        .join(Benutzer, Benutzer.id == DekUmschlag.benutzer_id)
        .where(Benutzer.haushalt_id == kopf.haushalt_id)
    ).scalar_one()
    mit_privat = {u.benutzer_id for u in in_der_datenbank.values() if u.inhalt == "privat"}
    zugestellt = {benutzer_id for benutzer_id, version in zustellungen if version == neueste}
    for benutzer_id in sorted(mit_privat - zugestellt):
        befunde.append(
            f"Dem Benutzer {benutzer_id} fehlt der Umschlag des DEK der neuesten Schlüsselversion."
        )
    return befunde


def pruefe_wiederherstellung(
    verbindung: Connection, kopf: Kopf, dek: bytes, dateien: Path | None
) -> list[str]:
    """Befunde des Prüflaufs; leer heißt: umschalten erlaubt."""
    befunde = [
        f"Invariante {v.regel} verletzt: Buchung {v.buchung_id}"
        for v in pruefe_invarianten(verbindung)
    ]

    haushalte = list(verbindung.execute(select(Haushalt.id)).scalars())
    if haushalte != [kopf.haushalt_id]:
        befunde.append("Der Haushalt der Datenbank passt nicht zum Kopf der Sicherung.")
    oeffentlich = verbindung.execute(
        select(Sicherungsschluessel.oeffentlich).where(
            Sicherungsschluessel.haushalt_id == kopf.haushalt_id
        )
    ).scalar_one_or_none()
    if oeffentlich != kopf.sicherungsschluessel:
        befunde.append("Der Sicherungsschlüssel der Datenbank passt nicht zum Kopf.")

    zeilen = {
        z.id: z
        for z in verbindung.execute(
            select(Dokument.id, Dokument.groesse, Dokument.sha256, Dokument.schluesselversion)
        )
    }
    vorhanden: dict[uuid.UUID, Path] = {}
    if dateien is not None:
        for pfad in dateien.iterdir():
            try:
                vorhanden[uuid.UUID(pfad.name)] = pfad
            except ValueError:
                befunde.append("In den ausgepackten Dokumenten liegt eine fremde Datei.")
    for dokument_id in sorted(zeilen.keys() - vorhanden.keys()):
        befunde.append(f"Zum Dokument {dokument_id} fehlt die Datei.")
    for dokument_id in sorted(vorhanden.keys() - zeilen.keys()):
        befunde.append(f"Die Datei {dokument_id} gehört zu keinem Dokument.")
    gemeinsam = sorted(zeilen.keys() & vorhanden.keys())
    for dokument_id in gemeinsam:
        if vorhanden[dokument_id].stat().st_size != zeilen[dokument_id].groesse + _ZUSCHLAG:
            befunde.append(f"Die Datei des Dokuments {dokument_id} hat die falsche Größe.")

    schluessel = _schluessel(verbindung, kopf.haushalt_id, dek)
    for dokument_id in _stichprobe(gemeinsam):
        zeile = zeilen[dokument_id]
        klartext = entschluessele(
            schluessel.get(zeile.schluesselversion, dek),
            dokument_id,
            zeile.schluesselversion,
            vorhanden[dokument_id].read_bytes(),
        )
        if (
            klartext is None
            or len(klartext) != zeile.groesse
            or hashlib.sha256(klartext).digest() != zeile.sha256
        ):
            befunde.append(f"Das Dokument {dokument_id} lässt sich nicht richtig entschlüsseln.")
    befunde.extend(
        stichprobe_texte(verbindung, kopf.haushalt_id, lambda version: schluessel.get(version, dek))
    )
    befunde.extend(pruefe_umschlaege(verbindung, kopf))
    return befunde
