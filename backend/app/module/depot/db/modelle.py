# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Depot (Fachkonzept Kap. 4.2, 4.5; E-71, E-62).

Depots und Wertpapiere gehören dem, der sie anlegt, und nur er sieht sie, in jeder Betriebsart.
Namen und Notizen sind mit dem DEK verschlüsselt (angemeldet in ``db.texte``).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis, BetragTyp, StueckTyp
from app.kern.rhythmus import Rhythmus
from app.module.depot.bestand import Vorgangsart, Wertpapierart

NAME_LAENGE: Final = 300
NOTIZ_LAENGE: Final = 20_000


def _werte(aufzaehlung: type[StrEnum]) -> str:
    return ", ".join(f"'{wert.value}'" for wert in aufzaehlung)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def _angelegt_am() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# Kurs laut Quelle in fremder Währung: genau, wie sie ihn nennt; gerundet wird erst in Euro (E-75).
QUELLENKURS: Final = Numeric(40, 20)
_FREMD: Final = "waehrung ~ '^[A-Z]{3}$' AND waehrung <> 'EUR'"


class DepotZeile(Basis):
    """Ein Depot bei einer Bank mit seinem Konto im Buchungskern."""

    __tablename__ = "depot"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        UniqueConstraint("id", "eigentuemer_id"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    konto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("konto.id"), unique=True)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    bank: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    geschlossen_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class WertpapierZeile(Basis):
    """Ein Wertpapier, wie es der Eigentümer für alle seine Depots führt."""

    __tablename__ = "wertpapier"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        UniqueConstraint("eigentuemer_id", "isin"),
        UniqueConstraint("id", "eigentuemer_id"),
        CheckConstraint("isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'", name="isin"),
        CheckConstraint(f"art IN ({_werte(Wertpapierart)})", name="art"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID]
    isin: Mapped[str] = mapped_column(Text)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    art: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class DepotVorgang(Basis):
    """Ein Vorgang im Depot (Kap. 5.7). Er wird nie geändert oder gelöscht, nur storniert; eine
    Korrektur ist Storno und neue Zeile mit derselben Laufnummer, wenn der Tag bleibt."""

    __tablename__ = "depot_vorgang"
    __table_args__ = (
        Index(
            "uq_depot_vorgang_laufnummer",
            "depot_id",
            "laufnummer",
            unique=True,
            postgresql_where=sql_text("storniert_am IS NULL"),
        ),
        CheckConstraint(f"art IN ({_werte(Vorgangsart)})", name="art"),
        CheckConstraint(
            "wertpapier_id IS NOT NULL OR art IN ('gebuehr', 'steuer')", name="wertpapier"
        ),
        CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'einbuchung', 'ausbuchung')) = (stueck IS NOT NULL)"
            " AND (stueck IS NULL OR stueck > 0)",
            name="stueck",
        ),
        CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'ausschuettung')) = (betrag IS NOT NULL)"
            " AND (betrag IS NULL OR betrag > 0)",
            name="betrag",
        ),
        CheckConstraint(
            "gebuehr >= 0 AND (gebuehr = 0"
            " OR art IN ('kauf', 'verkauf', 'ausschuettung', 'gebuehr'))"
            " AND (art <> 'gebuehr' OR gebuehr > 0)",
            name="gebuehr",
        ),
        CheckConstraint(
            "(steuer = 0 OR art IN ('kauf', 'verkauf', 'ausschuettung', 'steuer'))"
            " AND (art <> 'steuer' OR steuer <> 0)",
            name="steuer",
        ),
        CheckConstraint(
            "(art = 'teilung') = (verhaeltnis_neu IS NOT NULL)"
            " AND (verhaeltnis_neu IS NULL) = (verhaeltnis_alt IS NULL)"
            " AND (verhaeltnis_neu IS NULL OR (verhaeltnis_neu > 0 AND verhaeltnis_alt > 0))",
            name="verhaeltnis",
        ),
        CheckConstraint(
            "art = 'einbuchung' OR (einstand IS NULL AND angeschafft_am IS NULL)",
            name="nur_einbuchung",
        ),
        CheckConstraint("einstand IS NULL OR einstand >= 0", name="einstand"),
        CheckConstraint("angeschafft_am IS NULL OR angeschafft_am <= tag", name="angeschafft_am"),
        CheckConstraint(
            "(fremdwaehrung IS NULL OR fremdwaehrung ~ '^[A-Z]{3}$')"
            " AND (umrechnungskurs IS NULL"
            " OR (umrechnungskurs > 0 AND fremdwaehrung IS NOT NULL))",
            name="fremdwaehrung",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (notiz IS NULL AND merkmal IS NULL)",
            name="texte_version",
        ),
        CheckConstraint("storniert_am IS NULL OR buchung_id IS NULL", name="geltende_buchung"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    depot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("depot.id"), index=True)
    wertpapier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("wertpapier.id"), index=True)
    art: Mapped[str] = mapped_column(Text)
    tag: Mapped[date] = mapped_column(Date)
    laufnummer: Mapped[int] = mapped_column(Integer)
    stueck: Mapped[Decimal | None] = mapped_column(StueckTyp)
    betrag: Mapped[Decimal | None] = mapped_column(BetragTyp)
    gebuehr: Mapped[Decimal] = mapped_column(BetragTyp)
    steuer: Mapped[Decimal] = mapped_column(BetragTyp)
    verhaeltnis_neu: Mapped[Decimal | None] = mapped_column(StueckTyp)
    verhaeltnis_alt: Mapped[Decimal | None] = mapped_column(StueckTyp)
    einstand: Mapped[Decimal | None] = mapped_column(BetragTyp)
    angeschafft_am: Mapped[date | None] = mapped_column(Date)
    fremdwaehrung: Mapped[str | None] = mapped_column(Text)
    umrechnungskurs: Mapped[Decimal | None] = mapped_column(StueckTyp)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    merkmal: Mapped[bytes | None] = mapped_column(LargeBinary)
    """Nur bei Vorgängen aus einem Auszug mit Vorlage (E-74)."""
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"), unique=True)
    storniert_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    angelegt_am: Mapped[datetime] = _angelegt_am()


