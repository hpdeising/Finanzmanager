# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Konten (Fachkonzept Kap. 4.5, E-68, E-62)."""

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
    Text,
    UniqueConstraint,
    false,
    func,
    select,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.kern.db import Basis, BetragTyp
from app.kern.ledger import Konto

NAME_LAENGE: Final = 200
GEGENUEBER_LAENGE: Final = 1_000
ZWECK_LAENGE: Final = 10_000
NOTIZ_LAENGE: Final = 20_000


class Kontotyp(StrEnum):
    GIRO = "giro"
    SPAREN = "sparen"
    BARGELD = "bargeld"
    KREDITKARTE = "kreditkarte"
    GELDMARKTFONDS = "geldmarktfonds"
    """Geldmarktfonds mit festem Anteilspreis 1,00 (E-84)."""


class Herkunft(StrEnum):
    HAND = "hand"
    IMPORT = "import"


class Umsatzstand(StrEnum):
    GEBUCHT = "gebucht"
    MOEGLICHE_DUBLETTE = "moegliche_dublette"
    DUBLETTE = "dublette"
    STORNIERT = "storniert"


def _werte(aufzaehlung: type[StrEnum]) -> str:
    return ", ".join(f"'{wert.value}'" for wert in aufzaehlung)


class Kategorierichtung(StrEnum):
    EINNAHME = "einnahme"
    AUSGABE = "ausgabe"


class Suchfeld(StrEnum):
    GEGENUEBER = "gegenueber"
    ZWECK = "zweck"
    BEIDES = "beides"


class Bankkonto(Basis):
    """Ein eigenes Konto. Es gehört dem, der es anlegt; Haushalt, Eigentümer und das Konto im
    Buchungskern ändern sich nie (Rechte der Laufzeitrolle, Migration 0043). Seine Währung steht
    am Konto im Buchungskern (E-77).

    Fester Punkt ist der bekannte Stand am Ende des Tages ``bekannt_am``; beide fehlen, wenn die
    Person ihn nicht kennt. ``bekannt_offen``: An diesem Tag konnten danach noch Umsätze folgen.
    Der Anfangsbestand gilt am Anfang des Tages ``anfang_am`` und ist daraus berechnet (Kap. 5.8,
    E-76). ``anfang_buchung_id`` fehlt genau bei 0,00 €. Bei einer Kreditkarte ist ein offener
    Betrag negativ (Kap. 4.2).

    Ein Unterkonto verweist auf sein Hauptkonto. Ist es ein ``topf``, zählt die Bank sein Geld im
    Stand des Kontos ``hauptkonto_id`` mit; dessen bekannter Stand gilt dann für beide zusammen
    (Kap. 5.10, E-78).
    """

    __tablename__ = "bankkonto"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["hauptkonto_id", "eigentuemer_id"], ["bankkonto.id", "bankkonto.eigentuemer_id"]
        ),
        UniqueConstraint("id", "haushalt_id"),
        UniqueConstraint("id", "eigentuemer_id", name="uq_bankkonto_id_eigentuemer_id"),
        UniqueConstraint("konto_id"),
        UniqueConstraint("anfang_buchung_id"),
        CheckConstraint(f"art IN ({_werte(Kontotyp)})", name="art"),
        CheckConstraint(
            "(anfangsbestand = 0) = (anfang_buchung_id IS NULL)", name="anfang_gebucht"
        ),
        CheckConstraint("geschlossen_am >= anfang_am", name="geschlossen_am"),
        CheckConstraint("(bekannter_stand IS NULL) = (bekannt_am IS NULL)", name="bekannt"),
        CheckConstraint("NOT bekannt_offen OR bekannt_am IS NOT NULL", name="bekannt_offen"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("hauptkonto_id <> id", name="hauptkonto"),
        CheckConstraint(
            "NOT topf OR (hauptkonto_id IS NOT NULL AND iban IS NULL AND art <> 'kreditkarte')",
            name="topf",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    hauptkonto_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    topf: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    art: Mapped[str] = mapped_column(Text)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    bank: Mapped[bytes | None] = mapped_column(LargeBinary)
    iban: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    bekannter_stand: Mapped[Decimal | None] = mapped_column(BetragTyp)
    bekannt_am: Mapped[date | None] = mapped_column(Date)
    bekannt_offen: Mapped[bool] = mapped_column(Boolean, server_default=false())
    anfangsbestand: Mapped[Decimal] = mapped_column(BetragTyp)
    anfang_am: Mapped[date] = mapped_column(Date)
    anfang_buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"))
    sichtbar: Mapped[bool] = mapped_column(Boolean, server_default=false())
    geschlossen_am: Mapped[date | None] = mapped_column(Date)
    konto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("konto.id"))
    waehrung: Mapped[str] = column_property(
        select(Konto.waehrung).where(Konto.id == konto_id).scalar_subquery()
    )
    """Währung des Kontos im Buchungskern; nur zum Lesen."""
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Kontomerkmal(Basis):
    """Woran eine Datei ein Konto erkennen lässt, und welches die Person dazu gewählt hat
    (Kap. 8, E-78). Ohne ``bankkonto_id`` hat sie es ausgelassen."""

    __tablename__ = "konto_merkmal"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["bankkonto_id", "eigentuemer_id"], ["bankkonto.id", "bankkonto.eigentuemer_id"]
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    bankkonto_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    merkmal: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)


