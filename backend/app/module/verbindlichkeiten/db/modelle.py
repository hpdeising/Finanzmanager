# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Verbindlichkeiten (Fachkonzept Kap. 4.2, 4.3 und 4.5).

Die Tabellen des Moduls verweisen auf Kern-Tabellen, nie umgekehrt (E-17). Eine Zahlung ist
keine eigene Tabelle: Sie ist eine Buchung ``verbindlichkeiten.zahlung`` auf dem Zahlungskonto
der Akte (Kap. 4.3) und ein Ereignis ``zahlung``, das auf diese Buchung verweist (Kap. 4.5).
Auch der Ursprungsbetrag eines Bestandteils steht zusätzlich als Buchung
``verbindlichkeiten.entstehung`` im Ledger.

Der Status einer Akte hat keine Spalte; er wird berechnet (E-38).

Die CHECKs der Aufzählungen entstehen aus den Aufzählungen der Domain; die Migration nennt
dieselben Werte wörtlich, weil eine gemergte Migration sich nie ändert.
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime, time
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
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis, BetragTyp
from app.kern.zeit import ZEITZONE
from app.module.verbindlichkeiten.domain import (
    Anrechnungsregel,
    Bestandteilart,
    Glaeubigerart,
    Nachweis,
    Stelle,
    Tageszaehlung,
    Teilung,
    Titelart,
    Vertreterart,
    Wiedervorlagekategorie,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)

RICHTUNGEN: Final = ("verbindlichkeit", "forderung")
# Verschlüsselte Texte der Akte mit ihrer Länge in Zeichen (E-57, E-62).
AKTENTEXTE: Final = {"rechtsgrund": 1_000, "notiz": 20_000, "einschaetzung": 20_000}
# Verschlüsselte Notiz am Gläubiger mit ihrer Länge in Zeichen (E-57, E-62).
GLAEUBIGERTEXTE: Final = {"notiz": 20_000}
# Verschlüsselte Notiz am Vertreter mit ihrer Länge in Zeichen (E-59, E-62).
VERTRETERTEXTE: Final = {"notiz": 20_000}
# Verschlüsselte Notiz einer Wiedervorlage mit ihrer Länge in Zeichen (E-57, E-62).
WIEDERVORLAGETEXTE: Final = {"notiz": 20_000}
# Verschlüsselte Bezeichnung eines Schriftstücks an seiner Zuordnung (E-60, E-62).
SCHRIFTSTUECKTEXTE: Final = {"bezeichnung": 2_000}
# Text eines Schriftverkehrs (E-57), verschlüsselt (E-62).
EREIGNISTEXTE: Final = {"text": 10_000}
SCHRIFTRICHTUNGEN: Final = ("eingehend", "ausgehend", "intern")
# Kontaktangaben an Gläubiger und Vertreter: je eine Zeile ohne Steuerzeichen (E-57, E-59).
KONTAKTANGABEN: Final = ("ansprechpartner", "telefon", "email")
ZEILE: Final = 300
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM.
_UEBERHANG: Final = 28
QUELLEN_ZINSREGEL: Final = ("titel", "vertrag")
# Stufen einer Freigabe (E-54).
STUFEN: Final = ("lesen", "bearbeiten")
# Arten eines Herkunftsschlüssels und sein Muster (Kap. 4.5, E-63).
HERKUNFTSARTEN: Final = ("glaeubiger", "vertreter", "akte")
HERKUNFTSMUSTER: Final = "^[A-Za-z0-9_-]{1,64}$"
# Vorschläge eines Sprachmodells (Kap. 4.5, 11.1; E-64): Arten, Status und die Arten, die eine
# Akte brauchen.
VORSCHLAGSARTEN: Final = ("zahlung", "ereignis", "bestandteil", "wiedervorlage", "schriftverkehr")
VORSCHLAGSSTATUS: Final = ("offen", "uebernommen", "verworfen")
VORSCHLAG_MIT_AKTE: Final = ("zahlung", "ereignis", "bestandteil")
# Höchstlänge des verschlüsselten Inhalts eines Vorschlags in Byte.
VORSCHLAG_INHALT: Final = 262_144
# Chat in der Akte (M9d, E-66); Höchstlänge des verschlüsselten Inhalts einer Nachricht in Byte.
CHATROLLEN: Final = ("person", "modell")
CHATSTAENDE: Final = ("vollstaendig", "abgebrochen", "fehlgeschlagen")
CHAT_INHALT: Final = 1_300_000
# Höchstlänge des verschlüsselten Ergebnisses eines ausgelesenen Schreibens in Byte (E-67).
AUSLESUNG_ERGEBNIS: Final = 1_000_000


def werte_in(spalte: str, werte: Iterable[str]) -> str:
    """CHECK-Ausdruck ``spalte IN ('a', 'b', …)``; die Werte sind feste Bezeichner ohne '."""
    liste = ", ".join(f"'{wert}'" for wert in werte)
    return f"{spalte} IN ({liste})"


