# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsstände des Moduls Liquidität (M9b).

Revision: 0034
Vorgänger: 0033

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-61, E-62.

- liquiditaetsstand: datierte Stände mit Werten des Nutzers, ohne Rechnung. Haushalt,
  Eigentümer (wer den Stand angelegt hat, aus demselben Haushalt: zusammengesetzter
  Fremdschlüssel) und Stichtag; je Eigentümer und Stichtag höchstens ein Stand. Pfändbares
  Einkommen je Monat und verfügbare Einmalsumme sind optional, ``NUMERIC(19,4)`` und nicht
  negativ. Die Quote eines Insolvenzplans ist optional, ein Wert des Nutzers in Prozent von 0
  bis 100, ebenfalls ``NUMERIC(19,4)``. Mindestens einer der drei Werte oder eine Notiz ist
  angegeben. Die Notiz hat bis 20.000 Zeichen und ist mit dem DEK verschlüsselt (E-62), ihre
  Schlüsselversion steht daneben und ist ``NULL`` genau dann, wenn es keine Notiz gibt.

Rechte der Laufzeitrolle (E-19): ``liquiditaetsstand`` lesen, anlegen und löschen; ändern nur
Stichtag, die drei Werte und die Notiz mit ihrer Schlüsselversion. Haushalt und Eigentümer eines
Stands ändern sich so nie. Das Audit-Log (Migration 0019) protokolliert ihn unter seiner
eigenen ID.

Rückweg: Er bricht ab, sobald es einen Stand gibt; er ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | tuple[str, ...] | None = "0033"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
NOTIZ = 20_000
INDIZES = ("haushalt_id", "eigentuemer_id")


def upgrade() -> None:
    op.create_table(
        "liquiditaetsstand",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("stichtag", sa.Date(), nullable=False),
        sa.Column("pfaendbares_einkommen", sa.Numeric(19, 4), nullable=True),
        sa.Column("einmalsumme", sa.Numeric(19, 4), nullable=True),
        sa.Column("quote_insolvenzplan", sa.Numeric(19, 4), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liquiditaetsstand")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_liquiditaetsstand_haushalt_id_haushalt"),
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_liquiditaetsstand_eigentuemer_id_benutzer"),
        ),
        sa.UniqueConstraint(
            "eigentuemer_id", "stichtag", name=op.f("uq_liquiditaetsstand_eigentuemer_id")
        ),
        sa.CheckConstraint(
            "pfaendbares_einkommen >= 0", name=op.f("ck_liquiditaetsstand_pfaendbares_einkommen")
        ),
        sa.CheckConstraint("einmalsumme >= 0", name=op.f("ck_liquiditaetsstand_einmalsumme")),
        sa.CheckConstraint(
            "quote_insolvenzplan BETWEEN 0 AND 100",
            name=op.f("ck_liquiditaetsstand_quote_insolvenzplan"),
        ),
        sa.CheckConstraint(
            "pfaendbares_einkommen IS NOT NULL OR einmalsumme IS NOT NULL"
            " OR quote_insolvenzplan IS NOT NULL OR notiz IS NOT NULL",
            name=op.f("ck_liquiditaetsstand_angabe"),
        ),
        sa.CheckConstraint(
            f"octet_length(notiz) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * NOTIZ}",
            name=op.f("ck_liquiditaetsstand_notiz_laenge"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_liquiditaetsstand_schluesselversion")
        ),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (notiz IS NULL)",
            name=op.f("ck_liquiditaetsstand_texte_version"),
        ),
    )
    for spalte in INDIZES:
        op.create_index(op.f(f"ix_liquiditaetsstand_{spalte}"), "liquiditaetsstand", [spalte])

    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.liquiditaetsstand TO {APP}")
    op.execute(
        "GRANT UPDATE (stichtag, pfaendbares_einkommen, einmalsumme, quote_insolvenzplan,"
        f" notiz, schluesselversion) ON public.liquiditaetsstand TO {APP}"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.liquiditaetsstand DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.liquiditaetsstand ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.liquiditaetsstand IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.liquiditaetsstand) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0034 würde Liquiditätsstände löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("liquiditaetsstand")
