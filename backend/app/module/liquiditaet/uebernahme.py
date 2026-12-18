# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abschnitt ``liquiditaet`` im Übernahmepaket (Fachkonzept Kap. 8, E-61, E-63).

Je Stand eine Einheit. Er gehört dem übernehmenden Benutzer; die Notiz wird verschlüsselt wie
in der Oberfläche (E-62). Hat er für den Stichtag schon einen Stand, wird der Stand im Paket
übersprungen, nicht geändert. Beträge stehen als Text mit höchstens zwei Nachkommastellen, die
Quote als Text in Prozent, Daten als ``JJJJ-MM-TT``.
"""

from collections.abc import Callable, Iterator
from typing import Self

from pydantic import Field, RootModel, model_validator
from sqlalchemy import exists, select

from app.kern.sicherheit import person
from app.kern.uebernahme import (
    PAKETKONFIG,
    REGISTER,
    Abschnitt,
    Ausgang,
    Betrag,
    Einheit,
    EinheitGescheitertError,
    Kontext,
    Prozent,
    zeiger,
)
from app.module.liquiditaet.api.schemas import StandEingabe
from app.module.liquiditaet.db import Liquiditaetsstand
from app.module.liquiditaet.staende import EingabeUngueltigError, Standangaben, lege_stand_an


class StandPaket(StandEingabe):
    """Ein Liquiditätsstand, wie in der Oberfläche (E-61)."""

    model_config = PAKETKONFIG

    pfaendbares_einkommen: Betrag | None = Field(
        default=None, description=StandEingabe.model_fields["pfaendbares_einkommen"].description
    )
    einmalsumme: Betrag | None = Field(
        default=None, description=StandEingabe.model_fields["einmalsumme"].description
    )
    quote_insolvenzplan: Prozent | None = Field(
        default=None, description=StandEingabe.model_fields["quote_insolvenzplan"].description
    )

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        angaben(self)
        return self


class StandListe(RootModel[list[StandPaket]]):
    pass


def angaben(eingabe: StandEingabe) -> Standangaben:
    """Angaben des Stands, geprüft wie in der Schnittstelle."""
    return Standangaben(
        stichtag=eingabe.stichtag,
        pfaendbares_einkommen=eingabe.pfaendbares_einkommen,
        einmalsumme=eingabe.einmalsumme,
        quote_insolvenzplan=eingabe.quote_insolvenzplan,
        notiz=eingabe.notiz,
    )


def _uebernimm(eingabe: StandPaket) -> Callable[[Kontext], Ausgang]:
    def uebernimm(k: Kontext) -> Ausgang:
        belegt = k.session.scalar(
            select(
                exists().where(
                    Liquiditaetsstand.eigentuemer_id == k.benutzer_id,
                    Liquiditaetsstand.stichtag == eingabe.stichtag,
                )
            )
        )
        if belegt:
            return Ausgang.UEBERSPRUNGEN
        try:
            lege_stand_an(
                k.session,
                person=person(k.session, k.benutzer_id),
                bund=k.schluesselbund,
                angaben=angaben(eingabe),
            )
        except EingabeUngueltigError as fehler:
            raise EinheitGescheitertError(str(fehler)) from None
        return Ausgang.UEBERNOMMEN

    return uebernimm


def _staende(liste: StandListe) -> Iterator[Einheit]:
    for nummer, eingabe in enumerate(liste.root):
        yield Einheit(zeiger("liquiditaet", nummer), _uebernimm(eingabe))


LIQUIDITAET = Abschnitt("liquiditaet", StandListe, _staende)
REGISTER.melde_an(LIQUIDITAET)
