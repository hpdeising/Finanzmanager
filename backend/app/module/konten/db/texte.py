# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62, E-68).

Name, Bank und IBAN eines Kontos; Gegenüber, Gegen-IBAN, Verwendungszweck und Notiz eines
Umsatzes. Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen sie durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement

from app.kern.texte import REGISTER, Texttabelle
from app.module.konten.db.modelle import Bankkonto, UmsatzZeile


def _konto_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Bankkonto.haushalt_id == haushalt_id


def _umsatz_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return UmsatzZeile.haushalt_id == haushalt_id


BANKKONTO: Final = Texttabelle(
    kennung="konten.bankkonto",
    modell=Bankkonto,
    spalten=("name", "bank", "iban"),
    haushalt=_konto_im_haushalt,
)
UMSATZ: Final = Texttabelle(
    kennung="konten.umsatz",
    modell=UmsatzZeile,
    spalten=("gegenueber", "gegen_iban", "verwendungszweck", "notiz"),
    haushalt=_umsatz_im_haushalt,
)

REGISTER.melde_an(BANKKONTO)
REGISTER.melde_an(UMSATZ)
