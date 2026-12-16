# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand von Schriftstücken an Akte und Gläubiger speichern und lesen (Fachkonzept Kap. 4.5, 9,
11.1; E-60, E-62).

An der Zuordnung eines Dokuments stehen Bezeichnung, Datum des Schreibens, versendet am und
gegenstandslos. Datei und Inhalt bleiben unveränderlich (E-43); diese Angaben lassen sich
ändern, das Audit-Log hält es fest (E-55).

- An der Akte folgen sie deren Rechten: Ändern ab Stufe ``bearbeiten``; die Stufe prüft die
  Route (``rechte.pruefe_recht``). Auch an einer als irrtümlich angelegt geschlossenen Akte,
  wie Dokumente dort erfasst und gelöscht werden (E-46 sperrt nur Ereignisse, Zahlungen und
  Bestandteile).
- Am Gläubiger ändert sie, wer das Dokument sieht (``rechte.eintrag_sichtbar``), wie die
  übrigen Einträge am Gläubiger (Kap. 11.1).

Die Bezeichnung ist mit dem DEK verschlüsselt (E-62; angemeldet in ``db.texte`` mit dem
Dokument als Zeile). Eine unveränderte Bezeichnung, die schon die aktuelle Schlüsselversion
trägt, behält ihr Chiffrat; so nennt das Audit-Log nur, was sich wirklich geändert hat. Die
Bezeichnung steht nie in Protokollen, Fehlermeldungen oder im Audit-Log.

Alle Funktionen schreiben ohne Commit.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import DokumentUnbekanntError
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, Texttabelle, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError
from app.module.verbindlichkeiten.akten.rechte import eintrag_sichtbar, pruefe_glaeubiger
from app.module.verbindlichkeiten.db import Akte, AkteDokument, GlaeubigerDokument
from app.module.verbindlichkeiten.db.texte import AKTENDOKUMENT, GLAEUBIGERDOKUMENT
from app.module.verbindlichkeiten.domain import Schriftstueck

SPALTE = "bezeichnung"

Zuordnung = AkteDokument | GlaeubigerDokument


def _tabelle(zeile: Zuordnung) -> Texttabelle:
    return AKTENDOKUMENT if isinstance(zeile, AkteDokument) else GLAEUBIGERDOKUMENT


def schreibe_schriftstueck(zeile: Zuordnung, bund: Schluesselbund, angaben: Schriftstueck) -> None:
    """Alle Angaben ersetzen; eine unveränderte Bezeichnung behält ihr Chiffrat."""
    zeile.datum_schreiben = angaben.datum_schreiben
    zeile.versendet_am = angaben.versendet_am
    zeile.gegenstandslos = angaben.gegenstandslos
    tabelle = _tabelle(zeile)
    alte_version = zeile.schluesselversion
    if angaben.bezeichnung is None:
        zeile.bezeichnung = None
        zeile.schluesselversion = None
    elif not (
        alte_version is not None
        and alte_version == bund.version
        and lies_text(bund, tabelle, SPALTE, zeile.dokument_id, alte_version, zeile.bezeichnung)
        == angaben.bezeichnung
    ):
        zeile.bezeichnung = verschluessele_text(
            bund.dek, tabelle, SPALTE, zeile.dokument_id, bund.version, angaben.bezeichnung
        )
        zeile.schluesselversion = bund.version


def lies_schriftstueck(zeile: Zuordnung, bund: Schluesselbund) -> tuple[Schriftstueck, bool]:
    """Die Angaben mit entschlüsselter Bezeichnung und ob sie sich nicht öffnen ließ (E-62)."""
    bezeichnung: str | None = None
    nicht_lesbar = False
    if zeile.schluesselversion is not None:
        gelesen = lies_text(
            bund,
            _tabelle(zeile),
            SPALTE,
            zeile.dokument_id,
            zeile.schluesselversion,
            zeile.bezeichnung,
        )
        if gelesen is NICHT_LESBAR:
            nicht_lesbar = True
        else:
            bezeichnung = gelesen
    angaben = Schriftstueck(
        bezeichnung=bezeichnung,
        datum_schreiben=zeile.datum_schreiben,
        versendet_am=zeile.versendet_am,
        gegenstandslos=zeile.gegenstandslos,
    )
    return angaben, nicht_lesbar


def aendere_schriftstueck_der_akte(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Schriftstueck,
) -> AkteDokument:
    """Stand eines Dokuments der Akte ersetzen (E-60); liefert die Zuordnung.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        DokumentUnbekanntError: wenn das Dokument nicht zur Akte gehört.
    """
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))
    zeile = session.scalars(
        select(AkteDokument)
        .where(AkteDokument.akte_id == akte_id, AkteDokument.dokument_id == dokument_id)
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise DokumentUnbekanntError(str(dokument_id))
    schreibe_schriftstueck(zeile, bund, angaben)
    session.flush()
    return zeile


def aendere_schriftstueck_am_glaeubiger(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    dokument_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Schriftstueck,
) -> GlaeubigerDokument:
    """Stand eines Dokuments am Gläubiger ersetzen (E-60); liefert die Zuordnung.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        DokumentUnbekanntError: wenn sie das Dokument an diesem Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeile = session.scalars(
        select(GlaeubigerDokument)
        .where(
            GlaeubigerDokument.glaeubiger_id == glaeubiger_id,
            GlaeubigerDokument.dokument_id == dokument_id,
            eintrag_sichtbar(person, GlaeubigerDokument.eigentuemer_id),
        )
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise DokumentUnbekanntError(str(dokument_id))
    schreibe_schriftstueck(zeile, bund, angaben)
    session.flush()
    return zeile