class Kursherkunft(StrEnum):
    """Woher ein Kurs stammt (Kap. 5.7, E-73)."""

    HAND = "hand"
    DATEI = "datei"
    QUELLE = "quelle"


class Quellenart(StrEnum):
    """Womit eine Person Kurse abruft (E-73)."""

    EODHD = "eodhd"
    EIGENE = "eigene"


class KursZeile(Basis):
    """Kurs in Euro je Stück, bei einer Anleihe in Prozent des Nennwerts; je Tag einer.

    ``herkunft`` fehlt bei Kursen aus der Zeit vor M9j; sie stammen von Hand oder aus einer
    Datei. ``abgerufen`` ist der Kurs der Quelle für einen Tag, an dem ein anderer Vorrang hat.
    ``vorlaeufig`` gilt immer dem Kurs der Quelle: Er wurde an dem Tag geholt, für den er gilt.

    Auch ``quelle_kurs`` bis ``umrechnung_vorlaeufig`` gehören zum Kurs der Quelle, gleich ob er
    in ``kurs`` oder in ``abgerufen`` steht; sie fehlen, wenn die Quelle ihn in Euro nennt (E-75).
    """

    __tablename__ = "kurs"
    __table_args__ = (
        UniqueConstraint("wertpapier_id", "tag"),
        CheckConstraint("kurs >= 0", name="kurs"),
        CheckConstraint(f"herkunft IN ({_werte(Kursherkunft)})", name="herkunft"),
        CheckConstraint(
            "abgerufen IS NULL OR (abgerufen > 0 AND herkunft IS DISTINCT FROM 'quelle')",
            name="abgerufen",
        ),
        CheckConstraint(
            "NOT vorlaeufig OR abgerufen IS NOT NULL OR herkunft IS NOT DISTINCT FROM 'quelle'",
            name="vorlaeufig",
        ),
        CheckConstraint(
            "num_nulls(quelle_kurs, quelle_waehrung, referenzkurs, referenz_tag) IN (0, 4)"
            " AND (quelle_kurs IS NULL OR abgerufen IS NOT NULL"
            " OR herkunft IS NOT DISTINCT FROM 'quelle')"
            " AND (quelle_kurs IS NOT NULL OR NOT umrechnung_vorlaeufig)",
            name="umrechnung",
        ),
        CheckConstraint(
            "quelle_kurs > 0 AND referenzkurs > 0"
            " AND quelle_waehrung ~ '^[A-Z]{3}$' AND quelle_waehrung <> 'EUR'"
            " AND referenz_tag BETWEEN tag - 7 AND tag",
            name="umrechnung_werte",
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wertpapier.id", ondelete="CASCADE")
    )
    tag: Mapped[date] = mapped_column(Date)
    kurs: Mapped[Decimal] = mapped_column(StueckTyp)
    herkunft: Mapped[str | None] = mapped_column(Text)
    abgerufen: Mapped[Decimal | None] = mapped_column(StueckTyp)
    vorlaeufig: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    quelle_kurs: Mapped[Decimal | None] = mapped_column(QUELLENKURS)
    quelle_waehrung: Mapped[str | None] = mapped_column(Text)
    referenzkurs: Mapped[Decimal | None] = mapped_column(StueckTyp)
    referenz_tag: Mapped[date | None] = mapped_column(Date)
    umrechnung_vorlaeufig: Mapped[bool] = mapped_column(
        Boolean, server_default=false(), default=False
    )


class KursOffenZeile(Basis):
    """Geholter Kurs in fremder Währung, der noch nicht umgerechnet ist (Kap. 5.7, E-75).

    Mit der Umrechnung wandert er nach ``kurs``. Er steht nicht im Audit-Log.
    """

    __tablename__ = "kurs_offen"
    __table_args__ = (
        CheckConstraint("kurs > 0", name="kurs"),
        CheckConstraint(_FREMD, name="waehrung"),
    )

    wertpapier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wertpapier.id", ondelete="CASCADE"), primary_key=True
    )
    tag: Mapped[date] = mapped_column(Date, primary_key=True)
    kurs: Mapped[Decimal] = mapped_column(QUELLENKURS)
    waehrung: Mapped[str] = mapped_column(Text)
    vorlaeufig: Mapped[bool] = mapped_column(Boolean)


