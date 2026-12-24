# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Forderungen (Fachkonzept Kap. 4.2, 4.5; E-70, E-62).

Schuldner und Forderungen gehören dem, der sie anlegt, und nur er sieht sie, in jeder
Betriebsart. Namen, Bezeichnungen, Aktenzeichen und Freitexte sind mit dem DEK verschlüsselt
(angemeldet in ``db.texte``).
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Final

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis, BetragTyp
from app.rechenwerk import (
    Anrechnungsregel,
    Bestandteilart,
    Ereignistyp,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)
from app.rechenwerk.verjaehrung import Neubeginnwahl, Ruecklastschriftwahl, Werktagswahl

NAME_LAENGE: Final = 300
ANSCHRIFT_LAENGE: Final = 1_000
NOTIZ_LAENGE: Final = 20_000


class Forderungstitelart(StrEnum):
    """Art eines Titels über eine eigene Forderung; eine Angabe des Nutzers."""

    VOLLSTRECKUNGSBESCHEID = "vollstreckungsbescheid"
    URTEIL = "urteil"
    VERSAEUMNISURTEIL = "versaeumnisurteil"
    KOSTENFESTSETZUNGSBESCHLUSS = "kostenfestsetzungsbeschluss"
    VERGLEICH_GERICHTLICH = "vergleich_gerichtlich"
    VOLLSTRECKBARE_URKUNDE = "vollstreckbare_urkunde"
    SONSTIGER = "sonstiger"


# Eine zurückgegebene Zahlung hat kein Geld gebracht. Sie steht ohne Buchung und zählt nur für
# die Verjährung (P-17, offen).
ZURUECKGEGEBEN: Final = "zahlung_zurueckgegeben"

# Ereignisse, die auf eine eigene Forderung wirken (Kap. 5.2, 5.3, 5.5); ohne die Zahlung.
EREIGNISTYPEN: Final = (
    Ereignistyp.ERLASS,
    Ereignistyp.RATENPLAN_VEREINBART,
    Ereignistyp.RATENPLAN_BEENDET,
    Ereignistyp.ANERKENNTNIS,
    Ereignistyp.VOLLSTRECKUNGSANTRAG,
    Ereignistyp.VOLLSTRECKUNGSHANDLUNG,
    Ereignistyp.ZUSTELLUNG_MAHNBESCHEID,
    Ereignistyp.MAHNVERFAHREN_OHNE_TITEL_BEENDET,
    Ereignistyp.LETZTE_VERFAHRENSHANDLUNG,
    Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
    Ereignistyp.EINSPRUCH,
    Ereignistyp.ZUSTELLUNG_URTEIL,
    Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
    Ereignistyp.SOFORTIGE_BESCHWERDE,
    Ereignistyp.ERINNERUNG,
    Ereignistyp.RECHTSKRAFT,
    Ereignistyp.ERRICHTUNG_TITEL,
)


# Eine nicht aufgeteilte Nebenforderung gibt es nur bei der Übernahme einer Akte (E-65).
BESTANDTEILARTEN: Final = tuple(
    art for art in Bestandteilart if art is not Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT
)
# Die Regel für Verbraucherdarlehen (``bgb_497``) bietet das Modul nicht an.
ANRECHNUNGSREGELN: Final = (Anrechnungsregel.BGB_367, Anrechnungsregel.INDIVIDUELL)


