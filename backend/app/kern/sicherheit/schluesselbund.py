# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselversionen des Haushaltsschlüssels (Fachkonzept 11.1, E-52).

Jedes Dokument und jeder mit dem DEK verschlüsselte Datensatz trägt die Schlüsselversion, mit
der er verschlüsselt ist. Geschrieben wird immer mit der aktuellen Version. Während eines
Schlüsselwechsels gibt es zwei: Die neue ist die aktuelle, die alte steht umschlossen mit dem
neuen DEK in ``schluesselwechsel``, bis alles neu verschlüsselt ist. Wer den neuen DEK hat,
liest also beide.

Die aktuelle Version ist die höchste, die ein Benutzer des Haushalts zugestellt bekommen hat;
ohne Zustellung (vor der ersten Anmeldung nach dem Update auf M9a) ist es die erste.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.modelle import Benutzer, DekUmschlag, Schluesselwechsel
from app.kern.sicherheit.schluessel import ERSTE_SCHLUESSELVERSION, oeffne, umschliesse


@dataclass(frozen=True, slots=True)
class Schluesselbund:
    """DEK der aktuellen Version und, während eines Wechsels, der alte DEK."""

    version: int
    dek: bytes = field(repr=False)
    alte_version: int | None = None
    alter_dek: bytes | None = field(default=None, repr=False)

    def dek_fuer(self, version: int) -> bytes | None:
        """DEK einer Schlüsselversion; ``None``, wenn es sie hier nicht gibt."""
        if version == self.version:
            return self.dek
        if version == self.alte_version:
            return self.alter_dek
        return None


def zusatzdaten_alter_dek(haushalt_id: uuid.UUID, alte_version: int, neue_version: int) -> bytes:
    return f"finanzmanager/schluesselwechsel/{haushalt_id}/{alte_version}/{neue_version}".encode(
        "ascii"
    )


def umschliesse_alten_dek(
    *, haushalt_id: uuid.UUID, neuer_dek: bytes, alter_dek: bytes, alte_version: int
) -> bytes:
    """Alten DEK mit dem neuen umschließen (AES-256-GCM), solange der Wechsel läuft."""
    return umschliesse(
        neuer_dek, alter_dek, zusatzdaten_alter_dek(haushalt_id, alte_version, alte_version + 1)
    )


def oeffne_alten_dek(
    *,
    haushalt_id: uuid.UUID,
    dek: bytes,
    alte_version: int,
    neue_version: int,
    alter_dek: bytes | None,
) -> bytes | None:
    """Alten DEK eines laufenden Wechsels; ``None``, wenn ``dek`` nicht der neue ist."""
    if alter_dek is None:
        return None
    return oeffne(dek, alter_dek, zusatzdaten_alter_dek(haushalt_id, alte_version, neue_version))


def laufender_wechsel(
    session: Session, haushalt_id: uuid.UUID, *, sperren: bool = False
) -> Schluesselwechsel | None:
    abfrage = select(Schluesselwechsel).where(
        Schluesselwechsel.haushalt_id == haushalt_id, Schluesselwechsel.beendet_am.is_(None)
    )
    if sperren:
        abfrage = abfrage.with_for_update()
    return session.scalars(abfrage).one_or_none()


def aktuelle_schluesselversion(session: Session, haushalt_id: uuid.UUID) -> int:
    """Höchste zugestellte Schlüsselversion im Haushalt; ohne Zustellung die erste."""
    hoechste = session.scalar(
        select(func.max(DekUmschlag.schluesselversion))
        .join(Benutzer, Benutzer.id == DekUmschlag.benutzer_id)
        .where(Benutzer.haushalt_id == haushalt_id)
    )
    return ERSTE_SCHLUESSELVERSION if hoechste is None else hoechste


def schluesselbund(session: Session, haushalt_id: uuid.UUID, dek: bytes) -> Schluesselbund:
    """Schlüsselbund zum DEK einer Sitzung; während eines Wechsels mit dem alten DEK."""
    version = aktuelle_schluesselversion(session, haushalt_id)
    wechsel = laufender_wechsel(session, haushalt_id)
    if wechsel is None or wechsel.neue_version != version:
        return Schluesselbund(version=version, dek=dek)
    return Schluesselbund(
        version=version,
        dek=dek,
        alte_version=wechsel.alte_version,
        alter_dek=oeffne_alten_dek(
            haushalt_id=haushalt_id,
            dek=dek,
            alte_version=wechsel.alte_version,
            neue_version=wechsel.neue_version,
            alter_dek=wechsel.alter_dek,
        ),
    )


def schluesselbund_des_benutzers(
    session: Session, benutzer_id: uuid.UUID, dek: bytes
) -> Schluesselbund:
    haushalt_id = session.get_one(Benutzer, benutzer_id).haushalt_id
    return schluesselbund(session, haushalt_id, dek)
