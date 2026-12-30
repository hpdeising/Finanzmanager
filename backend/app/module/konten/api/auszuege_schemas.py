# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Kontoauszüge und Unterkonten (Fachkonzept Kap. 5.10, 8, 11.1; E-78)."""

import uuid
from datetime import date
from typing import Self

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, model_validator

from app.kern.web import Betragstext, Blattnummer
from app.module.konten.api.gegenseiten_schemas import (
    GegenseitenvorschlagAusgabe,
    GegenseiteZurDateiEingabe,
)
from app.module.konten.api.schemas import AbweichungAusgabe, LagebildAusgabe, TagesfrageAusgabe
from app.module.konten.auszug.datei import HOECHSTENS_ZEILEN, Auslassungsgrund
from app.module.konten.auszug.erkennung import Wahl, Weg
from app.module.konten.db import NAME_LAENGE, Auszugsformat, Kontotyp
from app.module.konten.umsaetze import SEITE

OFFENE_HOECHSTENS = 500
"""So viele Zeilen ohne eindeutigen Topf nennt die Vorschau; die übrigen lassen sich danach
zuordnen."""


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Einlesen -----------------------------------------------------------------------------------


class KontoauszugErkennen(_Eingabe):
    datei: Base64Bytes = Field(description="Inhalt der Datei.")
    blatt: Blattnummer = None


class KontoauszugErkannt(BaseModel):
    format: Auszugsformat = Field(
        description="Bei ``csv``, auch aus Excel, ist ein CSV-Profil nötig."
    )


class GenannterStandEingabe(_Eingabe):
    tag: date
    betrag: Betragstext


class EntscheidungEingabe(_Eingabe):
    """Was mit einem Konto oder Topf der Datei geschieht. Ohne ``wahl`` gilt der Vorschlag."""

    nummer: int = Field(description="Aus der Vorschau.")
    wahl: Wahl | None = None
    name: str | None = Field(default=None, max_length=NAME_LAENGE, description="Bei ``neu``.")
    waehrung: str | None = Field(
        default=None, max_length=10, description="Bei ``neu``, wenn die Datei keine nennt."
    )
    konto_id: uuid.UUID | None = Field(default=None, description="Bei ``vorhanden``.")
    mit: int | None = Field(default=None, description="Bei ``zusammen`` der andere Topf.")
    im_stand_enthalten: bool | None = Field(
        default=None, description="Antwort auf die Frage zum Tag des bekannten Stands."
    )
    stand_uebernehmen: bool = Field(
        default=False, description="Schlusssaldo der Datei als bekannten Stand eintragen."
    )
    bekannter_stand: GenannterStandEingabe | None = Field(
        default=None, description="Nur bei einem Geldmarktfonds; sein Auszug nennt keinen Stand."
    )


class ZeileImTopfEingabe(_Eingabe):
    """Topf für eine Zeile, die keinen nennt; ohne beide bleibt sie „noch nicht zugeordnet“."""

    zeile: int
    topf_nummer: int | None = Field(default=None, description="Topf der Datei.")
    topf_id: uuid.UUID | None = Field(default=None, description="Vorhandener Topf.")


class TopfstandZurDateiEingabe(_Eingabe):
    """Stand eines Topfs nach dem letzten Umsatz, die der Datei eingeschlossen."""

    topf_nummer: int | None = Field(default=None, description="Topf der Datei.")
    topf_id: uuid.UUID | None = Field(default=None, description="Vorhandener Topf.")
    stand: Betragstext

    @model_validator(mode="after")
    def _nennt_einen_topf(self) -> Self:
        if (self.topf_nummer is None) == (self.topf_id is None):
            msg = "Nenne genau einen Topf."
            raise ValueError(msg)
        return self


