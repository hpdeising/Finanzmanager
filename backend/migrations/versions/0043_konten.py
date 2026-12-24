# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten und Umsätze des Moduls Konten (M9f).

Revision: 0043
Vorgänger: 0042

Umsetzung von Fachkonzept Kap. 4.2, 4.3, 4.5, 8 und 11.1 und E-68.

- bankkonto: Giro, Sparen, Bargeld oder Kreditkarte einer Person. Name, Bank und IBAN sind mit
  dem DEK verschlüsselt (E-62). Der Anfangsbestand gilt am Anfang seines Tages und ist gebucht,
  außer er ist 0,00 €. „Für alle im Haushalt sichtbar“ ist anfangs aus.
- umsatz_import: ein Import in ein Konto, ohne Dateiname, mit dem Schlusssaldo laut Datei.
- umsatz: ein Umsatz mit Vorzeichen; Gegenüber, Gegen-IBAN, Verwendungszweck und Notiz sind
  verschlüsselt. Nur im Stand ``gebucht`` hat er eine Buchung.

Rechte der Laufzeitrolle (E-19): Alle drei Tabellen lesen und anlegen, keine löschen. Am Konto
ändern sich nur die Angaben der Person, nie Haushalt, Eigentümer und das Konto im Buchungskern;
an einem Umsatz nur Texte, Stand und geltende Buchung, nie Konto, Tag und Betrag; an einem Import
nichts. Das Audit-Log (Migration 0019) protokolliert jede Tabelle unter ihrer eigenen ID.

Rückweg: Er bricht ab, sobald es ein Konto gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | tuple[str, ...] | None = "0042"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
TABELLEN = ("bankkonto", "umsatz_import", "umsatz")
AENDERBAR = {
    "bankkonto": (
        "art, name, bank, iban, schluesselversion, anfangsbestand, anfang_am,"
        " anfang_buchung_id, sichtbar, geschlossen_am"
    ),
    "umsatz": (
        "gegenueber, gegen_iban, verwendungszweck, notiz, schluesselversion, stand, buchung_id"
    ),
}


