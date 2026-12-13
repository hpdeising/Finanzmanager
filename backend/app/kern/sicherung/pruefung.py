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
   noch nicht neu verschlüsselt sind.

Jeder Befund nennt nur Regel und ID, nie Inhalte (CLAUDE.md, Logs).
"""

import hashlib
import secrets
import uuid
from pathlib import Path
from typing import Final

from sqlalchemy import Connection, select

from app.kern.dokumente.modelle import Dokument
from app.kern.dokumente.verschluesselung import NONCE_LAENGE, TAG_LAENGE, entschluessele
from app.kern.haushalt import Haushalt
from app.kern.ledger.invarianten import pruefe_invarianten
from app.kern.sicherheit.modelle import Schluesselwechsel
from app.kern.sicherheit.schluesselbund import oeffne_alten_dek
from app.kern.sicherung.format import Kopf
from app.kern.sicherung.modelle import Sicherungsschluessel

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
    return befunde