def _werte(aufzaehlung: Iterable[StrEnum]) -> str:
    return ", ".join(f"'{wert.value}'" for wert in aufzaehlung)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def _angelegt_am() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Schuldner(Basis):
    """Wer dem Nutzer etwas schuldet (Kap. 4.5, E-70)."""

    __tablename__ = "schuldner"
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
    name: Mapped[bytes] = mapped_column(LargeBinary)
    anschrift: Mapped[bytes | None] = mapped_column(LargeBinary)
    kontakt: Mapped[bytes | None] = mapped_column(LargeBinary)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class ForderungZeile(Basis):
    """Eine eigene Forderung mit ihren Rechenvorgaben (Kap. 4.5, 5.1, 5.5; E-70).

    ``irrtuemlich_am``: Alle ihre Buchungen sind storniert; sie nimmt nichts mehr an.
    """

    __tablename__ = "forderung"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["schuldner_id", "eigentuemer_id"], ["schuldner.id", "schuldner.eigentuemer_id"]
        ),
        UniqueConstraint("id", "haushalt_id"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(f"anrechnung IN ({_werte(ANRECHNUNGSREGELN)})", name="anrechnung"),
        CheckConstraint(
            "(anrechnung = 'individuell') = (reihenfolge IS NOT NULL)",
            name="reihenfolge_individuell",
        ),
        CheckConstraint(
            "reihenfolge IS NULL OR (cardinality(reihenfolge) = 3"
            " AND reihenfolge @> ARRAY['kosten', 'zinsen', 'hauptforderung'])",
            name="reihenfolge_gruppen",
        ),
        CheckConstraint(f"tageszaehlung IN ({_werte(Tageszaehlung)})", name="tageszaehlung"),
        CheckConstraint(f"zinsbeginn IN ({_werte(Zinsbeginn)})", name="zinsbeginn"),
        CheckConstraint(f"zahltag IN ({_werte(Zahltag)})", name="zahltag"),
        CheckConstraint(f"teilung IN ({_werte(Teilung)})", name="teilung"),
        CheckConstraint(f"p01 IN ({_werte(Werktagswahl)})", name="p01"),
        CheckConstraint(f"p02 IN ({_werte(Neubeginnwahl)})", name="p02"),
        CheckConstraint(f"p17 IN ({_werte(Ruecklastschriftwahl)})", name="p17"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    schuldner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    bezeichnung: Mapped[bytes] = mapped_column(LargeBinary)
    rechtsgrund: Mapped[bytes | None] = mapped_column(LargeBinary)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    anrechnung: Mapped[str] = mapped_column(Text)
    reihenfolge: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    tageszaehlung: Mapped[str] = mapped_column(Text)
    zinsbeginn: Mapped[str] = mapped_column(Text)
    zahltag: Mapped[str] = mapped_column(Text)
    teilung: Mapped[str] = mapped_column(Text)
    p01: Mapped[str] = mapped_column(Text)
    p02: Mapped[str] = mapped_column(Text)
    p17: Mapped[str] = mapped_column(Text)
    eroeffnet_am: Mapped[date] = mapped_column(Date)
    irrtuemlich_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class ForderungKonto(Basis):
    """Konten einer Forderung im Buchungskern (Kap. 4.2)."""

    __tablename__ = "forderung_konto"

    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), primary_key=True)
    konto_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("konto.id"), primary_key=True, unique=True
    )


class ForderungBestandteil(Basis):
    """Bestandteil einer Forderung mit seiner Buchung (Kap. 4.2, 4.3).

    Ein Erfassungsfehler wird storniert und neu erfasst; die stornierte Zeile bleibt. Die
    Kennung vergibt das Programm nach der Art; sie kommt je Forderung nur einmal vor, auch nach
    einem Storno. Was der Nutzer dazuschreibt, steht verschlüsselt in der Bezeichnung.
    """

    __tablename__ = "forderung_bestandteil"
    __table_args__ = (
        CheckConstraint(f"art IN ({_werte(BESTANDTEILARTEN)})", name="art"),
        CheckConstraint("ursprungsbetrag > 0", name="ursprungsbetrag_positiv"),
        CheckConstraint("kennung <> ''", name="kennung_nicht_leer"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)", name="texte_version"
        ),
        UniqueConstraint("forderung_id", "kennung"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), index=True)
    kennung: Mapped[str] = mapped_column(Text)
    bezeichnung: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    art: Mapped[str] = mapped_column(Text)
    konto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("konto.id"), unique=True)
    buchung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buchung.id"), unique=True)
    ursprungsbetrag: Mapped[Decimal] = mapped_column(BetragTyp())
    entstanden_am: Mapped[date | None] = mapped_column(Date)
    faellig_am: Mapped[date | None] = mapped_column(Date)
    kenntnis_am: Mapped[date | None] = mapped_column(Date)
    storniert_am: Mapped[date | None] = mapped_column(Date)
    # Reihenfolge der Eingabe (E-35); vergibt die Datenbank.
    laufnummer: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class ForderungZinsregel(Basis):
    """Zinsregel eines Bestandteils (Kap. 5.2). Zinsen einer Forderung werden nie gebucht,
    deshalb hat sie kein Konto und lässt sich ersetzen."""

    __tablename__ = "forderung_zinsregel"
    __table_args__ = (
        CheckConstraint(f"typ IN ({_werte(Zinsregeltyp)})", name="typ"),
        CheckConstraint("(typ = 'basiszins_plus') = (aufschlag IS NOT NULL)", name="aufschlag"),
        CheckConstraint("(typ = 'fest') = (satz IS NOT NULL)", name="satz"),
        CheckConstraint("typ = 'keine' OR ab IS NOT NULL", name="ab_verzinslich"),
        CheckConstraint("typ <> 'keine' OR bis IS NULL", name="bis_nicht_bei_keine"),
        CheckConstraint("bis IS NULL OR ab IS NULL OR bis >= ab", name="bis_nicht_vor_ab"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    bestandteil_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("forderung_bestandteil.id"), index=True
    )
    typ: Mapped[str] = mapped_column(Text)
    # Prozentpunkte bzw. Prozent; NUMERIC ohne Skala rundet nie (kein Betrag).
    aufschlag: Mapped[Decimal | None] = mapped_column(Numeric())
    satz: Mapped[Decimal | None] = mapped_column(Numeric())
    ab: Mapped[date | None] = mapped_column(Date)
    bis: Mapped[date | None] = mapped_column(Date)


class ForderungTitel(Basis):
    """Ein Titel über die Forderung (Kap. 4.5); Stelle und Aktenzeichen verschlüsselt."""

    __tablename__ = "forderung_titel"
    __table_args__ = (
        CheckConstraint(f"art IN ({_werte(Forderungstitelart)})", name="art"),
        CheckConstraint("land ~ '^[A-Z]{2}$'", name="land"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (stelle IS NULL AND aktenzeichen IS NULL)",
            name="texte_version",
        ),
        UniqueConstraint("forderung_id", "id"),  # Ziel des Verweises aus forderung_ereignis
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), index=True)
    art: Mapped[str] = mapped_column(Text)
    stelle: Mapped[bytes | None] = mapped_column(LargeBinary)
    aktenzeichen: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    land: Mapped[str | None] = mapped_column(Text)
    erlassen_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()
    laufnummer: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


