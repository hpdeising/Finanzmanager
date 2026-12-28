# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der eigenen Konten, die nur als Gegenseite vorkommen (Fachkonzept Kap. 5.10, 8; E-80)."""

import uuid
from datetime import date
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from app.module.konten.api.schemas import FlussAusgabe
from app.module.konten.auszug.datei import Neu, Ort
from app.module.konten.db import NAME_LAENGE, Gegenseitenantwort, Kontotyp, Namensherkunft
from app.module.konten.gegenseiten import Gegenseitenwahl
from app.module.konten.hinweise import Hinweisgrund, Vorschlag
from app.module.konten.konten import Kontoangaben

KENNUNG_LAENGE: Final = 2_000


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NeuesKontoEingabe(_Eingabe):
    """Ein Konto, das mit der Antwort entsteht, ohne Stand."""

    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    art: Kontotyp
    waehrung: str = Field(max_length=10, description="Nach ISO 4217.")
    hauptkonto_id: uuid.UUID | None = None


class GegenseiteEingabe(_Eingabe):
    """Antwort auf einen Vorschlag; bei ``konto`` steht genau ein Konto dabei."""

    kennung: str = Field(max_length=KENNUNG_LAENGE, description="Aus dem Vorschlag.")
    antwort: Gegenseitenantwort
    neu: NeuesKontoEingabe | None = None
    konto_id: uuid.UUID | None = Field(default=None, description="Ein vorhandenes Konto.")
    mitnehmen: bool = Field(
        default=False, description="Auch Umsätze mit Kategorie oder Zahlung einordnen."
    )

    def als_wahl(self) -> Gegenseitenwahl:
        return _wahl(self, self.neu, None if self.neu is None else self.neu.hauptkonto_id)


class NeuesKontoZurDateiEingabe(NeuesKontoEingabe):
    hauptkonto_nummer: int | None = Field(default=None, description="Ein Konto der Datei.")


class GegenseiteZurDateiEingabe(_Eingabe):
    """Dasselbe beim Einlesen, wo Konten der Datei noch keine ID haben."""

    kennung: str = Field(max_length=KENNUNG_LAENGE, description="Aus dem Vorschlag.")
    antwort: Gegenseitenantwort
    neu: NeuesKontoZurDateiEingabe | None = None
    konto_id: uuid.UUID | None = Field(default=None, description="Ein vorhandenes Konto.")
    konto_nummer: int | None = Field(default=None, description="Ein Konto der Datei.")
    wie: str | None = Field(
        default=None,
        max_length=KENNUNG_LAENGE,
        description="Kennung eines Vorschlags, der gerade ein Konto bekommt: Es ist dasselbe.",
    )
    mitnehmen: bool = False

    def als_wahl(self) -> Gegenseitenwahl:
        neu = self.neu
        haupt = None if neu is None else _ort(neu.hauptkonto_id, neu.hauptkonto_nummer)
        return _wahl(self, neu, haupt)


def _ort(konto_id: uuid.UUID | None, nummer: int | None) -> Ort | None:
    return Neu(nummer) if konto_id is None and nummer is not None else konto_id


def _wahl(
    eingabe: GegenseiteEingabe | GegenseiteZurDateiEingabe,
    neu: NeuesKontoEingabe | None,
    hauptkonto: Ort | None,
) -> Gegenseitenwahl:
    in_datei = isinstance(eingabe, GegenseiteZurDateiEingabe)
    return Gegenseitenwahl(
        kennung=eingabe.kennung,
        antwort=eingabe.antwort,
        neu=None
        if neu is None
        else Kontoangaben(art=neu.art, name=neu.name, waehrung=neu.waehrung),
        hauptkonto=hauptkonto,
        konto=_ort(eingabe.konto_id, eingabe.konto_nummer if in_datei else None),
        wie=eingabe.wie if in_datei else None,
        mitnehmen=eingabe.mitnehmen,
    )


class GegenseitenvorschlagAusgabe(BaseModel):
    """„Vielleicht gehören dir auch diese Konten“."""

    kennung: str
    grund: Hinweisgrund
    texte: list[str] = Field(description="So steht es in den Umsätzen.")
    anzahl: int
    fluesse: list[FlussAusgabe]
    von: date
    bis: date
    art: Kontotyp = Field(description="Vermutet.")
    waehrung: str | None = Field(description="Fehlt, wenn die andere Seite unbekannt ist.")
    name: str = Field(description="Vorschlag für ein neues Konto.")
    hauptkonto_id: uuid.UUID | None
    hauptkonto_nummer: int | None = Field(description="Ein neues Konto der Datei.")
    zugeordnet: int = Field(description="Umsätze mit Kategorie oder Zahlung.")
    umgeschichtet: int = Field(description="Schon als Umschichtung eingeordnet.")
    passende_konten: list[uuid.UUID] = Field(
        description="Eigene Konten, die es wirklich schon sein können."
    )

    @classmethod
    def aus(cls, v: Vorschlag) -> "GegenseitenvorschlagAusgabe":
        return cls(
            kennung=v.hinweis.kennung,
            grund=v.hinweis.grund,
            texte=list(v.texte),
            anzahl=v.anzahl,
            fluesse=[
                FlussAusgabe(waehrung=f.waehrung, hinein=f.hinein, heraus=f.heraus)
                for f in v.fluesse
            ],
            von=v.von,
            bis=v.bis,
            art=v.hinweis.art,
            waehrung=v.hinweis.waehrung,
            name=v.hinweis.name,
            hauptkonto_id=v.hauptkonto if isinstance(v.hauptkonto, uuid.UUID) else None,
            hauptkonto_nummer=v.hauptkonto.nummer if isinstance(v.hauptkonto, Neu) else None,
            zugeordnet=v.zugeordnet,
            umgeschichtet=v.umgeschichtet,
            passende_konten=list(v.passende_konten),
        )


class GegenseiteAusgabe(BaseModel):
    """Eine frühere Antwort."""

    id: uuid.UUID
    text: str | None = Field(description="Null, wenn er sich nicht öffnen lässt.")
    antwort: Gegenseitenantwort
    bankkonto_id: uuid.UUID | None
    konto_neu: bool = Field(description="Das Konto entstand mit dieser Antwort.")
    umsaetze: int


class EigenerNameAusgabe(BaseModel):
    id: uuid.UUID
    name: str
    herkunft: Namensherkunft


class EigenerNameAngelegt(BaseModel):
    id: uuid.UUID


class GegenseitenAusgabe(BaseModel):
    namen: list[EigenerNameAusgabe]
    vorschlaege: list[GegenseitenvorschlagAusgabe]
    beantwortet: list[GegenseiteAusgabe]


class GegenseiteBeantwortet(BaseModel):
    id: uuid.UUID
    bankkonto_id: uuid.UUID | None
    eingeordnet: int
    umgebucht: int = Field(description="So viele Paare fanden gleich ihre andere Seite.")


class GegenseiteZurueckgenommen(BaseModel):
    umsaetze: int
    konto_entfernt: bool


class EigenerNameEingabe(_Eingabe):
    name: str = Field(max_length=NAME_LAENGE, description="Vor- und Nachname.")
