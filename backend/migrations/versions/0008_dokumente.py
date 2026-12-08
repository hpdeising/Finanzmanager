# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente: Tabelle dokument im Kern, Zuordnung zu Akte und Ereignis im Modul.

Revision: 0008
Vorgänger: 0007

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 (Dokumente) für Meilenstein M8, Teil 3, mit den
Entscheidungen vom 08.12.2026: Dokumente hängen an der Akte, optional als Beleg an einem
Ereignis; erlaubt sind PDF, JPEG und PNG bis 20 MiB; ein Dokument lässt sich endgültig löschen.

- dokument (Kern): Art, Dateiname, SHA-256 des Klartexts, Größe, Schlüsselversion. Der Inhalt
  liegt verschlüsselt in der Ablage, nicht in der Datenbank.
- akte_dokument (Modul): je Dokument höchstens eine Akte.
- ereignis_beleg (Modul): je Ereignis höchstens ein Beleg, ein Dokument derselben Akte. Eine
  eigene Tabelle, weil ein Ereignis mit Buchung unveränderlich ist (Trigger aus 0003).
  Dafür bekommt ereignis die Eindeutigkeit (akte_id, id) als Ziel des Fremdschlüssels.

Wird ein Dokument gelöscht, entfernt die Datenbank seine Zuordnungen mit (ON DELETE CASCADE).

Rechte der Laufzeitrolle (E-19): dokument lesen, anlegen und löschen, nie ändern;
akte_dokument lesen und anlegen; ereignis_beleg lesen, anlegen und löschen (Beleg entfernen).

Rückweg: Er bricht ab, sobald es Dokumente gibt; ihre Dateien wären sonst ohne Eintrag.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | tuple[str, ...] | None = "0007"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "dokument",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("dateiname", sa.Text(), nullable=False),
        sa.Column("sha256", sa.LargeBinary(), nullable=False),
        sa.Column("groesse", sa.Integer(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dokument")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_dokument_haushalt_id_haushalt")
        ),
        sa.CheckConstraint("art IN ('pdf', 'jpeg', 'png')", name=op.f("ck_dokument_art")),
        sa.CheckConstraint(
            "char_length(dateiname) BETWEEN 1 AND 255 AND dateiname = btrim(dateiname)"
            " AND dateiname !~ '[[:cntrl:]/\\\\]'",
            name=op.f("ck_dokument_dateiname_format"),
        ),
        sa.CheckConstraint("octet_length(sha256) = 32", name=op.f("ck_dokument_sha256_laenge")),
        sa.CheckConstraint("groesse BETWEEN 1 AND 20971520", name=op.f("ck_dokument_groesse")),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_dokument_schluesselversion")),
    )
    op.create_index(op.f("ix_dokument_haushalt_id"), "dokument", ["haushalt_id"])

    op.create_table(
        "akte_dokument",
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("dokument_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("akte_id", "dokument_id", name=op.f("pk_akte_dokument")),
        sa.ForeignKeyConstraint(
            ["akte_id"], ["akte.id"], name=op.f("fk_akte_dokument_akte_id_akte")
        ),
        sa.ForeignKeyConstraint(
            ["dokument_id"],
            ["dokument.id"],
            name=op.f("fk_akte_dokument_dokument_id_dokument"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("dokument_id", name=op.f("uq_akte_dokument_dokument_id")),
    )

    op.create_unique_constraint(op.f("uq_ereignis_akte_id"), "ereignis", ["akte_id", "id"])
    op.create_table(
        "ereignis_beleg",
        sa.Column("ereignis_id", sa.Uuid(), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("dokument_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("ereignis_id", name=op.f("pk_ereignis_beleg")),
        sa.ForeignKeyConstraint(
            ["akte_id", "ereignis_id"],
            ["ereignis.akte_id", "ereignis.id"],
            name=op.f("fk_ereignis_beleg_akte_id_ereignis"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["akte_id", "dokument_id"],
            ["akte_dokument.akte_id", "akte_dokument.dokument_id"],
            name=op.f("fk_ereignis_beleg_akte_id_akte_dokument"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_ereignis_beleg_dokument_id"), "ereignis_beleg", ["dokument_id"])

    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.dokument TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON public.akte_dokument TO {APP}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.ereignis_beleg TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.dokument IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.dokument) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0008 würde Dokumente verwaisen lassen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("ereignis_beleg")
    op.drop_constraint(op.f("uq_ereignis_akte_id"), "ereignis", type_="unique")
    op.drop_table("akte_dokument")
    op.drop_table("dokument")