_TYPEN: Final = ", ".join(
    f"'{typ}'"
    for typ in (Ereignistyp.ZAHLUNG.value, ZURUECKGEGEBEN, *(t.value for t in EREIGNISTYPEN))
)


class ForderungEreignis(Basis):
    """Ereignis einer Forderung (Kap. 4.5). Bei ``zahlung`` verweist es auf die Buchung; ein
    solches Ereignis wird nie geändert oder gelöscht, nur seine Buchung storniert (E-26)."""

    __tablename__ = "forderung_ereignis"
    __table_args__ = (
        CheckConstraint(f"typ IN ({_TYPEN})", name="typ"),
        CheckConstraint("(typ = 'zahlung') = (buchung_id IS NOT NULL)", name="buchung_bei_zahlung"),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="details_objekt"),
        ForeignKeyConstraint(
            ["forderung_id", "titel_id"], ["forderung_titel.forderung_id", "forderung_titel.id"]
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), index=True)
    typ: Mapped[str] = mapped_column(Text)
    datum: Mapped[date] = mapped_column(Date)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"), unique=True)
    titel_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    erfasst_am: Mapped[datetime] = _angelegt_am()


class ForderungDokument(Basis):
    """Dokument einer Forderung (Kap. 4.5); es gehört zu keiner Akte und keinem Gläubiger. Das
    und den gemeinsamen Haushalt prüft ein Trigger (Migration 0047)."""

    __tablename__ = "forderung_dokument"
    __table_args__ = (
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)", name="texte_version"
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), index=True)
    dokument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dokument.id", ondelete="CASCADE"), unique=True
    )
    bezeichnung: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    datum_schreiben: Mapped[date | None] = mapped_column(Date)
    versendet_am: Mapped[date | None] = mapped_column(Date)
    entwurf: Mapped[bool] = mapped_column(Boolean, server_default=false())


class ForderungWiedervorlage(Basis):
    """Eingetragener Termin an einer Forderung (Kap. 4.5); Betreff und Notiz verschlüsselt."""

    __tablename__ = "forderung_wiedervorlage"
    __table_args__ = (CheckConstraint("schluesselversion >= 1", name="schluesselversion"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    forderung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forderung.id"), index=True)
    betreff: Mapped[bytes] = mapped_column(LargeBinary)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    faellig_am: Mapped[date] = mapped_column(Date)
    erledigt_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()
