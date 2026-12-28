# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welches Wertpapier ein Börsenkürzel im Auszug meint (Fachkonzept Kap. 4.5, 5.7; E-74).

Die Zuordnung gehört dem Eigentümer des Wertpapiers und gilt je Vorlage. Kürzel liegen nur
verschlüsselt vor; dass jedes höchstens einmal vorkommt, sichert eine Sperre je Person.
"""

import uuid
from collections import defaultdict
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.geld import EURO
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import lies_texte, setze_texte
from app.module.depot.angaben import Wertpapierangaben
from app.module.depot.db import (
    AUSZUGSKUERZEL,
    AuszugskuerzelZeile,
    Auszugsvorlage,
    DepotVorgang,
    WertpapierZeile,
)
from app.module.depot.depots import eigenes_wertpapier, lege_wertpapier_an
from app.module.depot.fehler import EingabeUngueltigError
from app.module.depot.inhalt import merkmal_von
from app.module.depot.merkmal import kuerzel as kuerzel_im_merkmal

# Namensraum der Advisory-Sperre: 0x4155535A.
_NAMENSRAUM: Final = 1096110938


def _eigene(
    session: Session, person: Person, bund: Schluesselbund, vorlage: Auszugsvorlage
) -> dict[str, AuszugskuerzelZeile]:
    zeilen = session.scalars(
        select(AuszugskuerzelZeile)
        .join(WertpapierZeile, WertpapierZeile.id == AuszugskuerzelZeile.wertpapier_id)
        .where(
            WertpapierZeile.haushalt_id == person.haushalt_id,
            WertpapierZeile.eigentuemer_id == person.benutzer_id,
            AuszugskuerzelZeile.vorlage == vorlage.value,
        )
    )
    ergebnis: dict[str, AuszugskuerzelZeile] = {}
    for zeile in zeilen:
        kuerzel = lies_texte(bund, AUSZUGSKUERZEL, zeile)["kuerzel"]
        if isinstance(kuerzel, str):  # sonst lässt es sich nicht öffnen
            ergebnis[kuerzel] = zeile
    return ergebnis


def zuordnungen(
    session: Session, *, person: Person, bund: Schluesselbund, vorlage: Auszugsvorlage
) -> dict[str, uuid.UUID]:
    """Eigene Wertpapiere je Kürzel."""
    eigene = _eigene(session, person, bund, vorlage)
    return {kuerzel: zeile.wertpapier_id for kuerzel, zeile in eigene.items()}


def waehrungen(
    session: Session, *, person: Person, bund: Schluesselbund, wertpapier_id: uuid.UUID
) -> dict[str, set[str]]:
    """In welchen Währungen die Auszüge die Kürzel dieses Wertpapiers führen, aus den geltenden
    Vorgängen mit Merkmal (E-81). Ein Kürzel ohne solchen Vorgang fehlt.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    zugeordnet = {
        kuerzel
        for vorlage in Auszugsvorlage
        for kuerzel, ziel in zuordnungen(session, person=person, bund=bund, vorlage=vorlage).items()
        if ziel == papier.id
    }
    ergebnis: defaultdict[str, set[str]] = defaultdict(set)
    if not zugeordnet:
        return ergebnis
    for vorgang in session.scalars(
        select(DepotVorgang).where(
            DepotVorgang.wertpapier_id == papier.id,
            DepotVorgang.storniert_am.is_(None),
            DepotVorgang.merkmal.is_not(None),
        )
    ):
        merkmal = merkmal_von(bund, vorgang)
        if merkmal is not None and (kuerzel := kuerzel_im_merkmal(merkmal)) in zugeordnet:
            ergebnis[kuerzel].add(vorgang.fremdwaehrung or EURO)
    return ergebnis


def ordne_zu(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    vorlage: Auszugsvorlage,
    kuerzel: str,
    papier: uuid.UUID | Wertpapierangaben | None,
) -> uuid.UUID | None:
    """Kürzel einem vorhandenen oder neuen Wertpapier zuordnen; ``None`` entfernt die Zuordnung.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
        NichtMoeglichError: siehe ``lege_wertpapier_an``.
        EingabeUngueltigError: wenn das Kürzel leer ist.
    """
    kuerzel = kuerzel.strip()
    if not kuerzel:
        msg = "Das Kürzel fehlt. Sieh dir die Vorschau noch einmal an."
        raise EingabeUngueltigError(msg)
    session.execute(
        select(func.pg_advisory_xact_lock(_NAMENSRAUM, func.hashtext(str(person.benutzer_id))))
    )
    vorhanden = _eigene(session, person, bund, vorlage).get(kuerzel)
    if papier is None:
        if vorhanden is not None:
            session.delete(vorhanden)
            session.flush()
        return None
    if isinstance(papier, Wertpapierangaben):
        ziel = lege_wertpapier_an(session, person=person, bund=bund, angaben=papier)
    else:
        ziel = eigenes_wertpapier(session, person, papier).id
    if vorhanden is not None:
        if vorhanden.wertpapier_id == ziel:
            return ziel
        session.delete(vorhanden)
    zeile = AuszugskuerzelZeile(id=uuid.uuid4(), wertpapier_id=ziel, vorlage=vorlage.value)
    setze_texte(bund, AUSZUGSKUERZEL, zeile, {"kuerzel": kuerzel})
    session.add(zeile)
    session.flush()
    return ziel
