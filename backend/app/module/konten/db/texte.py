# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62, E-68).

Name, Bank und IBAN eines Kontos und die Angaben, an denen eine Datei es erkennen lässt; woran
eigene Konten als Gegenseite zu erkennen sind und die Namen, auf die sie laufen;
Gegenüber, Gegen-IBAN, Verwendungszweck, Notiz und Merkmal eines Umsatzes; Name einer Kategorie
und Suchtext einer Regel. Schlüsselwechsel (E-52) und Stichprobe
der Wiederherstellung (E-44) gehen sie durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement

from app.kern.texte import REGISTER, Texttabelle
from app.module.konten.db.modelle import (
    Bankkonto,
    EigenerName,
    Fondszeile,
    Gegenseite,
    Kategorie,
    Kategorieregel,
    Kontomerkmal,
    UmsatzZeile,
)


def _konto_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Bankkonto.haushalt_id == haushalt_id


def _merkmal_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Kontomerkmal.haushalt_id == haushalt_id


def _fondszeile_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Fondszeile.haushalt_id == haushalt_id


def _gegenseite_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Gegenseite.haushalt_id == haushalt_id


def _name_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return EigenerName.haushalt_id == haushalt_id


def _umsatz_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return UmsatzZeile.haushalt_id == haushalt_id


def _kategorie_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Kategorie.haushalt_id == haushalt_id


def _regel_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Kategorieregel.haushalt_id == haushalt_id


BANKKONTO: Final = Texttabelle(
    kennung="konten.bankkonto",
    modell=Bankkonto,
    spalten=("name", "bank", "iban"),
    haushalt=_konto_im_haushalt,
)
UMSATZ: Final = Texttabelle(
    kennung="konten.umsatz",
    modell=UmsatzZeile,
    spalten=("gegenueber", "gegen_iban", "verwendungszweck", "notiz", "merkmal"),
    haushalt=_umsatz_im_haushalt,
)
KONTOMERKMAL: Final = Texttabelle(
    kennung="konten.konto_merkmal",
    modell=Kontomerkmal,
    spalten=("merkmal",),
    haushalt=_merkmal_im_haushalt,
)
FONDSZEILE: Final = Texttabelle(
    kennung="konten.fonds_zeile",
    modell=Fondszeile,
    spalten=("merkmal",),
    haushalt=_fondszeile_im_haushalt,
)
GEGENSEITE: Final = Texttabelle(
    kennung="konten.gegenseite",
    modell=Gegenseite,
    spalten=("kennung", "text"),
    haushalt=_gegenseite_im_haushalt,
)
EIGENER_NAME: Final = Texttabelle(
    kennung="konten.eigener_name",
    modell=EigenerName,
    spalten=("name",),
    haushalt=_name_im_haushalt,
)
KATEGORIE: Final = Texttabelle(
    kennung="konten.kategorie",
    modell=Kategorie,
    spalten=("name",),
    haushalt=_kategorie_im_haushalt,
)
REGEL: Final = Texttabelle(
    kennung="konten.kategorie_regel",
    modell=Kategorieregel,
    spalten=("suchtext",),
    haushalt=_regel_im_haushalt,
)

for _tabelle in (
    BANKKONTO,
    KONTOMERKMAL,
    FONDSZEILE,
    GEGENSEITE,
    EIGENER_NAME,
    UMSATZ,
    KATEGORIE,
    REGEL,
):
    REGISTER.melde_an(_tabelle)
