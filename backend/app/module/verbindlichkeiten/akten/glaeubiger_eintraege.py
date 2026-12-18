# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einträge am Gläubiger: Schriftverkehr ohne Akte und seine Dokumente (Fachkonzept Kap. 4.5,
11.1; E-57, E-62; ergänzt E-43).

Ein Schriftverkehr am Gläubiger ist ein Ereignis ``schriftverkehr`` ohne Akte; er wirkt auf
nichts, was das Programm berechnet, auch auf keine Akte dieses Gläubigers. Er gehört dem, der
ihn anlegt; wer ihn sieht, bestimmt ``rechte.eintrag_sichtbar``. Einen Gläubiger, den die
Person nicht sieht, behandeln alle Funktionen wie einen nicht vorhandenen.

Dokumente dürfen für Belege solcher Einträge statt zu einer Akte zu einem Gläubiger gehören
(``glaeubiger_dokument``). Sie gehören wie die Einträge dem, der sie anlegt, und sind sichtbar
wie diese; an der Zuordnung steht der Stand des Schriftstücks (E-60,
``akten.schriftstuecke``). Ablage, Verschlüsselung und Prüfung der Datei macht der Kern
(``app.kern.dokumente``).

Texte und Dateinamen stehen nie in Protokollen, Fehlermeldungen oder im Audit-Log. Wer
Einträge ändert, schreibt ohne Commit; wer Dateien ablegt oder löscht, mit (wie bei den
Dokumenten der Akte).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.kern.dokumente import (
    Ablage,
    Dokument,
    DokumentUnbekanntError,
    lege_dokument_an,
    lies_dokument,
    loesche_dokument,
)
from app.kern.sicherheit import Person, Schluesselbund
from app.module.verbindlichkeiten.akten.anlegen import ereignis_aus
from app.module.verbindlichkeiten.akten.dokumente import Aktendokument
from app.module.verbindlichkeiten.akten.fehler import EreignisUnbekanntError
from app.module.verbindlichkeiten.akten.rechte import eintrag_sichtbar, pruefe_glaeubiger
from app.module.verbindlichkeiten.akten.schriftstuecke import lies_schriftstueck
from app.module.verbindlichkeiten.akten.schriftverkehr import (
    lies_schriftverkehr,
    neuer_schriftverkehr,
    schreibe_angaben,
)
from app.module.verbindlichkeiten.db import EreignisBeleg, EreignisZeile, GlaeubigerDokument
from app.module.verbindlichkeiten.domain import Ereignis, Schriftverkehr


@dataclass(frozen=True, slots=True)
class Glaeubigereintrag:
    """Ein Schriftverkehr am Gläubiger mit entschlüsseltem Text."""

    id: uuid.UUID
    ereignis: Ereignis
    erfasst_am: datetime
    text: str | None
    """``None``: Der Text lässt sich nicht öffnen (E-62)."""