def upgrade() -> None:
    op.create_table(
        "bankkonto",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("bank", sa.LargeBinary(), nullable=True),
        sa.Column("iban", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("anfangsbestand", sa.Numeric(19, 4), nullable=False),
        sa.Column("anfang_am", sa.Date(), nullable=False),
        sa.Column("anfang_buchung_id", sa.Uuid(), nullable=True),
        sa.Column("sichtbar", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("geschlossen_am", sa.Date(), nullable=True),
        sa.Column("konto_id", sa.Uuid(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "art IN ('giro', 'sparen', 'bargeld', 'kreditkarte')", name=op.f("ck_bankkonto_art")
        ),
        sa.CheckConstraint(
            "(anfangsbestand = 0) = (anfang_buchung_id IS NULL)",
            name=op.f("ck_bankkonto_anfang_gebucht"),
        ),
        sa.CheckConstraint("geschlossen_am >= anfang_am", name=op.f("ck_bankkonto_geschlossen_am")),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_bankkonto_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["anfang_buchung_id"],
            ["buchung.id"],
            name=op.f("fk_bankkonto_anfang_buchung_id_buchung"),
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_bankkonto_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_bankkonto_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["konto_id"], ["konto.id"], name=op.f("fk_bankkonto_konto_id_konto")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bankkonto")),
        sa.UniqueConstraint("anfang_buchung_id", name=op.f("uq_bankkonto_anfang_buchung_id")),
        sa.UniqueConstraint("id", "haushalt_id", name=op.f("uq_bankkonto_id")),
        sa.UniqueConstraint("konto_id", name=op.f("uq_bankkonto_konto_id")),
    )
    op.create_index(op.f("ix_bankkonto_eigentuemer_id"), "bankkonto", ["eigentuemer_id"])
    op.create_index(op.f("ix_bankkonto_haushalt_id"), "bankkonto", ["haushalt_id"])
    op.create_table(
        "umsatz_import",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("bankkonto_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("zeilen", sa.Integer(), nullable=False),
        sa.Column("von", sa.Date(), nullable=False),
        sa.Column("bis", sa.Date(), nullable=False),
        sa.Column("schlusssaldo", sa.Numeric(19, 4), nullable=True),
        sa.Column("schlusssaldo_am", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("format IN ('csv', 'camt053')", name=op.f("ck_umsatz_import_format")),
        sa.CheckConstraint(
            "(schlusssaldo IS NULL) = (schlusssaldo_am IS NULL)",
            name=op.f("ck_umsatz_import_schlusssaldo"),
        ),
        sa.CheckConstraint("bis >= von", name=op.f("ck_umsatz_import_zeitraum")),
        sa.CheckConstraint("zeilen >= 1", name=op.f("ck_umsatz_import_zeilen")),
        sa.ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"],
            ["bankkonto.id", "bankkonto.haushalt_id"],
            name=op.f("fk_umsatz_import_bankkonto_id_bankkonto"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_umsatz_import_haushalt_id_haushalt")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_umsatz_import")),
        sa.UniqueConstraint("id", "bankkonto_id", name=op.f("uq_umsatz_import_id")),
    )
    op.create_index(op.f("ix_umsatz_import_bankkonto_id"), "umsatz_import", ["bankkonto_id"])
    op.create_index(op.f("ix_umsatz_import_haushalt_id"), "umsatz_import", ["haushalt_id"])
    op.create_table(
        "umsatz",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("bankkonto_id", sa.Uuid(), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("buchungstag", sa.Date(), nullable=False),
        sa.Column("valuta", sa.Date(), nullable=True),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=False),
        sa.Column("gegenueber", sa.LargeBinary(), nullable=True),
        sa.Column("gegen_iban", sa.LargeBinary(), nullable=True),
        sa.Column("verwendungszweck", sa.LargeBinary(), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column("herkunft", sa.Text(), nullable=False),
        sa.Column("stand", sa.Text(), nullable=False),
        sa.Column("buchung_id", sa.Uuid(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(herkunft = 'import') = (import_id IS NOT NULL)", name=op.f("ck_umsatz_import")
        ),
        sa.CheckConstraint(
            "(stand = 'gebucht') = (buchung_id IS NOT NULL)", name=op.f("ck_umsatz_gebucht")
        ),
        sa.CheckConstraint("herkunft IN ('hand', 'import')", name=op.f("ck_umsatz_herkunft")),
        sa.CheckConstraint(
            "stand IN ('gebucht', 'moegliche_dublette', 'dublette', 'storniert')",
            name=op.f("ck_umsatz_stand"),
        ),
        sa.CheckConstraint(
            "(position IS NULL) = (import_id IS NULL)", name=op.f("ck_umsatz_position")
        ),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (num_nonnulls(gegenueber, gegen_iban,"
            " verwendungszweck, notiz) = 0)",
            name=op.f("ck_umsatz_texte_version"),
        ),
        sa.CheckConstraint("betrag <> 0", name=op.f("ck_umsatz_betrag")),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_umsatz_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"],
            ["bankkonto.id", "bankkonto.haushalt_id"],
            name=op.f("fk_umsatz_bankkonto_id_bankkonto"),
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_umsatz_buchung_id_buchung")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_umsatz_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["import_id", "bankkonto_id"],
            ["umsatz_import.id", "umsatz_import.bankkonto_id"],
            name=op.f("fk_umsatz_import_id_umsatz_import"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_umsatz")),
        sa.UniqueConstraint("buchung_id", name=op.f("uq_umsatz_buchung_id")),
    )
    op.create_index(op.f("ix_umsatz_bankkonto_id"), "umsatz", ["bankkonto_id", "buchungstag"])
    op.create_index(op.f("ix_umsatz_haushalt_id"), "umsatz", ["haushalt_id"])
    op.create_index(op.f("ix_umsatz_import_id"), "umsatz", ["import_id"])

    for tabelle in TABELLEN:
        op.execute(f"GRANT SELECT, INSERT ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            " EXECUTE FUNCTION public.kern_audit('id')"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")
    for tabelle, spalten in AENDERBAR.items():
        op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.bankkonto IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.bankkonto) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0043 würde Konten und Umsätze löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in reversed(TABELLEN):
        op.drop_table(tabelle)
