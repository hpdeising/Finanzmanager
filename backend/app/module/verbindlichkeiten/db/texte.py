# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62).

Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen diese Liste durch.

- ``akte``: Rechtsgrund, Notiz und Einschätzung der Akte (E-57), eine Schlüsselversion für
  alle drei.
- ``glaeubiger``: die Notiz am Gläubiger (E-57). Ihr Nachtrag überträgt beim Zugang mit dem
  DEK die freien Felder aus der Zeit vor M9b in die Notiz (``db.altangaben``).
- ``vertreter``: die Notiz am Vertreter (E-59).
- ``ereignis``: der Text eines Schriftverkehrs (E-57). Er gehört zum Haushalt seiner Akte oder,
  am Gläubiger, zu dem des Gläubigers.
- ``wiedervorlage``: die Notiz einer Wiedervorlage (E-57); der Betreff bleibt lesbar.
- ``akte_dokument`` und ``glaeubiger_dokument``: die Bezeichnung eines Schriftstücks (E-60).
  Beide Tabellen haben einen zusammengesetzten Primärschlüssel; die Zeile kennzeichnet das
  Dokument, das je Tabelle höchstens einmal vorkommt und sich nie ändert.
- ``absender``: der gemerkte Absender der Schreiben (Kap. 9, E-47), eine Zeile je Benutzer.
  Bestand aus der Zeit vor E-62 ist mit dem Zweck
  ``verbindlichkeiten/absender/<Benutzer>/<Version>`` verschlüsselt, ohne Spalte in den
  Zusatzdaten; er bleibt lesbar und kommt beim nächsten Merken oder Schlüsselwechsel ins neue
  Format.
- ``vorschlag``: der Inhalt eines Vorschlags eines Sprachmodells (M9c, E-64), eine Zeile je
  Vorschlag; er gehört zum Haushalt der Zeile.
- ``auslesung``: die geprüften Werte eines ausgelesenen Schreibens (M9e, E-67); sie gehören zum
  Haushalt der Zeile.
- ``chat_nachricht``: Nachrichten und Antworten im Chat in der Akte (M9d, E-66); sie gehören zum
  Haushalt ihres Gesprächs.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Benutzer, Schluesselbund
from app.kern.texte import REGISTER, Texttabelle
from app.module.verbindlichkeiten.db.altangaben import uebertrage_altangaben
from app.module.verbindlichkeiten.db.modelle import (
    AKTENTEXTE,
    EREIGNISTEXTE,
    GLAEUBIGERTEXTE,
    SCHRIFTSTUECKTEXTE,
    VERTRETERTEXTE,
    WIEDERVORLAGETEXTE,
    Absender,
    Akte,
    AkteDokument,
    AuslesungZeile,
    ChatGespraech,
    ChatNachricht,
    EreignisZeile,
    Glaeubiger,
    GlaeubigerDokument,
    Vertreter,
    Vorschlag,
    WiedervorlageZeile,
)


def _absender_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Absender.benutzer_id.in_(select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id))


def _akte_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Akte.haushalt_id == haushalt_id


def _ereignis_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return or_(
        EreignisZeile.akte_id.in_(select(Akte.id).where(Akte.haushalt_id == haushalt_id)),
        EreignisZeile.glaeubiger_id.in_(
            select(Glaeubiger.id).where(Glaeubiger.haushalt_id == haushalt_id)
        ),
    )


def _aktendokument_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return AkteDokument.akte_id.in_(select(Akte.id).where(Akte.haushalt_id == haushalt_id))


def _glaeubigerdokument_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return GlaeubigerDokument.glaeubiger_id.in_(
        select(Glaeubiger.id).where(Glaeubiger.haushalt_id == haushalt_id)
    )


def _glaeubiger_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Glaeubiger.haushalt_id == haushalt_id


def _vertreter_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Vertreter.haushalt_id == haushalt_id


def _wiedervorlage_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return WiedervorlageZeile.haushalt_id == haushalt_id


def _vorschlag_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Vorschlag.haushalt_id == haushalt_id


def _auslesung_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return AuslesungZeile.haushalt_id == haushalt_id


