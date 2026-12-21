# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiedervorlagen an Akte oder Gläubiger speichern und lesen (Fachkonzept Kap. 4.5, 10, 11.1;
E-57, E-62).

Eine Wiedervorlage hängt an genau einer Akte oder genau einem Gläubiger, nie an „irgendeiner“
Akte. Sie gehört dem, der sie anlegt (``eigentuemer_id``).

- An der Akte folgt sie deren Rechten (E-54): Lesen ab Stufe ``lesen``, Anlegen, Ändern und
  Löschen ab Stufe ``bearbeiten``; die Stufe prüft die Route (``rechte.pruefe_recht``). Eine
  als irrtümlich angelegt geschlossene Akte nimmt keine Wiedervorlage an und ändert keine
  (Annahme zu E-46, wie beim Schriftverkehr).
- Am Gläubiger sieht sie, wer den Gläubiger sieht, nach ``rechte.eintrag_sichtbar``; in
  ``haushalt_getrennt`` nur der Eigentümer. Einen Gläubiger oder eine Wiedervorlage, die die
  Person nicht sieht, behandeln alle Funktionen wie nicht vorhanden.

Der Betreff ist lesbar, die Notiz mit dem DEK verschlüsselt (E-62; angemeldet in
``db.texte``). Eine unveränderte Notiz, die schon die aktuelle Schlüsselversion trägt, behält
beim Ändern ihr Chiffrat; so nennt das Audit-Log nur, was sich wirklich geändert hat (E-55).
Betreff und Notiz stehen nie in Protokollen, Fehlermeldungen oder im Audit-Log.

Alle Funktionen schreiben ohne Commit.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import Select, case, exists, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.akten.aktenzeichen import aktenzeichen_der_akten, erstes_zeichen
from app.module.verbindlichkeiten.akten.fehler import (
    AkteUnbekanntError,
    WiedervorlageUnbekanntError,
)
from app.module.verbindlichkeiten.akten.irrtuemlich import pruefe_offen
from app.module.verbindlichkeiten.akten.rechte import (
    eintrag_sichtbar,
    glaeubiger_sichtbar,
    pruefe_glaeubiger,
    sichtbar,
)
from app.module.verbindlichkeiten.db import Akte, EreignisZeile, Glaeubiger, WiedervorlageZeile
from app.module.verbindlichkeiten.db.texte import WIEDERVORLAGE
from app.module.verbindlichkeiten.domain import (
    Ereignistyp,
    Stelle,
    Wiedervorlage,
    Wiedervorlagekategorie,
)

SPALTE = "notiz"


@dataclass(frozen=True, slots=True)
class Wiedervorlagedaten:
    """Eine Wiedervorlage mit entschlüsselter Notiz."""

    id: uuid.UUID
    wiedervorlage: Wiedervorlage
    eigentuemer_id: uuid.UUID
    angelegt_am: datetime
    notiz_nicht_lesbar: bool
    """Die Notiz lässt sich nicht öffnen (E-62); ``wiedervorlage.notiz`` ist dann ``None``."""


@dataclass(frozen=True, slots=True)
class OffeneWiedervorlage:
    """Eine offene Wiedervorlage für das Dashboard, ohne Notiz (Kap. 10)."""

    id: uuid.UUID
    betreff: str
    kategorie: Wiedervorlagekategorie
    faellig_am: date
    akte_id: uuid.UUID | None
    aktenzeichen: str | None
    """Das zuerst erfasste Aktenzeichen des Gläubigers an der Akte, wie in den Listen."""
    glaeubiger_id: uuid.UUID
    """Der Gläubiger der Akte oder der, an dem die Wiedervorlage hängt."""
    glaeubiger_name: str