def _eintrag(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, ereignis_id: uuid.UUID
) -> EreignisZeile:
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeile = session.scalars(
        select(EreignisZeile)
        .where(
            EreignisZeile.id == ereignis_id,
            EreignisZeile.glaeubiger_id == glaeubiger_id,
            eintrag_sichtbar(person, EreignisZeile.eigentuemer_id),
        )
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise EreignisUnbekanntError(str(ereignis_id))
    return zeile


def _dokument(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    pruefe_glaeubiger(session, person, glaeubiger_id)
    gefunden = session.scalar(
        select(GlaeubigerDokument.dokument_id).where(
            GlaeubigerDokument.glaeubiger_id == glaeubiger_id,
            GlaeubigerDokument.dokument_id == dokument_id,
            eintrag_sichtbar(person, GlaeubigerDokument.eigentuemer_id),
        )
    )
    if gefunden is None:
        raise DokumentUnbekanntError(str(dokument_id))


def erfasse_schriftverkehr_am_glaeubiger(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    bund: Schluesselbund,
    eintrag: Schriftverkehr,
) -> uuid.UUID:
    """Schriftverkehr am Gläubiger erfassen; er gehört der Person (E-57). Liefert die ID.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeile = neuer_schriftverkehr(
        bund, eintrag, glaeubiger_id=glaeubiger_id, eigentuemer_id=person.benutzer_id
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def aendere_schriftverkehr_am_glaeubiger(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    bund: Schluesselbund,
    eintrag: Schriftverkehr,
) -> None:
    """Alle Angaben eines Schriftverkehrs am Gläubiger ersetzen (E-57).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        EreignisUnbekanntError: wenn sie den Eintrag an diesem Gläubiger nicht sieht.
    """
    schreibe_angaben(_eintrag(session, person, glaeubiger_id, ereignis_id), bund, eintrag)
    session.flush()


def loesche_schriftverkehr_am_glaeubiger(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, ereignis_id: uuid.UUID
) -> None:
    """Schriftverkehr am Gläubiger löschen (E-57); seine Belege lösen sich, die Dokumente
    bleiben am Gläubiger.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        EreignisUnbekanntError: wenn sie den Eintrag an diesem Gläubiger nicht sieht.
    """
    session.delete(_eintrag(session, person, glaeubiger_id, ereignis_id))
    session.flush()


def eintraege_am_glaeubiger(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> list[Glaeubigereintrag]:
    """Die Einträge am Gläubiger, die die Person sieht, nach Datum, Uhrzeit und Erfassung.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeilen = session.scalars(
        select(EreignisZeile).where(
            EreignisZeile.glaeubiger_id == glaeubiger_id,
            eintrag_sichtbar(person, EreignisZeile.eigentuemer_id),
        )
    )
    eintraege = [
        Glaeubigereintrag(
            id=zeile.id,
            ereignis=ereignis_aus(zeile.typ, zeile.datum, zeile.details, uhrzeit=zeile.uhrzeit),
            erfasst_am=zeile.erfasst_am,
            text=None
            if zeile.text is None or zeile.schluesselversion is None
            else lies_schriftverkehr(bund, zeile.id, zeile.schluesselversion, zeile.text),
        )
        for zeile in zeilen
    ]
    return sorted(eintraege, key=_reihenfolge)


def _reihenfolge(e: Glaeubigereintrag) -> tuple[date, time, datetime, str]:
    """Wie die Chronik der Akte: nach Datum, Uhrzeit (ohne zuerst) und Erfassung (E-57)."""
    return (e.ereignis.datum or date.min, e.ereignis.uhrzeit or time.min, e.erfasst_am, str(e.id))


def dokumente_am_glaeubiger(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> list[Aktendokument]:
    """Dokumente am Gläubiger, die die Person sieht, das zuletzt angelegte zuerst, mit den
    sichtbaren Einträgen, die sie belegen, und dem Stand des Schriftstücks (E-60).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeilen = session.execute(
        select(Dokument, GlaeubigerDokument)
        .join(GlaeubigerDokument, GlaeubigerDokument.dokument_id == Dokument.id)
        .where(
            GlaeubigerDokument.glaeubiger_id == glaeubiger_id,
            eintrag_sichtbar(person, GlaeubigerDokument.eigentuemer_id),
        )
        .order_by(Dokument.angelegt_am.desc(), Dokument.id)
    ).all()
    dokumente = [dokument for dokument, _ in zeilen]
    belege: dict[uuid.UUID, list[uuid.UUID]] = {}
    for dokument_id, ereignis_id in session.execute(
        select(EreignisBeleg.dokument_id, EreignisBeleg.ereignis_id)
        .join(EreignisZeile, EreignisZeile.id == EreignisBeleg.ereignis_id)
        .where(
            EreignisBeleg.dokument_id.in_([d.id for d in dokumente]),
            eintrag_sichtbar(person, EreignisZeile.eigentuemer_id),
        )
        .order_by(EreignisBeleg.ereignis_id)
    ):
        belege.setdefault(dokument_id, []).append(ereignis_id)
    ergebnis: list[Aktendokument] = []
    for dokument, zuordnung in zeilen:
        schriftstueck, nicht_lesbar = lies_schriftstueck(zuordnung, bund)
        ergebnis.append(
            Aktendokument(
                dokument,
                tuple(belege.get(dokument.id, ())),
                schriftstueck=schriftstueck,
                bezeichnung_nicht_lesbar=nicht_lesbar,
            )
        )
    return ergebnis


def _belege(session: Session, ereignis_id: uuid.UUID, dokument_id: uuid.UUID) -> None:
    if session.get(EreignisBeleg, (ereignis_id, dokument_id)) is None:
        session.add(EreignisBeleg(ereignis_id=ereignis_id, akte_id=None, dokument_id=dokument_id))
        session.flush()


def lege_glaeubigerdokument_an(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    dek: bytes,
    dateiname: str,
    daten: bytes,
    ereignis_id: uuid.UUID | None = None,
) -> Aktendokument:
    """Dokument ablegen, dem Gläubiger zuordnen und optional als Beleg eines Eintrags; mit
    Commit. Es gehört der Person (E-57).

    Scheitert der Commit, wird die Datei wieder entfernt, damit keine Datei ohne Eintrag bleibt.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        EreignisUnbekanntError: wenn sie den Eintrag an diesem Gläubiger nicht sieht.
        DokumentUngueltigError: bei leerer, zu großer oder nicht erlaubter Datei.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    if ereignis_id is not None:
        _eintrag(session, person, glaeubiger_id, ereignis_id)
    neu = lege_dokument_an(
        session, ablage, haushalt_id=person.haushalt_id, dek=dek, dateiname=dateiname, daten=daten
    )
    try:
        session.add(
            GlaeubigerDokument(
                glaeubiger_id=glaeubiger_id, dokument_id=neu.id, eigentuemer_id=person.benutzer_id
            )
        )
        session.flush()
        if ereignis_id is not None:
            _belege(session, ereignis_id, neu.id)
        session.commit()
    except BaseException:
        session.rollback()
        ablage.loesche(neu.id)
        raise
    return Aktendokument(neu, () if ereignis_id is None else (ereignis_id,))


def ordne_dem_glaeubiger_zu(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    """Abgelegtes Dokument dem Gläubiger zuordnen, ohne Commit; es gehört der Person (E-57,
    Übernahme E-63).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    session.add(
        GlaeubigerDokument(
            glaeubiger_id=glaeubiger_id, dokument_id=dokument_id, eigentuemer_id=person.benutzer_id
        )
    )
    session.flush()


def lies_glaeubigerdokument(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    dek: bytes,
    dokument_id: uuid.UUID,
) -> tuple[Dokument, bytes]:
    """Dokument am Gläubiger mit entschlüsseltem Inhalt.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        DokumentUnbekanntError: wenn sie das Dokument an diesem Gläubiger nicht sieht.
        DokumentBeschaedigtError: wenn die Datei fehlt oder nicht zum Dokument passt.
    """
    _dokument(session, person, glaeubiger_id, dokument_id)
    return lies_dokument(
        session, ablage, haushalt_id=person.haushalt_id, dek=dek, dokument_id=dokument_id
    )


def loesche_glaeubigerdokument(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument endgültig löschen, mit seiner Zuordnung und seinen Belegen (mit Commit).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        DokumentUnbekanntError: wenn sie das Dokument an diesem Gläubiger nicht sieht.
    """
    _dokument(session, person, glaeubiger_id, dokument_id)
    loesche_dokument(session, ablage, haushalt_id=person.haushalt_id, dokument_id=dokument_id)


def fuege_glaeubigerbeleg_hinzu(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument am Gläubiger als weiteren Beleg eines Eintrags; ist es das schon, bleibt alles.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        EreignisUnbekanntError: wenn sie den Eintrag an diesem Gläubiger nicht sieht.
        DokumentUnbekanntError: wenn sie das Dokument an diesem Gläubiger nicht sieht.
    """
    _eintrag(session, person, glaeubiger_id, ereignis_id)
    _dokument(session, person, glaeubiger_id, dokument_id)
    _belege(session, ereignis_id, dokument_id)


def entferne_glaeubigerbeleg(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument als Beleg vom Eintrag lösen; es bleibt am Gläubiger. Ohne Beleg: nichts.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        EreignisUnbekanntError: wenn sie den Eintrag an diesem Gläubiger nicht sieht.
        DokumentUnbekanntError: wenn sie das Dokument an diesem Gläubiger nicht sieht.
    """
    _eintrag(session, person, glaeubiger_id, ereignis_id)
    _dokument(session, person, glaeubiger_id, dokument_id)
    session.execute(
        delete(EreignisBeleg).where(
            EreignisBeleg.ereignis_id == ereignis_id, EreignisBeleg.dokument_id == dokument_id
        )
    )
    session.flush()
