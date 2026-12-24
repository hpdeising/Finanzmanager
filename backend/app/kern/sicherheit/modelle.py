# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer, Sitzung, Schlüsselumschläge und Sperre je Gerät (Fachkonzept 4.5, 11.1).

Migrationen 0006, 0007, 0017, 0018, 0020, 0021, 0022 und 0038. Kern-Tabellen; sie verweisen nur auf
Kern-Tabellen (E-17). Die Rechte der Laufzeitrolle setzt die Migration: Benutzer werden nie
gelöscht, an ihnen ändern sich nur Passwort-Hash, die Sperre des Heimnetzes, Verwalter und
deaktiviert am; an einer Sitzung nur der Zeitpunkt der letzten Aktivität und, beim
Schlüsselwechsel, der umschlossene DEK. Ein Schlüsselumschlag wird neu umschlossen oder
bestätigt und nur beim Entfernen seines Benutzers gelöscht (E-52); der Umschlag des Zugangs
eines Sprachmodells auch beim Widerruf und den anderen Wegen, die den Zugang beenden (M9c).
Sperren je Gerät und Fehlversuche legt die Laufzeitrolle an und löscht sie wieder.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis


class Benutzer(Basis):
    __tablename__ = "benutzer"
    __table_args__ = (
        UniqueConstraint("id", "haushalt_id"),
        CheckConstraint(
            "char_length(anmeldename) BETWEEN 1 AND 100"
            " AND anmeldename = btrim(anmeldename)"
            " AND anmeldename !~ '[[:cntrl:]]'",
            name="anmeldename_format",
        ),
        CheckConstraint("passwort_hash LIKE '$argon2id$%'", name="passwort_argon2id"),
        Index(
            "uq_benutzer_anmeldename",
            "haushalt_id",
            func.lower(sql_text("anmeldename")),
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"))
    anmeldename: Mapped[str] = mapped_column(Text)
    passwort_hash: Mapped[str] = mapped_column(Text)
    heimnetz_gesperrt_bis: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Bis dahin sind alle Geräte im Heimnetz gesperrt (mehr als 50 Fehlversuche in 15 Minuten)."""
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    verwalter: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    """Lädt ein, entfernt, ernennt Verwalter, wechselt die Betriebsart (E-53). Ein Trigger hält
    mindestens einen aktiven Verwalter je Haushalt (Migration 0018)."""
    deaktiviert_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Gesetzt, wenn ein Verwalter den Benutzer entfernt hat (E-52); die Zeile bleibt."""
    behalten_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Gesetzt, wenn ein Verwalter die Person nach einer Wiederherstellung, die sie
    zurückgebracht hat, bewusst behalten hat (E-56, Entscheidung vom 15.12.2026; Migration 0024).
    Ein jüngerer Eintrag ``wiederherstellen`` im Audit-Log macht sie wieder zur zurückgekehrten
    Person."""


class Sitzung(Basis):
    """Serverseitige Sitzung; gespeichert ist nur der SHA-256 des Tokens."""

    __tablename__ = "sitzung"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        CheckConstraint("csrf_token ~ '^[0-9a-f]{64}$'", name="csrf_token_format"),
        CheckConstraint("zuletzt_aktiv >= angelegt_am", name="aktiv_nach_beginn"),
        CheckConstraint("octet_length(dek) = 60", name="dek_laenge"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), index=True)
    csrf_token: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    zuletzt_aktiv: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    dek: Mapped[bytes] = mapped_column(LargeBinary)
    """DEK, umschlossen mit einem Schlüssel aus dem Token (``umschliesse_fuer_sitzung``)."""
    schluesselversion: Mapped[int] = mapped_column(Integer)
    """Version dieses DEK; weicht sie von der aktuellen des Haushalts ab, endet die Sitzung
    (E-52, Migration 0022)."""


class SchluesselUmschlag(Basis):
    """Schlüssel eines Benutzers, umschlossen mit Passwort, Wiederherstellungsschlüssel oder ab
    M9c dem Zugangstoken eines Sprachmodells (``sprachmodell``, Fachkonzept 11.1, E-64).

    ``inhalt`` sagt, was umschlossen ist: bis M9 der DEK (``dek``), ab M9a der private Schlüssel
    des Benutzers (``privat``, E-51). Umschläge aus der Zeit vor M9a stellt die erste Anmeldung
    nach dem Update um (E-56).
    """

    __tablename__ = "schluessel_umschlag"
    __table_args__ = (
        CheckConstraint("art IN ('passwort', 'wiederherstellung', 'sprachmodell')", name="art"),
        CheckConstraint("inhalt IN ('dek', 'privat')", name="inhalt"),
        CheckConstraint("octet_length(salz) = 16", name="salz_laenge"),
        CheckConstraint("octet_length(umschlag) = 60", name="umschlag_laenge"),
        CheckConstraint(
            "kdf_speicher >= 8 * kdf_parallel AND kdf_durchlaeufe >= 1 AND kdf_parallel >= 1",
            name="kdf_parameter",
        ),
        CheckConstraint(
            "art = 'wiederherstellung' OR bestaetigt_am IS NULL",
            name="bestaetigt_nur_wiederherstellung",
        ),
        CheckConstraint(
            "(art = 'sprachmodell') = (kdf_speicher IS NULL)"
            " AND (kdf_speicher IS NULL) = (kdf_durchlaeufe IS NULL)"
            " AND (kdf_speicher IS NULL) = (kdf_parallel IS NULL)",
            name="kdf_nur_mit_argon2",
        ),
        CheckConstraint("art <> 'sprachmodell' OR inhalt = 'privat'", name="sprachmodell_privat"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    art: Mapped[str] = mapped_column(Text, primary_key=True)
    salz: Mapped[bytes] = mapped_column(LargeBinary)
    kdf_speicher: Mapped[int | None] = mapped_column(Integer)
    """Parameter von Argon2id; leer nur bei ``sprachmodell`` (HKDF-SHA256, Migration 0038)."""
    kdf_durchlaeufe: Mapped[int | None] = mapped_column(Integer)
    kdf_parallel: Mapped[int | None] = mapped_column(Integer)
    inhalt: Mapped[str] = mapped_column(Text)
    umschlag: Mapped[bytes] = mapped_column(LargeBinary)
    umschlossen_am: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    bestaetigt_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Benutzerschluessel(Basis):
    """Öffentlicher Schlüssel (X25519) eines Benutzers (E-51).

    Der private Schlüssel steht nur umschlossen in ``schluessel_umschlag`` (``inhalt =
    'privat'``). An den öffentlichen stellt der Server den DEK zu, ohne Passwörter zu kennen.
    """

    __tablename__ = "benutzerschluessel"
    __table_args__ = (CheckConstraint("octet_length(oeffentlich) = 32", name="oeffentlich_laenge"),)

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    oeffentlich: Mapped[bytes] = mapped_column(LargeBinary)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DekUmschlag(Basis):
    """DEK als HPKE-Umschlag an den öffentlichen Schlüssel eines Benutzers (E-51, RFC 9180).

    ``umschlag`` ist gekapselter Schlüssel (32 Byte) und Chiffrat (48 Byte); die
    Kontextinformation von HPKE nennt Haushalt, Benutzer und Schlüsselversion.
    """

    __tablename__ = "dek_umschlag"
    __table_args__ = (
        CheckConstraint("schluesselversion >= 1", name="schluesselversion_positiv"),
        CheckConstraint("octet_length(umschlag) = 80", name="umschlag_laenge"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("benutzerschluessel.benutzer_id"), primary_key=True
    )
    schluesselversion: Mapped[int] = mapped_column(Integer, primary_key=True)
    umschlag: Mapped[bytes] = mapped_column(LargeBinary)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Einladung(Basis):
    """Offene Einladung einer weiteren Person in den Haushalt (E-51, Migration 0021).

    ``umschlag`` ist der DEK, umschlossen mit einem Schlüssel aus dem Einladungscode (Argon2id
    mit eigenem Salz, AES-256-GCM; die Zusatzdaten nennen Haushalt und Einladung). Der Code
    steht nirgends. ``betriebsart`` wählt der Verwalter nur, solange der Haushalt ``einzel``
    ist; die Annahme übernimmt sie (E-53). Die Laufzeitrolle legt Einladungen an und löscht
    sie bei Annahme, Rückzug und Ablauf; sie ändert keine.
    """

    __tablename__ = "einladung"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eingeladen_von", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(
            "betriebsart IN ('haushalt_gemeinsam', 'haushalt_getrennt')", name="betriebsart"
        ),
        CheckConstraint("octet_length(salz) = 16", name="salz_laenge"),
        CheckConstraint("octet_length(umschlag) = 60", name="umschlag_laenge"),
        CheckConstraint(
            "kdf_speicher >= 8 * kdf_parallel AND kdf_durchlaeufe >= 1 AND kdf_parallel >= 1",
            name="kdf_parameter",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eingeladen_von: Mapped[uuid.UUID] = mapped_column()
    betriebsart: Mapped[str | None] = mapped_column(Text)
    salz: Mapped[bytes] = mapped_column(LargeBinary)
    kdf_speicher: Mapped[int] = mapped_column(Integer)
    kdf_durchlaeufe: Mapped[int] = mapped_column(Integer)
    kdf_parallel: Mapped[int] = mapped_column(Integer)
    umschlag: Mapped[bytes] = mapped_column(LargeBinary)
    gueltig_bis: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class GeraeteSperre(Basis):
    """Fehlversuche in Folge und Sperre eines Benutzers auf einem Gerät (Fachkonzept 11.1).

    ``geraet`` ist der HMAC-SHA-256 der Adresse (``app.kern.sicherheit.geraet``) oder ``lokal``
    für den Rechner der Installation; die Adresse selbst steht nirgends.
    """

    __tablename__ = "geraetesperre"
    __table_args__ = (
        CheckConstraint("geraet ~ '^([0-9a-f]{64}|lokal)$'", name="geraet_format"),
        CheckConstraint("fehlversuche >= 0", name="fehlversuche_nicht_negativ"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    geraet: Mapped[str] = mapped_column(Text, primary_key=True)
    fehlversuche: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    gesperrt_bis: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Fehlversuch(Basis):
    """Zeitpunkt eines Fehlversuchs; zählt für die Sperre des Heimnetzes (Fachkonzept 11.1)."""

    __tablename__ = "fehlversuch"
    __table_args__ = (Index("ix_fehlversuch_benutzer_id_zeitpunkt", "benutzer_id", "zeitpunkt"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"))
    zeitpunkt: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Schluesselwechsel(Basis):
    """Wechsel des DEK nach dem Entfernen eines Benutzers (E-52, Migration 0022).

    Solange der Wechsel läuft, steht der alte DEK hier, umschlossen mit dem neuen (AES-256-GCM;
    die Zusatzdaten nennen Haushalt und beide Schlüsselversionen). Ist alles neu verschlüsselt,
    setzt die Anwendung ``beendet_am`` und löscht den alten DEK. Je Haushalt läuft höchstens ein
    Wechsel.
    """

    __tablename__ = "schluesselwechsel"
    __table_args__ = (
        CheckConstraint("alte_version >= 1 AND neue_version = alte_version + 1", name="versionen"),
        CheckConstraint(
            "(beendet_am IS NULL AND alter_dek IS NOT NULL AND octet_length(alter_dek) = 60)"
            " OR (beendet_am IS NOT NULL AND alter_dek IS NULL AND beendet_am >= begonnen_am)",
            name="stand",
        ),
        Index(
            "ix_schluesselwechsel_laufend",
            "haushalt_id",
            unique=True,
            postgresql_where=sql_text("beendet_am IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"))
    alte_version: Mapped[int] = mapped_column(Integer)
    neue_version: Mapped[int] = mapped_column(Integer)
    alter_dek: Mapped[bytes | None] = mapped_column(LargeBinary)
    begonnen_am: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    beendet_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SprachmodellZugang(Basis):
    """Zugang eines Sprachmodells für eine Person (Fachkonzept 4.5, 11.1; E-64, M9c).

    Höchstens einer je Benutzer. Gespeichert ist nur der SHA-256 des Zugangstokens, nie das
    Token. Der Zugang hängt an seinem Umschlag in ``schluessel_umschlag`` (Art
    ``sprachmodell``); mit dem Umschlag verschwindet er (``ON DELETE CASCADE``).
    """

    __tablename__ = "sprachmodell_zugang"
    __table_args__ = (
        ForeignKeyConstraint(
            ["benutzer_id", "art"],
            ["schluessel_umschlag.benutzer_id", "schluessel_umschlag.art"],
            ondelete="CASCADE",
        ),
        CheckConstraint("art = 'sprachmodell'", name="art"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    art: Mapped[str] = mapped_column(Text, server_default=sql_text("'sprachmodell'"))
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ChatEinrichtung(Basis):
    """Einrichtung des Chats in der Akte für eine Person (Fachkonzept 4.5, 11.1; E-66, M9d).

    Höchstens eine je Benutzer; es gibt sie nur, solange der Chat eingeschaltet ist. Der
    API-Schlüssel ist mit dem DEK verschlüsselt und im Register der Texte angemeldet
    (``app.kern.texte.kern``); Benutzer und Zweck stehen damit in seinen Zusatzdaten.
    """

    __tablename__ = "chat_einrichtung"
    __table_args__ = (
        CheckConstraint(
            "anbieter IN ('anthropic', 'google', 'mistral', 'openai', 'anderer')", name="anbieter"
        ),
        CheckConstraint("(anbieter = 'anderer') = (adresse IS NOT NULL)", name="adresse"),
        CheckConstraint("char_length(adresse) BETWEEN 1 AND 500", name="adresse_laenge"),
        CheckConstraint("anbieter = 'anderer' OR schluessel IS NOT NULL", name="schluessel"),
        CheckConstraint("octet_length(schluessel) BETWEEN 29 AND 4028", name="schluessel_laenge"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("char_length(modell) BETWEEN 1 AND 200", name="modell_laenge"),
        CheckConstraint("char_length(denkaufwand) BETWEEN 1 AND 50", name="denkaufwand_laenge"),
        CheckConstraint(
            "modell IS NOT NULL OR (denkaufwand IS NULL AND antwort_hoechstens IS NULL)",
            name="nur_mit_modell",
        ),
        CheckConstraint("antwort_hoechstens >= 1", name="antwort_hoechstens"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    anbieter: Mapped[str] = mapped_column(Text)
    adresse: Mapped[str | None] = mapped_column(Text)
    schluessel: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int]
    modell: Mapped[str | None] = mapped_column(Text)
    denkaufwand: Mapped[str | None] = mapped_column(Text)
    antwort_hoechstens: Mapped[int | None]
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    geaendert_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