def _schreibe(zeile: WiedervorlageZeile, bund: Schluesselbund, angaben: Wiedervorlage) -> None:
    zeile.betreff = angaben.betreff
    zeile.kategorie = angaben.kategorie.value
    zeile.faellig_am = angaben.faellig_am
    zeile.erledigt_am = angaben.erledigt_am
    alte_version = zeile.schluesselversion
    if angaben.notiz is None:
        zeile.notiz = None
        zeile.schluesselversion = None
    elif not (
        alte_version is not None
        and alte_version == bund.version
        and lies_text(bund, WIEDERVORLAGE, SPALTE, zeile.id, alte_version, zeile.notiz)
        == angaben.notiz
    ):
        zeile.notiz = verschluessele_text(
            bund.dek, WIEDERVORLAGE, SPALTE, zeile.id, bund.version, angaben.notiz
        )
        zeile.schluesselversion = bund.version


def _daten(zeile: WiedervorlageZeile, bund: Schluesselbund) -> Wiedervorlagedaten:
    notiz: str | None = None
    nicht_lesbar = False
    if zeile.schluesselversion is not None:
        gelesen = lies_text(
            bund, WIEDERVORLAGE, SPALTE, zeile.id, zeile.schluesselversion, zeile.notiz
        )
        if gelesen is NICHT_LESBAR:
            nicht_lesbar = True
        else:
            notiz = gelesen
    return Wiedervorlagedaten(
        id=zeile.id,
        wiedervorlage=Wiedervorlage(
            betreff=zeile.betreff,
            kategorie=Wiedervorlagekategorie(zeile.kategorie),
            faellig_am=zeile.faellig_am,
            erledigt_am=zeile.erledigt_am,
            notiz=notiz,
        ),
        eigentuemer_id=zeile.eigentuemer_id,
        angelegt_am=zeile.angelegt_am,
        notiz_nicht_lesbar=nicht_lesbar,
    )


def _reihenfolge(abfrage: Select[WiedervorlageZeile]) -> Select[WiedervorlageZeile]:
    """Offene zuerst nach Fälligkeit, danach die erledigten, zuletzt erledigte oben."""
    return abfrage.order_by(
        WiedervorlageZeile.erledigt_am.is_not(None),
        case(
            (WiedervorlageZeile.erledigt_am.is_(None), WiedervorlageZeile.faellig_am),
        ),
        WiedervorlageZeile.erledigt_am.desc(),
        WiedervorlageZeile.angelegt_am,
        WiedervorlageZeile.id,
    )


def _neu(
    session: Session,
    bund: Schluesselbund,
    angaben: Wiedervorlage,
    *,
    person: Person,
    akte_id: uuid.UUID | None = None,
    glaeubiger_id: uuid.UUID | None = None,
) -> uuid.UUID:
    zeile = WiedervorlageZeile(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Notiz, deshalb vor dem Speichern
        haushalt_id=person.haushalt_id,
        akte_id=akte_id,
        glaeubiger_id=glaeubiger_id,
        eigentuemer_id=person.benutzer_id,
    )
    _schreibe(zeile, bund, angaben)
    session.add(zeile)
    session.flush()
    return zeile.id


# --- An der Akte --------------------------------------------------------------------------------


def _pruefe_akte(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> None:
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))