def _aufzaehlung(spalte: str, aufzaehlung: type[StrEnum]) -> str:
    return werte_in(spalte, (wert.value for wert in aufzaehlung))


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def zeile_ohne_steuerzeichen(spalte: str, zeichen: int) -> str:
    """CHECK-Ausdruck: eine Zeile mit 1 bis ``zeichen`` Zeichen, ohne Steuerzeichen."""
    return rf"char_length({spalte}) BETWEEN 1 AND {zeichen} AND {spalte} !~ '[\x01-\x1f]'"


class Glaeubiger(Basis):
    """Gläubiger einer Akte (Kap. 4.5, E-57).

    Art und Kontaktangaben (Ansprechpartner, Telefon, E-Mail) sind lesbar; die Notiz ist mit
    dem DEK verschlüsselt (E-62; angemeldet in ``db.texte``). ``schluesselversion`` ist ``NULL``
    genau dann, wenn der Gläubiger keine Notiz hat.

    ``vertreter`` und ``kontakt`` sind die freien Felder aus der Zeit vor M9b, im Klartext. Die
    Migration lässt sie stehen; beim nächsten Zugang mit dem DEK kommen sie in die Notiz und
    werden geleert (``glaeubiger.uebertrage_altangaben``). Neu geschrieben werden sie nie.
    """

    __tablename__ = "glaeubiger"
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_nicht_leer"),
        ForeignKeyConstraint(
            ["angelegt_von", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(_aufzaehlung("art", Glaeubigerart), name="art"),
        *(
            CheckConstraint(zeile_ohne_steuerzeichen(spalte, ZEILE), name=spalte)
            for spalte in KONTAKTANGABEN
        ),
        *(
            CheckConstraint(
                f"octet_length({spalte}) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * zeichen}",
                name=f"{spalte}_laenge",
            )
            for spalte, zeichen in GLAEUBIGERTEXTE.items()
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (notiz IS NULL)", name="texte_version"),
        UniqueConstraint("haushalt_id", "id"),  # Ziel von wiedervorlage
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    # Wer den Gläubiger angelegt hat; bestimmt seine Sichtbarkeit in haushalt_getrennt (E-54).
    angelegt_von: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(Text)
    anschrift: Mapped[str | None] = mapped_column(Text)
    iban: Mapped[str | None] = mapped_column(Text)
    vertreter: Mapped[str | None] = mapped_column(Text)
    kontakt: Mapped[str | None] = mapped_column(Text)
    # Ab M9b (E-57); ``NULL`` heißt: nicht angegeben.
    art: Mapped[str | None] = mapped_column(Text)
    ansprechpartner: Mapped[str | None] = mapped_column(Text)
    telefon: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)


class Vertreter(Basis):
    """Wer für einen Gläubiger schreibt, etwa Inkasso oder Rechtsanwalt (Kap. 4.5, E-59).

    Name, Art, Anschrift und Kontaktangaben sind lesbar, damit Listen und Auswahl ohne Umweg
    funktionieren; die Notiz ist mit dem DEK verschlüsselt (E-62; angemeldet in
    ``db.texte``). ``schluesselversion`` ist ``NULL`` genau dann, wenn es keine Notiz gibt.
    Sichtbar ist ein Vertreter wie ein Gläubiger (``rechte.vertreter_sichtbar``). Der
    Vertreter einer Akte zu einem Tag folgt aus den Ereignissen ``vertreterwechsel``.
    """

    __tablename__ = "vertreter"
    __table_args__ = (
        ForeignKeyConstraint(
            ["angelegt_von", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(_aufzaehlung("art", Vertreterart), name="art"),
        CheckConstraint(zeile_ohne_steuerzeichen("name", ZEILE), name="name"),
        *(
            CheckConstraint(zeile_ohne_steuerzeichen(spalte, ZEILE), name=spalte)
            for spalte in KONTAKTANGABEN
        ),
        *(
            CheckConstraint(
                f"octet_length({spalte}) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * zeichen}",
                name=f"{spalte}_laenge",
            )
            for spalte, zeichen in VERTRETERTEXTE.items()
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (notiz IS NULL)", name="texte_version"),
        UniqueConstraint("haushalt_id", "id"),  # Ziel von akte_aktenzeichen
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    # Wer den Vertreter angelegt hat; bestimmt seine Sichtbarkeit wie beim Gläubiger (E-54).
    angelegt_von: Mapped[uuid.UUID] = mapped_column(index=True)
    art: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    anschrift: Mapped[str | None] = mapped_column(Text)
    ansprechpartner: Mapped[str | None] = mapped_column(Text)
    telefon: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Akte(Basis):
    """Akte mit ihren Rechenvorgaben (Kap. 4.5, 5.1); Voreinstellungen wie in Kap. 5.1.

    Rechtsgrund, Notiz und Einschätzung sind mit dem DEK verschlüsselt (E-57, E-62; angemeldet
    in ``db.texte``); ``schluesselversion`` gilt für alle Texte der Zeile und ist ``NULL``
    genau dann, wenn die Akte keinen Text hat. In UTF-8 hat ein Zeichen höchstens 4 Byte.
    """

    __tablename__ = "akte"
    __table_args__ = (
        CheckConstraint(werte_in("richtung", RICHTUNGEN), name="richtung"),
        CheckConstraint(_aufzaehlung("anrechnung", Anrechnungsregel), name="anrechnung"),
        CheckConstraint(_aufzaehlung("tageszaehlung", Tageszaehlung), name="tageszaehlung"),
        CheckConstraint(_aufzaehlung("zinsbeginn", Zinsbeginn), name="zinsbeginn"),
        CheckConstraint(_aufzaehlung("zahltag", Zahltag), name="zahltag"),
        CheckConstraint(_aufzaehlung("teilung", Teilung), name="teilung"),
        CheckConstraint(
            "(anrechnung = 'individuell') = (reihenfolge IS NOT NULL)",
            name="reihenfolge_individuell",
        ),
        CheckConstraint(
            "reihenfolge IS NULL OR (reihenfolge @> ARRAY['kosten', 'zinsen', 'hauptforderung']"
            " AND reihenfolge <@ ARRAY['kosten', 'zinsen', 'hauptforderung', 'nebenforderung']"
            " AND cardinality(reihenfolge) IN (3, 4)"
            " AND cardinality(reihenfolge) = 3 + (reihenfolge @> ARRAY['nebenforderung'])::int)",
            name="reihenfolge_gruppen",
        ),
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        *(
            CheckConstraint(
                f"octet_length({spalte}) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * zeichen}",
                name=f"{spalte}_laenge",
            )
            for spalte, zeichen in AKTENTEXTE.items()
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL)"
            " = (rechtsgrund IS NULL AND notiz IS NULL AND einschaetzung IS NULL)",
            name="texte_version",
        ),
        UniqueConstraint("haushalt_id", "id"),  # Ziel von akte_aktenzeichen
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    # Wer die Akte angelegt hat, in jeder Betriebsart (E-54).
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    glaeubiger_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("glaeubiger.id"), index=True)
    # Bis zur Entscheidung über P-11 (Kap. 4.5).
    richtung: Mapped[str] = mapped_column(Text, server_default=sql_text("'verbindlichkeit'"))
    verbraucherdarlehen: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Öffentlich-rechtliche Forderung: keine Fristen und keine Verjährung (E-59, P-26).
    oeffentlich_rechtlich: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Andere dürfen die Akte mit einem Sprachmodell besprechen, im Chat und über MCP (E-66).
    sprachmodell_andere: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    anrechnung: Mapped[str] = mapped_column(
        Text, server_default=sql_text(f"'{Anrechnungsregel.BGB_367.value}'")
    )
    # Nur bei anrechnung = individuell: die Gruppen in der vereinbarten Reihenfolge.
    reihenfolge: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    tageszaehlung: Mapped[str] = mapped_column(
        Text, server_default=sql_text(f"'{Tageszaehlung.ACT_365.value}'")
    )
    zinsbeginn: Mapped[str] = mapped_column(
        Text, server_default=sql_text(f"'{Zinsbeginn.GENANNTER_TAG.value}'")
    )
    zahltag: Mapped[str] = mapped_column(
        Text, server_default=sql_text(f"'{Zahltag.ALTER_BETRAG.value}'")
    )
    teilung: Mapped[str] = mapped_column(
        Text, server_default=sql_text(f"'{Teilung.KALENDER.value}'")
    )
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Tag der Eröffnung (Kap. 4.3, E-63); Vorgabe: der Tag von ``angelegt_am`` in der
    # Zeitzone der Installation.
    eroeffnet_am: Mapped[date] = mapped_column(
        Date, server_default=sql_text(f"(now() AT TIME ZONE '{ZEITZONE.key}')::date")
    )
    rechtsgrund: Mapped[bytes | None] = mapped_column(LargeBinary)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    einschaetzung: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)


class AkteAktenzeichen(Basis):
    """Ein Aktenzeichen einer Akte mit der Stelle, die es vergeben hat (Kap. 4.5, E-59).

    Beliebig viele je Akte. Bei der Stelle ``vertreter`` verweist es auf den Vertreter, sonst
    nicht; Akte und Vertreter gehören zum selben Haushalt (zusammengesetzte Fremdschlüssel).
    Mit der Akte verschwinden ihre Aktenzeichen. Die Reihenfolge ist die der Erfassung.
    """

    __tablename__ = "akte_aktenzeichen"
    __table_args__ = (
        CheckConstraint(_aufzaehlung("stelle", Stelle), name="stelle"),
        CheckConstraint(
            "(stelle = 'vertreter') = (vertreter_id IS NOT NULL)", name="vertreter_bei_stelle"
        ),
        CheckConstraint(zeile_ohne_steuerzeichen("aktenzeichen", ZEILE), name="aktenzeichen"),
        ForeignKeyConstraint(
            ["haushalt_id", "akte_id"], ["akte.haushalt_id", "akte.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["haushalt_id", "vertreter_id"], ["vertreter.haushalt_id", "vertreter.id"]
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column()
    akte_id: Mapped[uuid.UUID] = mapped_column(index=True)
    stelle: Mapped[str] = mapped_column(Text)
    vertreter_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    aktenzeichen: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Reihenfolge der Erfassung, auch innerhalb einer Transaktion; vergibt die Datenbank.
    laufnummer: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class TitelZeile(Basis):
    """Ein Titel der Akte (Kap. 4.5, E-59); mehrere je Akte, in der Reihenfolge der Erfassung.

    Zustellung und Rechtskraft bleiben Ereignisse und verweisen optional auf ihren Titel
    (``ereignis.titel_id``). Mit der Akte verschwinden ihre Titel. Das Land prüft die Anwendung
    gegen die Länder der Stammdaten wie beim Land des Gerichts eines Ereignisses; die Datenbank
    prüft nur die Form, damit keine Stammdaten in einer Migration stehen.
    """

    __tablename__ = "titel"
    __table_args__ = (
        CheckConstraint(_aufzaehlung("art", Titelart), name="art"),
        CheckConstraint(_aufzaehlung("nachweis", Nachweis), name="nachweis"),
        CheckConstraint(zeile_ohne_steuerzeichen("stelle", ZEILE), name="stelle"),
        CheckConstraint(zeile_ohne_steuerzeichen("aktenzeichen", ZEILE), name="aktenzeichen"),
        CheckConstraint("land ~ '^[A-Z]{2}$'", name="land"),
        UniqueConstraint("akte_id", "id"),  # Ziel des Verweises aus ereignis
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    akte_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("akte.id", ondelete="CASCADE"), index=True
    )
    art: Mapped[str] = mapped_column(Text)
    stelle: Mapped[str | None] = mapped_column(Text)  # optional seit E-65
    land: Mapped[str | None] = mapped_column(Text)
    aktenzeichen: Mapped[str | None] = mapped_column(Text)  # optional seit E-65
    erlassen_am: Mapped[date | None] = mapped_column(Date)
    nachweis: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Reihenfolge der Erfassung, auch innerhalb einer Transaktion; vergibt die Datenbank.
    laufnummer: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class AkteKonto(Basis):
    """Konten einer Akte (Kap. 4.2); die Buchungen einer Akte ergeben sich aus ihren Postings."""

    __tablename__ = "akte_konto"

    akte_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("akte.id"), primary_key=True)
    konto_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("konto.id"), primary_key=True, unique=True
    )


class AkteTeilungstag(Basis):
    """Erster Tag eines neuen Abschnitts, je Akte und Tag höchstens einmal (E-32)."""

    __tablename__ = "akte_teilungstag"

    akte_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("akte.id"), primary_key=True)
    tag: Mapped[date] = mapped_column(Date, primary_key=True)


class BestandteilZeile(Basis):
    """Bestandteil einer Akte (Kap. 3, 4.5) mit seinem Passivkonto (Kap. 4.2)."""

    __tablename__ = "bestandteil"
    __table_args__ = (
        CheckConstraint(_aufzaehlung("art", Bestandteilart), name="art"),
        CheckConstraint("ursprungsbetrag > 0", name="ursprungsbetrag_positiv"),
        CheckConstraint("kennung <> ''", name="kennung_nicht_leer"),
        UniqueConstraint("akte_id", "kennung", name="uq_bestandteil_akte_id_kennung"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    akte_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("akte.id"), index=True)
    kennung: Mapped[str] = mapped_column(Text)
    art: Mapped[str] = mapped_column(Text)
    konto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("konto.id"), unique=True)
    ursprungsbetrag: Mapped[Decimal] = mapped_column(BetragTyp())
    entstanden_am: Mapped[date | None] = mapped_column(Date)
    faellig_am: Mapped[date | None] = mapped_column(Date)
    kenntnis_am: Mapped[date | None] = mapped_column(Date)
    # Reihenfolge der Eingabe (E-35); vergibt die Datenbank (Migration 0004).
    laufnummer: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class ZinsregelZeile(Basis):
    """Zinsregel eines Bestandteils (Kap. 4.5, 5.2); verzinsliche mit eigenem Zinskonto."""

    __tablename__ = "zinsregel"
    __table_args__ = (
        CheckConstraint(_aufzaehlung("typ", Zinsregeltyp), name="typ"),
        CheckConstraint(werte_in("quelle", QUELLEN_ZINSREGEL), name="quelle"),
        CheckConstraint("(typ = 'keine') = (konto_id IS NULL)", name="konto_nur_verzinslich"),
        CheckConstraint("(typ = 'basiszins_plus') = (aufschlag IS NOT NULL)", name="aufschlag"),
        CheckConstraint("(typ = 'fest') = (satz IS NOT NULL)", name="satz"),
        CheckConstraint("typ = 'keine' OR ab IS NOT NULL", name="ab_verzinslich"),
        CheckConstraint("typ <> 'keine' OR bis IS NULL", name="bis_nicht_bei_keine"),
        CheckConstraint("bis IS NULL OR ab IS NULL OR bis >= ab", name="bis_nicht_vor_ab"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    bestandteil_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bestandteil.id"), index=True)
    typ: Mapped[str] = mapped_column(Text)
    # Prozentpunkte bzw. Prozent; NUMERIC ohne Skala rundet nie (kein Betrag).
    aufschlag: Mapped[Decimal | None] = mapped_column(Numeric())
    satz: Mapped[Decimal | None] = mapped_column(Numeric())
    ab: Mapped[date | None] = mapped_column(Date)
    bis: Mapped[date | None] = mapped_column(Date)
    quelle: Mapped[str | None] = mapped_column(Text)
    konto_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("konto.id"), unique=True)


class EreignisZeile(Basis):
    """Ereignis einer Akte (Kap. 4.5). Bei ``zahlung`` verweist es auf die Buchung.

    Ein Ereignis mit Buchung ändert und löscht die Datenbank nicht; eine falsch erfasste
    Zahlung wird storniert (Kap. 4.1, E-26). Ein ``schriftverkehr`` hat ein Datum, eine Richtung
    in den Details und einen Text, verschlüsselt mit dem DEK (E-57, E-62; angemeldet in
    ``db.texte``); ``schluesselversion`` ist ``NULL`` genau dann, wenn es keinen Text gibt. Die
    Uhrzeit ist optional, ohne Zeitzone, so wie eingegeben (Migration 0030).

    Statt der Akte kann ein Gläubiger stehen, genau eines von beiden (E-57, Migration 0031):
    Ein Schriftverkehr am Gläubiger ist ein Ereignis ohne Akte und gehört dem, der ihn anlegt
    (``eigentuemer_id``, nur am Gläubiger). Akte, Gläubiger und Eigentümer ändern sich nie;
    das und den Haushalt des Eigentümers prüft ein Trigger.
    """

    __tablename__ = "ereignis"
    __table_args__ = (
        CheckConstraint("typ ~ '^[a-z_]+$'", name="typ_format"),
        CheckConstraint("(typ = 'zahlung') = (buchung_id IS NOT NULL)", name="buchung_bei_zahlung"),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="details_objekt"),
        UniqueConstraint("akte_id", "id"),  # Ziel des Belegs bis Migration 0031
        # Ein Titel derselben Akte (E-59); ohne Titel prüft der Schlüssel nichts.
        ForeignKeyConstraint(["akte_id", "titel_id"], ["titel.akte_id", "titel.id"]),
        CheckConstraint("extract(second FROM uhrzeit) = 0", name="uhrzeit_minute"),
        CheckConstraint(
            f"octet_length(text) BETWEEN {_UEBERHANG + 1}"
            f" AND {_UEBERHANG + 4 * EREIGNISTEXTE['text']}",
            name="text_laenge",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (text IS NULL)", name="text_version"),
        CheckConstraint(
            "(typ = 'schriftverkehr') = (text IS NOT NULL)", name="text_bei_schriftverkehr"
        ),
        CheckConstraint(
            "typ <> 'schriftverkehr' OR (datum IS NOT NULL AND buchung_id IS NULL"
            " AND coalesce(details ->> 'richtung' IN"
            f" ({', '.join(repr(r) for r in SCHRIFTRICHTUNGEN)}), false))",
            name="schriftverkehr_angaben",
        ),
        CheckConstraint(
            "(akte_id IS NULL) <> (glaeubiger_id IS NULL)", name="akte_oder_glaeubiger"
        ),
        CheckConstraint(
            "(glaeubiger_id IS NULL) = (eigentuemer_id IS NULL)", name="eigentuemer_am_glaeubiger"
        ),
        CheckConstraint(
            "akte_id IS NOT NULL OR (typ = 'schriftverkehr' AND titel_id IS NULL)",
            name="ohne_akte_nur_schriftverkehr",
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    akte_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("akte.id"), index=True)
    # Ab M9b statt der Akte (E-57): der Gläubiger und wem der Eintrag gehört.
    glaeubiger_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("glaeubiger.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("benutzer.id"), index=True)
    typ: Mapped[str] = mapped_column(Text)
    datum: Mapped[date | None] = mapped_column(Date)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"), unique=True)
    erfasst_am: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Bei Zustellung, Rechtskraft und Errichtung optional der Titel (E-59).
    titel_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    uhrzeit: Mapped[time | None] = mapped_column(Time)
    text: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)


class AkteFreigabe(Basis):
    """Freigabe einer Akte an einen anderen Benutzer des Haushalts (Kap. 4.5, E-54).

    Je Akte und Benutzer höchstens eine, nicht an den Eigentümer und nur im Haushalt der Akte;
    beides prüft ein Trigger (Migration 0018). Mit der Akte verschwinden ihre Freigaben.
    """

    __tablename__ = "akte_freigabe"
    __table_args__ = (CheckConstraint(werte_in("stufe", STUFEN), name="stufe"),)

    akte_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("akte.id", ondelete="CASCADE"), primary_key=True
    )
    benutzer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("benutzer.id"), primary_key=True, index=True
    )
    stufe: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


def _schriftstueck_bedingungen() -> tuple[CheckConstraint, ...]:
    """Bedingungen für den Stand eines Schriftstücks (E-60, Migration 0033)."""
    return (
        *(
            CheckConstraint(
                f"octet_length({spalte}) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * zeichen}",
                name=f"{spalte}_laenge",
            )
            for spalte, zeichen in SCHRIFTSTUECKTEXTE.items()
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint(
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)", name="texte_version"
        ),
    )


class _Schriftstueck:
    """Stand eines Schriftstücks an seiner Zuordnung (E-60): Bezeichnung (mit dem DEK
    verschlüsselt, E-62; angemeldet in ``db.texte`` mit ``dokument_id`` als Zeile), Datum des
    Schreibens, versendet am, gegenstandslos. Die Laufzeitrolle ändert nur diese Spalten und die
    Schlüsselversion (Migration 0033); Datei und Inhalt bleiben unveränderlich (E-43).
    """

    bezeichnung: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    datum_schreiben: Mapped[date | None] = mapped_column(Date)
    versendet_am: Mapped[date | None] = mapped_column(Date)
    gegenstandslos: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))


class AkteDokument(_Schriftstueck, Basis):
    """Dokument einer Akte (Kap. 4.5); jedes Dokument gehört zu höchstens einer Akte.

    Wird das Dokument gelöscht, verschwindet die Zuordnung mit (Entscheidung vom 08.12.2026).
    ``entwurf`` kennzeichnet ein abgelegtes Schreiben (Kap. 9); es wird nie geändert.
    """

    __tablename__ = "akte_dokument"
    __table_args__ = _schriftstueck_bedingungen()

    akte_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("akte.id"), primary_key=True)
    dokument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dokument.id", ondelete="CASCADE"), primary_key=True, unique=True
    )
    entwurf: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))