class WechselkursZeile(Basis):
    """Euro-Referenzkurs der EZB: Einheiten der Währung je Euro (Kap. 5.7, E-75).

    Öffentlich und gemeinsam für die Installation. Gespeichert werden immer alle Währungen eines
    Tages, damit die Tabelle nicht verrät, welche gebraucht werden.
    """

    __tablename__ = "wechselkurs"
    __table_args__ = (
        CheckConstraint("kurs > 0", name="kurs"),
        CheckConstraint(_FREMD, name="waehrung"),
    )

    tag: Mapped[date] = mapped_column(Date, primary_key=True)
    waehrung: Mapped[str] = mapped_column(Text, primary_key=True)
    kurs: Mapped[Decimal] = mapped_column(StueckTyp)


class WechselkursStandZeile(Basis):
    """Höchstens eine Zeile: Von ``von`` bis ``bis`` liegen die Referenzkurse lückenlos vor.

    ``versuch_tag`` ist der Tag des letzten Versuchs von selbst, ``geladen_tag`` der des letzten
    erfolgreichen Ladens.
    """

    __tablename__ = "wechselkurs_stand"
    __table_args__ = (
        CheckConstraint("id = 1", name="id"),
        CheckConstraint(
            "num_nulls(von, bis, geladen_tag) IN (0, 3) AND (von IS NULL OR von <= bis)",
            name="zeitraum",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    von: Mapped[date | None] = mapped_column(Date)
    bis: Mapped[date | None] = mapped_column(Date)
    versuch_tag: Mapped[date | None] = mapped_column(Date)
    geladen_tag: Mapped[date | None] = mapped_column(Date)


class KursquelleZeile(Basis):
    """Der eingeschaltete Kursabruf einer Person (Kap. 11.1, E-73).

    Höchstens eine je Benutzer; es gibt sie nur, solange der Abruf eingeschaltet ist. Schlüssel
    und Adresse sind mit dem DEK verschlüsselt. Die Fundstellen sagen bei einer eigenen Adresse,
    wo Tag, Kurs und Währung in der Antwort stehen.
    """

    __tablename__ = "kursquelle"
    __table_args__ = (
        CheckConstraint(f"quelle IN ({_werte(Quellenart)})", name="quelle"),
        CheckConstraint("(quelle = 'eigene') = (adresse IS NOT NULL)", name="adresse"),
        CheckConstraint("quelle = 'eigene' OR schluessel IS NOT NULL", name="schluessel"),
        CheckConstraint(
            "(quelle = 'eigene') = (pfad_tag IS NOT NULL)"
            " AND (pfad_tag IS NULL) = (pfad_kurs IS NULL)"
            " AND (pfad_tag IS NULL) = (pfad_waehrung IS NULL)",
            name="pfade",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("abruf_offen >= 0", name="abruf_offen"),
        CheckConstraint(
            "(abruf_am IS NULL) = (abruf_ergebnis IS NULL)"
            " AND (abruf_am IS NULL OR abruf_tag IS NOT NULL)",
            name="abruf",
        ),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    quelle: Mapped[str] = mapped_column(Text)
    adresse: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluessel: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    pfad_tag: Mapped[str | None] = mapped_column(Text)
    pfad_kurs: Mapped[str | None] = mapped_column(Text)
    pfad_waehrung: Mapped[str | None] = mapped_column(Text)
    abruf_tag: Mapped[date | None] = mapped_column(Date)
    abruf_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    abruf_ergebnis: Mapped[str | None] = mapped_column(Text)
    abruf_offen: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))
    ezb_seit: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Zustimmung, Wechselkurse bei der EZB zu laden (E-75)."""
    angelegt_am: Mapped[datetime] = _angelegt_am()
    geaendert_am: Mapped[datetime] = _angelegt_am()


class KurskennungZeile(Basis):
    """Kennung eines Wertpapiers bei einer Quelle und die Währung seiner Kurse (Kap. 5.7; E-73,
    E-75). Die Kennung fehlt nur, wenn eine eigene Adresse mit der ISIN auskommt."""

    __tablename__ = "kurs_kennung"
    __table_args__ = (
        UniqueConstraint("wertpapier_id", "quelle"),
        CheckConstraint("waehrung ~ '^[A-Z]{3}$'", name="waehrung"),
        CheckConstraint("kennung IS NOT NULL OR quelle = 'eigene'", name="kennung"),
        CheckConstraint(f"quelle IN ({_werte(Quellenart)})", name="quelle"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wertpapier.id", ondelete="CASCADE")
    )
    quelle: Mapped[str] = mapped_column(Text)
    kennung: Mapped[bytes | None] = mapped_column(LargeBinary)
    waehrung: Mapped[str] = mapped_column(Text)
    name: Mapped[bytes | None] = mapped_column(LargeBinary)
    boersenplatz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class SparplanZeile(Basis):
    """Regelmäßiger Kauf; er meldet seine Raten an den Zahlungsplan und bucht nichts (E-71)."""

    __tablename__ = "sparplan"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="betrag"),
        CheckConstraint(f"rhythmus IN ({_werte(Rhythmus)})", name="rhythmus"),
        CheckConstraint("ende IS NULL OR ende >= beginn", name="zeitraum"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    depot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("depot.id"), index=True)
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wertpapier.id"), index=True)
    betrag: Mapped[Decimal] = mapped_column(BetragTyp)
    rhythmus: Mapped[str] = mapped_column(Text)
    beginn: Mapped[date] = mapped_column(Date)
    ende: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class Auszugsvorlage(StrEnum):
    """Bank, deren Auszug das Programm ohne Zuordnung der Spalten liest (E-74)."""

    REVOLUT = "revolut"


class AuszugskuerzelZeile(Basis):
    """Börsenkürzel eines Wertpapiers in den Auszügen einer Vorlage (E-74).

    Dass eine Person ein Kürzel je Vorlage nur einmal vergibt, prüft das Programm; die Datenbank
    sieht nur verschlüsselten Text.
    """

    __tablename__ = "auszug_kuerzel"
    __table_args__ = (
        CheckConstraint(f"vorlage IN ({_werte(Auszugsvorlage)})", name="vorlage"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wertpapier.id", ondelete="CASCADE"), index=True
    )
    vorlage: Mapped[str] = mapped_column(Text)
    kuerzel: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = _angelegt_am()