def _an_der_akte(
    session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, wiedervorlage_id: uuid.UUID
) -> WiedervorlageZeile:
    zeile = session.scalars(
        select(WiedervorlageZeile)
        .where(
            WiedervorlageZeile.id == wiedervorlage_id,
            WiedervorlageZeile.akte_id == akte_id,
            WiedervorlageZeile.haushalt_id == haushalt_id,
        )
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise WiedervorlageUnbekanntError(str(wiedervorlage_id))
    return zeile


def lege_wiedervorlage_an_der_akte_an(
    session: Session,
    *,
    person: Person,
    akte_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Wiedervorlage,
) -> uuid.UUID:
    """Wiedervorlage an der Akte anlegen; sie gehört der Person (E-57). Liefert die ID.

    Die Stufe ``bearbeiten`` prüft der Aufrufer.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    _pruefe_akte(session, person.haushalt_id, akte_id)
    pruefe_offen(session, akte_id)
    return _neu(session, bund, angaben, person=person, akte_id=akte_id)


def wiedervorlagen_der_akte(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, bund: Schluesselbund
) -> list[Wiedervorlagedaten]:
    """Alle Wiedervorlagen der Akte, offene nach Fälligkeit zuerst (E-57).

    Die Stufe ``lesen`` prüft der Aufrufer.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    zeilen = session.scalars(
        _reihenfolge(select(WiedervorlageZeile).where(WiedervorlageZeile.akte_id == akte_id))
    )
    return [_daten(zeile, bund) for zeile in zeilen]


def offene_der_akte(session: Session, *, akte_id: uuid.UUID) -> list[tuple[str, date]]:
    """Betreff und Fälligkeit der offenen Wiedervorlagen der Akte, nach Fälligkeit (E-57).

    Ohne Notiz, für den Kopf der Aktenseite; Haushalt und Stufe ``lesen`` prüft der Aufrufer.
    """
    zeilen = session.execute(
        select(WiedervorlageZeile.betreff, WiedervorlageZeile.faellig_am)
        .where(
            WiedervorlageZeile.akte_id == akte_id,
            WiedervorlageZeile.erledigt_am.is_(None),
        )
        .order_by(
            WiedervorlageZeile.faellig_am, WiedervorlageZeile.angelegt_am, WiedervorlageZeile.id
        )
    ).all()
    return [(betreff, faellig_am) for betreff, faellig_am in zeilen]


def aendere_wiedervorlage_der_akte(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Wiedervorlage,
) -> None:
    """Alle Angaben einer Wiedervorlage der Akte ersetzen, auch erledigen (E-57).

    Raises:
        WiedervorlageUnbekanntError: wenn sie nicht zu dieser Akte gehört.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    zeile = _an_der_akte(session, haushalt_id, akte_id, wiedervorlage_id)
    pruefe_offen(session, akte_id)
    _schreibe(zeile, bund, angaben)
    session.flush()


def loesche_wiedervorlage_der_akte(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, wiedervorlage_id: uuid.UUID
) -> None:
    """Eine falsch angelegte Wiedervorlage der Akte löschen (E-57); sonst wird sie erledigt.

    Raises:
        WiedervorlageUnbekanntError: wenn sie nicht zu dieser Akte gehört.
        AkteGesperrtError: wenn die Akte als irrtümlich angelegt geschlossen ist (E-46).
    """
    zeile = _an_der_akte(session, haushalt_id, akte_id, wiedervorlage_id)
    pruefe_offen(session, akte_id)
    session.delete(zeile)
    session.flush()


# --- Am Gläubiger -------------------------------------------------------------------------------


def _am_glaeubiger(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, wiedervorlage_id: uuid.UUID
) -> WiedervorlageZeile:
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeile = session.scalars(
        select(WiedervorlageZeile)
        .where(
            WiedervorlageZeile.id == wiedervorlage_id,
            WiedervorlageZeile.glaeubiger_id == glaeubiger_id,
            eintrag_sichtbar(person, WiedervorlageZeile.eigentuemer_id),
        )
        .with_for_update()
    ).one_or_none()
    if zeile is None:
        raise WiedervorlageUnbekanntError(str(wiedervorlage_id))
    return zeile


def lege_wiedervorlage_am_glaeubiger_an(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Wiedervorlage,
) -> uuid.UUID:
    """Wiedervorlage am Gläubiger anlegen; sie gehört der Person (E-57). Liefert die ID.

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    return _neu(session, bund, angaben, person=person, glaeubiger_id=glaeubiger_id)


def wiedervorlagen_am_glaeubiger(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, bund: Schluesselbund
) -> list[Wiedervorlagedaten]:
    """Die Wiedervorlagen am Gläubiger, die die Person sieht; offene nach Fälligkeit zuerst.

    Wiedervorlagen an Akten dieses Gläubigers gehören nicht dazu (E-57).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
    """
    pruefe_glaeubiger(session, person, glaeubiger_id)
    zeilen = session.scalars(
        _reihenfolge(
            select(WiedervorlageZeile).where(
                WiedervorlageZeile.glaeubiger_id == glaeubiger_id,
                eintrag_sichtbar(person, WiedervorlageZeile.eigentuemer_id),
            )
        )
    )
    return [_daten(zeile, bund) for zeile in zeilen]


def aendere_wiedervorlage_am_glaeubiger(
    session: Session,
    *,
    person: Person,
    glaeubiger_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    bund: Schluesselbund,
    angaben: Wiedervorlage,
) -> None:
    """Alle Angaben einer Wiedervorlage am Gläubiger ersetzen, auch erledigen (E-57).

    Wer sie sieht, darf sie ändern (Annahme wie bei den Einträgen am Gläubiger).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        WiedervorlageUnbekanntError: wenn sie die Wiedervorlage an diesem Gläubiger nicht sieht.
    """
    _schreibe(_am_glaeubiger(session, person, glaeubiger_id, wiedervorlage_id), bund, angaben)
    session.flush()


def loesche_wiedervorlage_am_glaeubiger(
    session: Session, *, person: Person, glaeubiger_id: uuid.UUID, wiedervorlage_id: uuid.UUID
) -> None:
    """Eine falsch angelegte Wiedervorlage am Gläubiger löschen (E-57).

    Raises:
        GlaeubigerUnbekanntError: wenn die Person den Gläubiger nicht sieht.
        WiedervorlageUnbekanntError: wenn sie die Wiedervorlage an diesem Gläubiger nicht sieht.
    """
    session.delete(_am_glaeubiger(session, person, glaeubiger_id, wiedervorlage_id))
    session.flush()


# --- Dashboard ----------------------------------------------------------------------------------


def offene_wiedervorlagen(session: Session, person: Person) -> list[OffeneWiedervorlage]:
    """Offene Wiedervorlagen an Akten und Gläubigern, die die Person sieht (Kap. 10, E-57).

    Sortiert nach Fälligkeit, überfällige oben. Wiedervorlagen einer als irrtümlich angelegt
    geschlossenen Akte fehlen (E-46). Ohne Notiz: Das Dashboard braucht den DEK nicht.
    """
    irrtuemlich = exists().where(
        EreignisZeile.akte_id == Akte.id,
        EreignisZeile.typ == Ereignistyp.AKTE_IRRTUEMLICH.value,
    )
    an_akten = session.execute(
        select(WiedervorlageZeile, Glaeubiger.id, Glaeubiger.name)
        .join(Akte, Akte.id == WiedervorlageZeile.akte_id)
        .join(Glaeubiger, Glaeubiger.id == Akte.glaeubiger_id)
        .where(WiedervorlageZeile.erledigt_am.is_(None), sichtbar(person), ~irrtuemlich)
    ).all()
    am_glaeubiger = session.execute(
        select(WiedervorlageZeile, Glaeubiger.id, Glaeubiger.name)
        .join(Glaeubiger, Glaeubiger.id == WiedervorlageZeile.glaeubiger_id)
        .where(
            WiedervorlageZeile.erledigt_am.is_(None),
            glaeubiger_sichtbar(person),
            eintrag_sichtbar(person, WiedervorlageZeile.eigentuemer_id),
        )
    ).all()
    zeichen = aktenzeichen_der_akten(
        session, {zeile.akte_id for zeile, _, _ in an_akten if zeile.akte_id is not None}
    )
    offene = [
        OffeneWiedervorlage(
            id=zeile.id,
            betreff=zeile.betreff,
            kategorie=Wiedervorlagekategorie(zeile.kategorie),
            faellig_am=zeile.faellig_am,
            akte_id=zeile.akte_id,
            aktenzeichen=(
                erstes_zeichen(zeichen.get(zeile.akte_id, ()), Stelle.GLAEUBIGER)
                if zeile.akte_id is not None
                else None
            ),
            glaeubiger_id=glaeubiger_id,
            glaeubiger_name=name,
        )
        for zeile, glaeubiger_id, name in [*an_akten, *am_glaeubiger]
    ]
    return sorted(offene, key=lambda w: (w.faellig_am, w.betreff, str(w.id)))