class Auszugsformat(StrEnum):
    """Wie eine Datei gelesen wurde: allgemeines Format oder Vorlage einer Bank."""

    CSV = "csv"
    CAMT053 = "camt053"
    REVOLUT = "revolut"
    REVOLUT_GELDMARKT = "revolut_geldmarkt"


class Fondszeile(Basis):
    """Zeile im Auszug eines Geldmarktfonds, aus der kein Umsatz wird: eine Wiederanlage oder der
    Kauf daraus (Kap. 5.11, E-84). ``datei_id`` ist die ihres Imports."""

    __tablename__ = "fonds_zeile"
    __table_args__ = (
        ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"], ["bankkonto.id", "bankkonto.haushalt_id"]
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    bankkonto_id: Mapped[uuid.UUID] = mapped_column(index=True)
    datei_id: Mapped[uuid.UUID] = mapped_column(index=True)
    merkmal: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)


class Gegenseitenantwort(StrEnum):
    """Was die Person zu einem eigenen Konto gesagt hat, das nur als Gegenseite vorkommt."""

    KONTO = "konto"
    UMSCHICHTUNG = "umschichtung"
    """Zählt als Umschichtung, ohne ein Konto zu nennen."""
    FREMD = "fremd"
    """Gehört ihr nicht; nicht wieder fragen."""