def _chat_nachricht_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ChatNachricht.gespraech_id.in_(
        select(ChatGespraech.id).where(ChatGespraech.haushalt_id == haushalt_id)
    )


def _glaeubiger_nachtrag(session: Session, haushalt_id: uuid.UUID, bund: Schluesselbund) -> None:
    uebertrage_altangaben(session, haushalt_id, bund, tabelle=GLAEUBIGER)


def _absender_altes_format(zeile: str, version: int) -> str:
    return f"verbindlichkeiten/absender/{zeile}/{version}"


AKTE: Final = Texttabelle(
    kennung="verbindlichkeiten.akte",
    modell=Akte,
    spalten=tuple(AKTENTEXTE),
    haushalt=_akte_im_haushalt,
)

GLAEUBIGER: Final = Texttabelle(
    kennung="verbindlichkeiten.glaeubiger",
    modell=Glaeubiger,
    spalten=tuple(GLAEUBIGERTEXTE),
    haushalt=_glaeubiger_im_haushalt,
    nachtrag=_glaeubiger_nachtrag,
)

VERTRETER: Final = Texttabelle(
    kennung="verbindlichkeiten.vertreter",
    modell=Vertreter,
    spalten=tuple(VERTRETERTEXTE),
    haushalt=_vertreter_im_haushalt,
)

EREIGNIS: Final = Texttabelle(
    kennung="verbindlichkeiten.ereignis",
    modell=EreignisZeile,
    spalten=tuple(EREIGNISTEXTE),
    haushalt=_ereignis_im_haushalt,
)

WIEDERVORLAGE: Final = Texttabelle(
    kennung="verbindlichkeiten.wiedervorlage",
    modell=WiedervorlageZeile,
    spalten=tuple(WIEDERVORLAGETEXTE),
    haushalt=_wiedervorlage_im_haushalt,
)

AKTENDOKUMENT: Final = Texttabelle(
    kennung="verbindlichkeiten.akte_dokument",
    modell=AkteDokument,
    spalten=tuple(SCHRIFTSTUECKTEXTE),
    haushalt=_aktendokument_im_haushalt,
    zeilenspalte="dokument_id",
)

GLAEUBIGERDOKUMENT: Final = Texttabelle(
    kennung="verbindlichkeiten.glaeubiger_dokument",
    modell=GlaeubigerDokument,
    spalten=tuple(SCHRIFTSTUECKTEXTE),
    haushalt=_glaeubigerdokument_im_haushalt,
    zeilenspalte="dokument_id",
)

ABSENDER: Final = Texttabelle(
    kennung="verbindlichkeiten.absender",
    modell=Absender,
    spalten=("inhalt",),
    haushalt=_absender_im_haushalt,
    altes_format=_absender_altes_format,
)

VORSCHLAG: Final = Texttabelle(
    kennung="verbindlichkeiten.vorschlag",
    modell=Vorschlag,
    spalten=("inhalt",),
    haushalt=_vorschlag_im_haushalt,
)

CHAT_NACHRICHT: Final = Texttabelle(
    kennung="verbindlichkeiten.chat_nachricht",
    modell=ChatNachricht,
    spalten=("inhalt",),
    haushalt=_chat_nachricht_im_haushalt,
)

AUSLESUNG: Final = Texttabelle(
    kennung="verbindlichkeiten.auslesung",
    modell=AuslesungZeile,
    spalten=("ergebnis",),
    haushalt=_auslesung_im_haushalt,
)

REGISTER.melde_an(AKTE)
REGISTER.melde_an(GLAEUBIGER)
REGISTER.melde_an(VERTRETER)
REGISTER.melde_an(EREIGNIS)
REGISTER.melde_an(WIEDERVORLAGE)
REGISTER.melde_an(AKTENDOKUMENT)
REGISTER.melde_an(GLAEUBIGERDOKUMENT)
REGISTER.melde_an(ABSENDER)
REGISTER.melde_an(VORSCHLAG)
REGISTER.melde_an(CHAT_NACHRICHT)
REGISTER.melde_an(AUSLESUNG)