class GlaeubigerDokument(_Schriftstueck, Basis):
    """Dokument am Gläubiger (Kap. 4.5, E-57), für Belege von Schriftverkehr am Gläubiger.

    Es gehört wie ein Eintrag am Gläubiger dem, der es anlegt. Ein Dokument steht in
    ``akte_dokument`` oder hier, nie in beiden; das und den gemeinsamen Haushalt von Dokument,
    Gläubiger und Eigentümer prüfen Trigger (Migration 0031). Wird das Dokument gelöscht,
    verschwindet die Zeile mit; die Laufzeitrolle legt Zeilen nur an.
    """

    __tablename__ = "glaeubiger_dokument"
    __table_args__ = _schriftstueck_bedingungen()

    glaeubiger_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("glaeubiger.id"), primary_key=True)
    dokument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dokument.id", ondelete="CASCADE"), primary_key=True, unique=True
    )
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), index=True)


class WiedervorlageZeile(Basis):
    """Eingetragener Termin ohne Norm an einer Akte oder einem Gläubiger (Kap. 4.5, E-57).

    Genau eines von Akte und Gläubiger; beide gehören zum Haushalt der Zeile (zusammengesetzte
    Fremdschlüssel), ebenso der Eigentümer, der sie angelegt hat. Der Betreff ist eine Zeile bis
    300 Zeichen und lesbar; die Notiz ist mit dem DEK verschlüsselt (E-62; angemeldet in
    ``db.texte``), ``schluesselversion`` ist ``NULL`` genau dann, wenn es keine Notiz gibt.
    Eine Wiedervorlage wird erledigt statt gelöscht; die Zuordnung ändert die Laufzeitrolle
    nie (Migration 0032). Mit der Akte verschwinden ihre Wiedervorlagen.
    """

    __tablename__ = "wiedervorlage"
    __table_args__ = (
        ForeignKeyConstraint(
            ["haushalt_id", "akte_id"], ["akte.haushalt_id", "akte.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["haushalt_id", "glaeubiger_id"], ["glaeubiger.haushalt_id", "glaeubiger.id"]
        ),
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(
            "(akte_id IS NULL) <> (glaeubiger_id IS NULL)", name="akte_oder_glaeubiger"
        ),
        CheckConstraint(zeile_ohne_steuerzeichen("betreff", ZEILE), name="betreff"),
        CheckConstraint(_aufzaehlung("kategorie", Wiedervorlagekategorie), name="kategorie"),
        *(
            CheckConstraint(
                f"octet_length({spalte}) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * zeichen}",
                name=f"{spalte}_laenge",
            )
            for spalte, zeichen in WIEDERVORLAGETEXTE.items()
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (notiz IS NULL)", name="texte_version"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    akte_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    glaeubiger_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    # Wer sie angelegt hat; am Gläubiger bestimmt das ihre Sichtbarkeit (E-57, E-54).
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    betreff: Mapped[str] = mapped_column(Text)
    kategorie: Mapped[str] = mapped_column(Text)
    faellig_am: Mapped[date] = mapped_column(Date)
    erledigt_am: Mapped[date | None] = mapped_column(Date)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EreignisBeleg(Basis):
    """Beleg eines Ereignisses (Kap. 4.5): ein Dokument derselben Akte oder desselben Gläubigers.

    Eine eigene Tabelle statt einer Spalte am Ereignis, weil ein Ereignis mit Buchung
    unveränderlich ist (Kap. 4.1); der Beleg einer Zahlung lässt sich trotzdem nachreichen.
    Ein Ereignis kann mehrere Belege haben, etwa die Seiten eines Briefs als einzelne Fotos;
    dasselbe Dokument belegt es höchstens einmal (E-43, Migration 0009). Dass Ereignis und
    Dokument zur selben Akte oder zum selben Gläubiger gehören, prüft ab Migration 0031 ein
    Trigger (E-57); bei einem Beleg am Gläubiger ist ``akte_id`` leer.
    """

    __tablename__ = "ereignis_beleg"

    ereignis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ereignis.id", ondelete="CASCADE"), primary_key=True
    )
    akte_id: Mapped[uuid.UUID | None] = mapped_column()
    dokument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dokument.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Absender(Basis):
    """Gemerkter Absender der Schreiben eines Benutzers (Kap. 9, E-47, Migration 0015).

    ``inhalt`` ist die Postanschrift, verschlüsselt mit dem DEK des Benutzers (Kap. 11.1).
    Die Spalte ``benutzer_id`` ändert sich nie.
    """

    __tablename__ = "absender"
    __table_args__ = (
        CheckConstraint("octet_length(inhalt) BETWEEN 29 AND 16384", name="inhalt_laenge"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    inhalt: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    geaendert_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Herkunft(Basis):
    """Herkunftsschlüssel einer Übernahme aus einem anderen Programm (Kap. 4.5, 8; E-63).

    Je Haushalt, Art und Schlüssel höchstens eine Zeile; ``ziel`` ist die ID des Gläubigers,
    Vertreters oder der Akte, die die Übernahme angelegt hat. Die Tabelle ist nur anhängend
    (Rechte der Laufzeitrolle, Migration 0035): Eine Zeile ändert sich nie und bleibt, auch wenn
    das Ziel später gelöscht wird. Deshalb verweist ``ziel`` ohne Fremdschlüssel; ein zweiter
    Lauf überspringt den Schlüssel dann trotzdem.
    """

    __tablename__ = "herkunft"
    __table_args__ = (
        UniqueConstraint("haushalt_id", "art", "schluessel"),
        CheckConstraint(werte_in("art", HERKUNFTSARTEN), name="art"),
        CheckConstraint(f"schluessel ~ '{HERKUNFTSMUSTER}'", name="schluessel"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    art: Mapped[str] = mapped_column(Text)
    schluessel: Mapped[str] = mapped_column(Text)
    ziel: Mapped[uuid.UUID]
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Festschreibung(Basis):
    """Festschreibung einer Akte zu einem Stichtag (Kap. 4.5, 5.2 Schritt 7; E-25).

    Nur anhängend (Migration 0037). Die Stichtage einer Akte steigen streng; das prüft auch die
    Datenbank. Der Zeitraum einer Festschreibung reicht vom Tag nach dem vorigen Stichtag bis
    einschließlich ihres Stichtags. Sie wird auch gespeichert, wenn nichts zu buchen ist.
    """

    __tablename__ = "festschreibung"
    __table_args__ = (UniqueConstraint("akte_id", "stichtag"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    akte_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("akte.id"))
    stichtag: Mapped[date] = mapped_column(Date)
    # Setzt der Trigger beim Einfügen (Migration 0037).
    erfasst_am: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FestschreibungBuchung(Basis):
    """Buchung einer Festschreibung (Kap. 4.5); nur anhängend (Migration 0037).

    ``korrigiert`` verweist bei einer Korrekturbuchung auf die Festschreibung, deren Zeitraum
    sie korrigiert, sonst ist es leer (Kap. 5.2 Schritt 7).
    """

    __tablename__ = "festschreibung_buchung"

    festschreibung_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("festschreibung.id"), index=True
    )
    buchung_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buchung.id"), primary_key=True)
    korrigiert: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("festschreibung.id"), index=True
    )


class Vorschlag(Basis):
    """Änderung, die ein Sprachmodell vorschlägt (Kap. 4.5, 11.1; E-64, Migration 0039).

    Wirksam erst, wenn die Person sie in der Oberfläche übernimmt; dann legt dieselbe Logik
    wie beim Erfassen die Zahlung, das Ereignis, die Wiedervorlage oder den Schriftverkehr an.
    ``inhalt`` ist die Eingabe des Erfassens als JSON, verschlüsselt mit dem DEK (E-62;
    angemeldet in ``db.texte``). Ein Eintrag am Gläubiger nennt den Gläubiger im Inhalt, nicht
    in einer Spalte. Der Vorschlag gehört dem Benutzer, dessen Zugang ihn angelegt hat; nur er
    sieht ihn. Entschieden wird er einmal: ``entschieden_am`` ist gesetzt genau dann, wenn er
    nicht mehr offen ist. Mit der Akte verschwinden ihre Vorschläge.
    """

    __tablename__ = "vorschlag"
    __table_args__ = (
        ForeignKeyConstraint(
            ["haushalt_id", "akte_id"], ["akte.haushalt_id", "akte.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(werte_in("art", VORSCHLAGSARTEN), name="art"),
        CheckConstraint(werte_in("status", VORSCHLAGSSTATUS), name="status"),
        CheckConstraint(
            f"NOT ({werte_in('art', VORSCHLAG_MIT_AKTE)}) OR akte_id IS NOT NULL",
            name="akte_pflicht",
        ),
        CheckConstraint(
            f"octet_length(inhalt) BETWEEN {_UEBERHANG + 1} AND {VORSCHLAG_INHALT}",
            name="inhalt_laenge",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(status = 'offen') = (entschieden_am IS NULL)", name="entschieden"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    akte_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    art: Mapped[str] = mapped_column(Text)
    inhalt: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'offen'"))
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    entschieden_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatGespraech(Basis):
    """Gespräch einer Person mit einem Sprachmodell über eine Akte (Kap. 4.5, 11.1; E-66,
    Migration 0041).

    Nur diese Person sieht es. Mit der Akte verschwinden ihre Gespräche; beim Entfernen der
    Person löscht sie die Anwendung (``chat.verlauf``).
    """

    __tablename__ = "chat_gespraech"
    __table_args__ = (
        ForeignKeyConstraint(
            ["haushalt_id", "akte_id"], ["akte.haushalt_id", "akte.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    akte_id: Mapped[uuid.UUID] = mapped_column(index=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    begonnen_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ChatNachricht(Basis):
    """Nachricht der Person oder Antwort des Modells (Kap. 4.5, 11.1; E-66, Migration 0041).

    ``inhalt`` ist JSON, verschlüsselt mit dem DEK (E-62; angemeldet in ``db.texte``): der Text,
    bei einer Antwort dazu die Namen der aufgerufenen Werkzeuge und die IDs angelegter
    Vorschläge, nicht die Ergebnisse. Token zählt der Anbieter; ``NULL``, wenn er nichts meldet.
    """

    __tablename__ = "chat_nachricht"
    __table_args__ = (
        UniqueConstraint("gespraech_id", "laufnummer"),
        CheckConstraint("laufnummer >= 1", name="laufnummer"),
        CheckConstraint(werte_in("rolle", CHATROLLEN), name="rolle"),
        CheckConstraint(werte_in("stand", CHATSTAENDE), name="stand"),
        CheckConstraint(
            "rolle = 'modell' OR (stand = 'vollstaendig' AND eingabe_token IS NULL"
            " AND ausgabe_token IS NULL)",
            name="person",
        ),
        CheckConstraint("eingabe_token >= 0 AND ausgabe_token >= 0", name="token"),
        CheckConstraint(
            f"octet_length(inhalt) BETWEEN {_UEBERHANG + 1} AND {CHAT_INHALT}",
            name="inhalt_laenge",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    gespraech_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_gespraech.id", ondelete="CASCADE")
    )
    laufnummer: Mapped[int] = mapped_column(Integer)
    rolle: Mapped[str] = mapped_column(Text)
    inhalt: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    stand: Mapped[str] = mapped_column(Text)
    eingabe_token: Mapped[int | None] = mapped_column(BigInteger)
    ausgabe_token: Mapped[int | None] = mapped_column(BigInteger)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuslesungZeile(Basis):
    """Geprüftes Ergebnis aus dem Auslesen eines Schreibens (Kap. 4.5, 11.1; E-67, Migration
    0042).

    ``ergebnis`` ist JSON, verschlüsselt mit dem DEK (E-62; angemeldet in ``db.texte``). Nur die
    Person sieht es, die das Dokument ausgelesen hat, bis sie die Prüfung abschließt oder
    verwirft. Mit dem Dokument, der Akte und der Person verschwindet es.
    """

    __tablename__ = "auslesung"
    __table_args__ = (
        ForeignKeyConstraint(
            ["haushalt_id", "akte_id"], ["akte.haushalt_id", "akte.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["akte_id", "dokument_id"],
            ["akte_dokument.akte_id", "akte_dokument.dokument_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(
            f"octet_length(ergebnis) BETWEEN {_UEBERHANG + 1} AND {AUSLESUNG_ERGEBNIS}",
            name="ergebnis_laenge",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    akte_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dokument_id: Mapped[uuid.UUID] = mapped_column(index=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    ergebnis: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