class Gegenseite(Basis):
    """Antwort zu einem Konto, das nur als Gegenseite vorkommt (Kap. 5.10, E-80).

    ``kennung`` sagt, woran es zu erkennen ist, ``text``, was in den Umsätzen stand.
    ``konto_neu``: Das Konto entstand mit dieser Antwort und geht mit ihr, solange es leer ist.
    """

    __tablename__ = "gegenseite"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["bankkonto_id", "eigentuemer_id"], ["bankkonto.id", "bankkonto.eigentuemer_id"]
        ),
        UniqueConstraint("id", "haushalt_id"),
        CheckConstraint(f"antwort IN ({_werte(Gegenseitenantwort)})", name="antwort"),
        CheckConstraint("(antwort = 'konto') = (bankkonto_id IS NOT NULL)", name="bankkonto"),
        CheckConstraint("NOT konto_neu OR antwort = 'konto'", name="konto_neu"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kennung: Mapped[bytes] = mapped_column(LargeBinary)
    text: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    antwort: Mapped[str] = mapped_column(Text)
    bankkonto_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    konto_neu: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Namensherkunft(StrEnum):
    HAND = "hand"
    AUSZUG = "auszug"
    """Kontoinhaber aus einer CAMT.053-Datei."""


class EigenerName(Basis):
    """Name, auf den Konten der Person laufen (Kap. 8, E-80)."""

    __tablename__ = "eigener_name"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(f"herkunft IN ({_werte(Namensherkunft)})", name="herkunft"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    herkunft: Mapped[str] = mapped_column(Text)


class Umsatzimport(Basis):
    """Ein Import in ein eigenes Konto (Kap. 8). Ohne Dateiname; die Datei wird nicht
    aufbewahrt. Ein Schlusssaldo laut Datei ist ein Soll, wenn er negativ ist. Importe derselben
    Datei in mehrere Konten haben dieselbe ``datei_id``; ihre Umsätze können auch in Töpfen des
    Kontos stehen (E-78)."""

    __tablename__ = "umsatz_import"
    __table_args__ = (
        ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"], ["bankkonto.id", "bankkonto.haushalt_id"]
        ),
        UniqueConstraint("id", "haushalt_id"),
        CheckConstraint(f"format IN ({_werte(Auszugsformat)})", name="format"),
        CheckConstraint("zeilen >= 1", name="zeilen"),
        CheckConstraint("bis >= von", name="zeitraum"),
        CheckConstraint("(schlusssaldo IS NULL) = (schlusssaldo_am IS NULL)", name="schlusssaldo"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    bankkonto_id: Mapped[uuid.UUID] = mapped_column(index=True)
    datei_id: Mapped[uuid.UUID] = mapped_column(index=True)
    format: Mapped[str] = mapped_column(Text)
    zeilen: Mapped[int] = mapped_column(Integer)
    von: Mapped[date] = mapped_column(Date)
    bis: Mapped[date] = mapped_column(Date)
    schlusssaldo: Mapped[Decimal | None] = mapped_column(BetragTyp)
    schlusssaldo_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UmsatzZeile(Basis):
    """Ein Umsatz eines Kontos; Eingänge positiv, Ausgänge negativ (Kap. 4.5).

    Nur im Stand ``gebucht`` hat er eine geltende Buchung und zählt zum Kontostand. Konto, Tag
    und Betrag ändern sich nie; ein Fehler wird durch Storno und einen neuen Umsatz korrigiert.
    """

    __tablename__ = "umsatz"
    __table_args__ = (
        ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"], ["bankkonto.id", "bankkonto.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["import_id", "haushalt_id"], ["umsatz_import.id", "umsatz_import.haushalt_id"]
        ),
        ForeignKeyConstraint(
            ["gegenseite_id", "haushalt_id"], ["gegenseite.id", "gegenseite.haushalt_id"]
        ),
        UniqueConstraint("buchung_id"),
        CheckConstraint("betrag <> 0", name="betrag"),
        CheckConstraint(f"herkunft IN ({_werte(Herkunft)})", name="herkunft"),
        CheckConstraint("(herkunft = 'import') = (import_id IS NOT NULL)", name="import"),
        CheckConstraint(f"stand IN ({_werte(Umsatzstand)})", name="stand"),
        CheckConstraint("(stand = 'gebucht') = (buchung_id IS NOT NULL)", name="gebucht"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (num_nonnulls(gegenueber, gegen_iban,"
            " verwendungszweck, notiz, merkmal) = 0)",
            name="texte_version",
        ),
        CheckConstraint("gebuehr <> 0", name="gebuehr"),
        CheckConstraint("NOT umgeschichtet OR stand = 'gebucht'", name="umgeschichtet"),
        CheckConstraint("gegenseite_id IS NULL OR stand = 'gebucht'", name="gegenseite"),
        CheckConstraint(
            "NOT war_umgeschichtet OR gegenseite_id IS NOT NULL", name="war_umgeschichtet"
        ),
        CheckConstraint("(position IS NULL) = (import_id IS NULL)", name="position"),
        CheckConstraint("gleicht_id IS NULL OR stand <> 'gebucht'", name="gleicht_stand"),
        CheckConstraint("gleicht_id <> id", name="gleicht_anderem"),
        Index(None, "bankkonto_id", "buchungstag"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
        insert_sentinel=True,  # damit viele zusammen eingefügt werden, nicht einzeln
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    bankkonto_id: Mapped[uuid.UUID] = mapped_column()
    import_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    position: Mapped[int | None] = mapped_column(Integer)
    buchungstag: Mapped[date] = mapped_column(Date)
    valuta: Mapped[date | None] = mapped_column(Date)
    betrag: Mapped[Decimal] = mapped_column(BetragTyp)
    gegenueber: Mapped[bytes | None] = mapped_column(LargeBinary)
    gegen_iban: Mapped[bytes | None] = mapped_column(LargeBinary)
    verwendungszweck: Mapped[bytes | None] = mapped_column(LargeBinary)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    merkmal: Mapped[bytes | None] = mapped_column(LargeBinary)
    """Woran eine Zeile aus einer Vorlage wiederzuerkennen ist (Kap. 8, E-78)."""
    begonnen_am: Mapped[date | None] = mapped_column(Date)
    gebuehr: Mapped[Decimal | None] = mapped_column(BetragTyp)
    """Laut Auszug; im Betrag schon enthalten, positiv heißt abgezogen."""
    umgeschichtet: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    """Geht auf ein Konto oder kommt von einem, das nicht im Programm steht (Kap. 5.10)."""
    gegenseite_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    """Antwort, nach der er eingeordnet ist (E-80); sie bleibt auch an einer Umbuchung daraus."""
    war_umgeschichtet: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    """War schon Umschichtung, bevor ihn ``gegenseite_id`` einordnete."""
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    herkunft: Mapped[str] = mapped_column(Text)
    stand: Mapped[str] = mapped_column(Text)
    nach_stand: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    """Er trägt den Tag des bekannten Stands, kam aber erst danach (Kap. 5.8, E-76)."""
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"))
    gleicht_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("umsatz.id"), index=True)
    """Umsatz desselben Kontos oder eines seiner Töpfe, dem eine mögliche oder bestätigte Dublette
    gleicht (Kap. 8)."""
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Kategorie(Basis):
    """Eine Kategorie einer Person, für Einnahmen oder für Ausgaben. Sie ist eine Angabe am
    Umsatz, kein Konto (E-68). Eine ausgeblendete steht nicht mehr zur Wahl, bleibt aber an ihren
    Umsätzen."""

    __tablename__ = "kategorie"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(f"richtung IN ({_werte(Kategorierichtung)})", name="richtung"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    richtung: Mapped[str] = mapped_column(Text)
    ausgeblendet: Mapped[bool] = mapped_column(Boolean, server_default=false())
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UmsatzKategorie(Basis):
    """Teil eines Umsatzes in einer Kategorie, mit dem Vorzeichen des Umsatzes.

    Die Teile eines Umsatzes ergeben zusammen seinen Betrag; die Datenbank prüft das am Ende der
    Transaktion (Migration 0044).
    """

    __tablename__ = "umsatz_kategorie"
    __table_args__ = (CheckConstraint("betrag <> 0", name="betrag"),)

    umsatz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("umsatz.id"), primary_key=True)
    kategorie_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("kategorie.id"), primary_key=True, index=True
    )
    betrag: Mapped[Decimal] = mapped_column(BetragTyp)


class GegenseiteVorher(Basis):
    """Kategorie oder Zahlung, die ein Umsatz hatte, bevor ihn eine Antwort mitnahm (Kap. 5.10,
    Nummer 26, E-80); für den Rückweg."""

    __tablename__ = "gegenseite_vorher"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(kategorie_id, buchung_id) = 1"
            " AND (kategorie_id IS NULL) = (betrag IS NULL)"
            " AND (buchung_id IS NULL) = (quelle IS NULL)"
            " AND (buchung_id IS NULL) = (ziel IS NULL)"
            " AND (euro_betrag IS NULL OR buchung_id IS NOT NULL)",
            name="art",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    umsatz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("umsatz.id"), index=True)
    kategorie_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kategorie.id", ondelete="CASCADE"), index=True
    )
    betrag: Mapped[Decimal | None] = mapped_column(BetragTyp)
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"))
    quelle: Mapped[str | None] = mapped_column(Text)
    ziel: Mapped[str | None] = mapped_column(Text)
    euro_betrag: Mapped[Decimal | None] = mapped_column(BetragTyp)


class Kategorieregel(Basis):
    """„Gegenüber oder Zweck enthält …“; die erste passende Regel schlägt ihre Kategorie vor, ohne
    Kategorie eine Umschichtung (E-78)."""

    __tablename__ = "kategorie_regel"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(f"sucht_in IN ({_werte(Suchfeld)})", name="sucht_in"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kategorie_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kategorie.id", ondelete="CASCADE"), index=True
    )
    suchtext: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    sucht_in: Mapped[str] = mapped_column(Text)
    reihenfolge: Mapped[int] = mapped_column(Integer)


class Budget(Basis):
    """Monatsbetrag einer Kategorie ab einem Monat, bis ein späterer Eintrag ihn ablöst.

    Ohne Betrag gibt es ab diesem Monat kein Budget mehr.
    """

    __tablename__ = "budget"
    __table_args__ = (
        UniqueConstraint("kategorie_id", "gilt_ab"),
        CheckConstraint("monatsbetrag > 0", name="monatsbetrag"),
        CheckConstraint("EXTRACT(day FROM gilt_ab) = 1", name="gilt_ab"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    kategorie_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kategorie.id", ondelete="CASCADE"))
    monatsbetrag: Mapped[Decimal | None] = mapped_column(BetragTyp)
    gilt_ab: Mapped[date] = mapped_column(Date)


class UmsatzVerknuepfung(Basis):
    """Buchung eines anderen Moduls, zu der ein Umsatz gehört (E-68, E-72).

    ``quelle`` ist die Kennung der Zuordnungsquelle im Kern, ``ziel`` die Kennung, die dieses
    Modul vergibt; daraus liest die Oberfläche die Bezeichnung nach den Rechten der Person.
    ``euro_betrag`` steht nur an einem Umsatz in fremder Währung: der Teil in Euro, den das andere
    Modul gebucht hat (E-77).
    """

    __tablename__ = "umsatz_verknuepfung"
    __table_args__ = (
        UniqueConstraint("buchung_id"),
        CheckConstraint("euro_betrag > 0", name="euro_betrag"),
    )

    umsatz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("umsatz.id"), primary_key=True)
    buchung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buchung.id"), primary_key=True)
    quelle: Mapped[str] = mapped_column(Text)
    ziel: Mapped[str] = mapped_column(Text)
    euro_betrag: Mapped[Decimal | None] = mapped_column(BetragTyp)


class Umbuchung(Basis):
    """Abgang auf einem und Zugang auf einem anderen eigenen Konto (E-68).

    Haben die Konten verschiedene Währungen, ist es ein Umtausch (E-77). Dann kann im Abgang eine
    Gebühr in seiner Währung enthalten sein; sie ist eine Ausgabe in der genannten Kategorie.
    """

    __tablename__ = "umbuchung"
    __table_args__ = (
        UniqueConstraint("zugang_id"),
        CheckConstraint(
            "(gebuehr IS NULL) = (gebuehr_kategorie_id IS NULL)"
            " AND (gebuehr IS NULL OR gebuehr > 0)",
            name="gebuehr",
        ),
    )

    abgang_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("umsatz.id"), primary_key=True)
    zugang_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("umsatz.id"))
    gebuehr: Mapped[Decimal | None] = mapped_column(BetragTyp)
    gebuehr_kategorie_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kategorie.id"), index=True
    )