class KontoauszugEingabe(KontoauszugErkennen):
    """Der Server liest die Datei nur im Speicher; sie geht bei jedem Schritt mit."""

    profil_id: uuid.UUID | None = Field(
        default=None, description="Nur bei CSV oder Excel ohne Vorlage."
    )
    konto_id: uuid.UUID | None = Field(
        default=None, description="Konto, von dem aus die Person einliest."
    )
    entscheidungen: list[EntscheidungEingabe] = Field(default=[], max_length=1_000)
    zeilen: list[ZeileImTopfEingabe] = Field(default=[], max_length=HOECHSTENS_ZEILEN)
    topfstaende: list[TopfstandZurDateiEingabe] = Field(
        default=[], max_length=1_000, description="Wird mit dem Einlesen gespeichert."
    )
    gegenseiten: list[GegenseiteZurDateiEingabe] = Field(
        default=[], max_length=1_000, description="Antworten zu ``gegenseiten`` der Vorschau."
    )
    trotz_luecken: bool = Field(
        default=False, description="Auch einlesen, wenn Zeilen fehlen oder nicht lesbar sind."
    )
    nochmal: bool = Field(
        default=False, description="Auch Zeilen übernehmen, deren Umsatz storniert ist."
    )


class TopfVorschau(BaseModel):
    nummer: int | None = Field(description="Fehlt, wenn die Datei den Topf nicht nennt.")
    in_datei: str | None = Field(description="Name in der Datei.")
    weg: Weg | None
    wahl: Wahl
    topf_id: uuid.UUID | None = Field(description="Vorhandener Topf.")
    mit: int | None = Field(description="Bei ``zusammen`` der andere Topf.")
    name: str
    stand: Betragstext | None = Field(description="Nach dem Einlesen.")
    stand_unklar: bool = Field(
        description="Dem Topf fehlen Entnahmen; ``stand`` ist nur, was seine Umsätze ergeben."
    )
    ohne_angabe: Betragstext | None = Field(
        description="Stand ohne die Angabe in ``topfstaende``; null, wenn es keine gibt."
    )


class OffeneZeile(BaseModel):
    """Eine Zeile ohne eindeutigen Topf."""

    zeile: int
    tag: date
    betrag: Betragstext
    text: str | None
    moeglich: list[int] = Field(description="Plätze in ``toepfe``.")


class KontoplanAusgabe(BaseModel):
    """Was sich an einem Konto ändert."""

    neu: int = Field(description="Neue Umsätze, auch mögliche Dubletten.")
    moegliche_dubletten: int
    bekannt: int = Field(description="Schon übernommene Zeilen.")
    nachgetragen: int = Field(description="Aus einem früheren Import ohne Vorlage erkannt.")
    storniert: int = Field(description="Schon übernommen und dann storniert.")
    gebuehren: int = Field(description="Neue Umsätze mit einer Gebühr.")
    von: date
    bis: date
    vorher: LagebildAusgabe | None = Field(description="Fehlt bei einem neuen Konto.")
    nachher: LagebildAusgabe
    schlusssaldo: Betragstext | None
    schlusssaldo_am: date | None
    uebernimmt_stand: bool = Field(
        description="Der letzte Saldo der Datei wird der bekannte Stand."
    )
    frage: TagesfrageAusgabe | None
    abweichung: AbweichungAusgabe | None
    saldo_hinweis: str | None = Field(description="Warum Salden der Datei nicht zählen.")
    anfang_fehlt: bool = Field(
        description="Die Datei verkauft mehr Anteile, als bekannt sind; ein Stand fehlt (E-84)."
    )
    stand_weicht_ab: bool = Field(
        description="Neue Umsätze eines Geldmarktfonds passen nicht zu seinem bekannten Stand"
        " (E-84)."
    )
    wiederanlagen_storniert: int = Field(
        description="Frühere Käufe, die sich jetzt als Wiederanlage herausstellen (E-84)."
    )
    toepfe: list[TopfVorschau]
    stand_bekannt: bool = Field(
        description="Der Kontostand ist danach bekannt; nur dann lassen sich Töpfe angeben."
    )
    nicht_zugeordnet: Betragstext = Field(description="Teil des Stands, der in keinem Topf liegt.")
    offene: list[OffeneZeile] = Field(description=f"Höchstens {OFFENE_HOECHSTENS}.")
    offene_gesamt: int


