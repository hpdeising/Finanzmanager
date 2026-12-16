# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiedervorlagen an Akte oder Gläubiger (M9b).

Revision: 0032
Vorgänger: 0031

Umsetzung von Fachkonzept Kap. 4.5, 5.4 und 11.1 und E-57.

- wiedervorlage: eingetragene Termine ohne Norm, mit Betreff, Kategorie (``wiedervorlage``,
  ``frist_gegenseite``, ``eigene_frist``, ``rechtsbehelf_ausserhalb_katalog``, ``kontrolle``),
  fällig am, erledigt am und Notiz. Sie hängt an genau einem von Akte und Gläubiger; beide und
  der Eigentümer gehören zum Haushalt der Zeile (zusammengesetzte Fremdschlüssel, dafür am
  Gläubiger eine Eindeutigkeit über Haushalt und ID). Der Betreff ist eine Zeile bis 300 Zeichen
  ohne Steuerzeichen und lesbar. Die Notiz hat bis 20.000 Zeichen und ist mit dem DEK
  verschlüsselt (E-62), ihre Schlüsselversion steht daneben und ist ``NULL`` genau dann, wenn es
  keine Notiz gibt. Mit der Akte verschwinden ihre Wiedervorlagen; ein Gläubiger mit
  Wiedervorlagen lässt sich nicht löschen.

Rechte der Laufzeitrolle (E-19): ``wiedervorlage`` lesen, anlegen und löschen; ändern nur
Betreff, Kategorie, Fälligkeit, Erledigung und Notiz. Akte, Gläubiger, Haushalt und Eigentümer
einer Wiedervorlage ändern sich so nie. Das Audit-Log (Migration 0019) protokolliert sie unter
ihrer eigenen ID, weil sie an einer Akte oder an einem Gläubiger hängt.

Rückweg: Er bricht ab, sobald es eine Wiedervorlage gibt; sie ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | tuple[str, ...] | None = "0031"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
NOTIZ = 20_000
ZEILE = 300
KATEGORIEN = (
    "'wiedervorlage', 'frist_gegenseite', 'eigene_frist', 'rechtsbehelf_ausserhalb_katalog',"
    " 'kontrolle'"
)
INDIZES = ("haushalt_id", "akte_id", "glaeubiger_id", "eigentuemer_id")


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_glaeubiger_haushalt_id"), "glaeubiger", ["haushalt_id", "id"]
    )
    op.create_table(
        "wiedervorlage",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=True),
        sa.Column("glaeubiger_id", sa.Uuid(), nullable=True),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("betreff", sa.Text(), nullable=False),
        sa.Column("kategorie", sa.Text(), nullable=False),
        sa.Column("faellig_am", sa.Date(), nullable=False),
        sa.Column("erledigt_am", sa.Date(), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wiedervorlage")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_wiedervorlage_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "akte_id"],
            ["akte.haushalt_id", "akte.id"],
            name=op.f("fk_wiedervorlage_haushalt_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "glaeubiger_id"],
            ["glaeubiger.haushalt_id", "glaeubiger.id"],
            name=op.f("fk_wiedervorlage_haushalt_id_glaeubiger"),
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_wiedervorlage_eigentuemer_id_benutzer"),
        ),
        sa.CheckConstraint(
            "(akte_id IS NULL) <> (glaeubiger_id IS NULL)",
            name=op.f("ck_wiedervorlage_akte_oder_glaeubiger"),
        ),
        sa.CheckConstraint(
            rf"char_length(betreff) BETWEEN 1 AND {ZEILE} AND betreff !~ '[\x01-\x1f]'",
            name=op.f("ck_wiedervorlage_betreff"),
        ),
        sa.CheckConstraint(f"kategorie IN ({KATEGORIEN})", name=op.f("ck_wiedervorlage_kategorie")),
        sa.CheckConstraint(
            f"octet_length(notiz) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * NOTIZ}",
            name=op.f("ck_wiedervorlage_notiz_laenge"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_wiedervorlage_schluesselversion")
        ),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (notiz IS NULL)",
            name=op.f("ck_wiedervorlage_texte_version"),
        ),
    )
    for spalte in INDIZES:
        op.create_index(op.f(f"ix_wiedervorlage_{spalte}"), "wiedervorlage", [spalte])

    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.wiedervorlage TO {APP}")
    op.execute(
        "GRANT UPDATE (betreff, kategorie, faellig_am, erledigt_am, notiz, schluesselversion)"
        f" ON public.wiedervorlage TO {APP}"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.wiedervorlage DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.wiedervorlage ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.wiedervorlage IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.wiedervorlage) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0032 würde Wiedervorlagen löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("wiedervorlage")
    op.drop_constraint(op.f("uq_glaeubiger_haushalt_id"), "glaeubiger", type_="unique")
