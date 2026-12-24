# SPDX-License-Identifier: AGPL-3.0-or-later
"""Posten und Einstellung der Liquiditätsvorschau (M9g).

Revision: 0046
Vorgänger: 0045

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-69.

- liquiditaet_posten: regelmäßige oder einmalige Einnahme oder Ausgabe einer Person, Bezeichnung
  verschlüsselt (E-62).
- liquiditaet_einstellung: Puffer, Startbestand und Quellen der Vorschau, höchstens eine je Person.

Rechte der Laufzeitrolle (E-19): lesen, anlegen, ändern und löschen; Eigentümer und Haushalt
ändern sich nie. Das Audit-Log protokolliert beide Tabellen, die Einstellung unter der Person.
Die Stände (E-61) bleiben unberührt.

Rückweg: Er bricht ab, sobald es einen Posten oder eine Einstellung gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | tuple[str, ...] | None = "0045"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Tabelle: Spalte der Entität im Audit-Log, änderbare Spalten.
TABELLEN = {
    "liquiditaet_posten": (
        "id",
        "bezeichnung, schluesselversion, richtung, betrag, rhythmus, beginn, ende",
    ),
    "liquiditaet_einstellung": (
        "eigentuemer_id",
        "puffer, startbestand, startbestand_am, geldbestaende, quellen_ein, quellen_aus",
    ),
}


def upgrade() -> None:
    op.create_table(
        "liquiditaet_einstellung",
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("puffer", sa.Numeric(19, 4), nullable=False),
        sa.Column("startbestand", sa.Numeric(19, 4), nullable=True),
        sa.Column("startbestand_am", sa.Date(), nullable=True),
        sa.Column("geldbestaende", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("quellen_ein", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("quellen_aus", sa.ARRAY(sa.Text()), nullable=False),
        sa.CheckConstraint(
            "(startbestand IS NULL) = (startbestand_am IS NULL)",
            name=op.f("ck_liquiditaet_einstellung_startbestand_mit_tag"),
        ),
        sa.CheckConstraint(
            "NOT quellen_ein && quellen_aus",
            name=op.f("ck_liquiditaet_einstellung_quellen_eindeutig"),
        ),
        sa.CheckConstraint("puffer >= 0", name=op.f("ck_liquiditaet_einstellung_puffer")),
        sa.CheckConstraint(
            "startbestand IS NULL OR cardinality(geldbestaende) = 0",
            name=op.f("ck_liquiditaet_einstellung_ein_startbestand"),
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_liquiditaet_einstellung_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_liquiditaet_einstellung_haushalt_id_haushalt"),
        ),
        sa.PrimaryKeyConstraint("eigentuemer_id", name=op.f("pk_liquiditaet_einstellung")),
    )
    op.create_index(
        op.f("ix_liquiditaet_einstellung_haushalt_id"), "liquiditaet_einstellung", ["haushalt_id"]
    )
    op.create_table(
        "liquiditaet_posten",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("bezeichnung", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("richtung", sa.Text(), nullable=False),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=False),
        sa.Column("rhythmus", sa.Text(), nullable=False),
        sa.Column("beginn", sa.Date(), nullable=False),
        sa.Column("ende", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rhythmus <> 'einmalig' OR ende IS NULL",
            name=op.f("ck_liquiditaet_posten_einmalig_ohne_ende"),
        ),
        sa.CheckConstraint(
            "rhythmus IN ('monatlich', 'vierteljaehrlich', 'halbjaehrlich', 'jaehrlich',"
            " 'einmalig')",
            name=op.f("ck_liquiditaet_posten_rhythmus"),
        ),
        sa.CheckConstraint(
            "richtung IN ('einnahme', 'ausgabe')", name=op.f("ck_liquiditaet_posten_richtung")
        ),
        sa.CheckConstraint("betrag > 0", name=op.f("ck_liquiditaet_posten_betrag")),
        sa.CheckConstraint("ende >= beginn", name=op.f("ck_liquiditaet_posten_ende")),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_liquiditaet_posten_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_liquiditaet_posten_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_liquiditaet_posten_haushalt_id_haushalt"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liquiditaet_posten")),
    )
    op.create_index(
        op.f("ix_liquiditaet_posten_eigentuemer_id"), "liquiditaet_posten", ["eigentuemer_id"]
    )
    op.create_index(
        op.f("ix_liquiditaet_posten_haushalt_id"), "liquiditaet_posten", ["haushalt_id"]
    )

    for tabelle, (entitaet, spalten) in TABELLEN.items():
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.liquiditaet_posten, public.liquiditaet_einstellung"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.liquiditaet_posten)"
        " OR EXISTS (SELECT 1 FROM public.liquiditaet_einstellung) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0046 würde Angaben zur Liquidität löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in reversed(TABELLEN):
        op.drop_table(tabelle)