class KontoVorschau(BaseModel):
    """Ein Konto der Datei."""

    nummer: int
    in_datei: str | None = Field(description="Produkt, IBAN oder Kontonummer laut Datei.")
    waehrung: str
    waehrung_waehlbar: bool = Field(description="Die Datei nennt keine Währung.")
    weg: Weg
    wahl: Wahl
    konto_id: uuid.UUID | None = Field(description="Vorhandenes Konto.")
    name: str
    art: Kontotyp
    unter_nummer: int | None = Field(description="Wird Unterkonto dieses neuen Kontos.")
    unter_id: uuid.UUID | None = Field(description="Wird Unterkonto dieses Kontos.")
    gleiche_bank: list[uuid.UUID] = Field(
        description=(
            "Eigene Konten derselben Bank, Art und Währung, die es sein können. Mit ``weg`` ``neu``"
            " fehlt die Antwort noch, und die Datei lässt sich nicht einlesen (Kap. 8)."
        )
    )
    zeilen: int
    plan: KontoplanAusgabe | None = Field(description="Fehlt bei einem ausgelassenen Konto.")


class UebergangenAusgabe(BaseModel):
    grund: Auslassungsgrund
    name: str | None = Field(description="Bei Unbekanntem, wie es in der Datei steht.")
    zeilen: int


class FehlerzeileAusgabe(BaseModel):
    nummer: int = Field(description="Nummer der Zeile in der Datei.")
    fehler: str


class KontoauszugVorschau(BaseModel):
    """Was das Einlesen dieser Datei ändern würde; gespeichert ist nichts (Kap. 8)."""

    format: Auszugsformat
    konten: list[KontoVorschau]
    umbuchungen: int = Field(description="Paare, die gleich verknüpft werden.")
    umtausche: int
    gegenseiten: list[GegenseitenvorschlagAusgabe] = Field(
        description="Vielleicht eigene Konten, auch mit früheren Umsätzen (E-80)."
    )
    eingeordnet: int = Field(
        description="Neue Umsätze, die nach einer früheren Antwort Umschichtungen werden."
    )
    uebergangen: list[UebergangenAusgabe]
    fehler: list[FehlerzeileAusgabe]
    luecken: list[int] = Field(description="Zeilen, vor denen die Kette der Kontostände reißt.")


class EingelesenesKonto(BaseModel):
    nummer: int
    konto_id: uuid.UUID
    import_id: uuid.UUID | None = Field(description="Fehlt ohne neue Umsätze.")


class KontoauszugEingelesen(BaseModel):
    neu: int
    nachgetragen: int
    konten: list[EingelesenesKonto]


# --- Töpfe --------------------------------------------------------------------------------------


class UmsaetzeVerschieben(_Eingabe):
    umsatz_ids: list[uuid.UUID] = Field(min_length=1, max_length=SEITE)


class Verschoben(BaseModel):
    verschoben: int


class TopfvorschlagAusgabe(BaseModel):
    name: str
    topf_id: uuid.UUID | None = Field(description="Diesen Topf gibt es schon.")
    umsaetze: int
    betrag: Betragstext


class TopfaufteilungAusgabe(BaseModel):
    """Töpfe, die die Umsätze eines Kontos nennen; gespeichert ist nichts."""

    toepfe: list[TopfvorschlagAusgabe]
    offen: int = Field(description="Umsätze, die „noch nicht zugeordnet“ bleiben.")
    betrag_offen: Betragstext


class TopfAufteilen(_Eingabe):
    vorschlag: str = Field(max_length=NAME_LAENGE, description="Name aus dem Vorschlag.")
    name: str | None = Field(max_length=NAME_LAENGE, description="Ohne Namen bleibt er aus.")


class TopfaufteilungEingabe(_Eingabe):
    toepfe: list[TopfAufteilen] = Field(max_length=1_000)


class TopfstandAusgabe(BaseModel):
    topf_id: uuid.UUID
    angegeben: bool = Field(description="Die Person hat für ihn schon einen Stand angegeben.")


class VerteilungAusgabe(BaseModel):
    tag: date | None = Field(
        description="Für diesen Tag gelten die Stände; null, wenn der Kontostand nicht bekannt ist."
    )
    toepfe: list[TopfstandAusgabe]


class TopfstandEingabe(_Eingabe):
    topf_id: uuid.UUID
    stand: Betragstext | None = Field(description="Ohne Stand vergisst das Programm die Angabe.")


class VerteilungEingabe(_Eingabe):
    toepfe: list[TopfstandEingabe] = Field(min_length=1, max_length=1_000)
