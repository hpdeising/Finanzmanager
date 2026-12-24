# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ausgelesene Schreiben (M9e).

Revision: 0042
Vorgänger: 0041

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 („Schreiben auslesen (M9e, E-67)“).

- auslesung: Haushalt, Akte, Dokument, Benutzer, Ergebnis (verschlüsselt mit dem DEK, E-62),
  Schlüsselversion, angelegt am. Eine Zeile je Aufruf eines Sprachmodells, bis die Person die
  Prüfung abschließt oder verwirft. Akte und Benutzer gehören zum Haushalt der Zeile, das Dokument
  zur Akte (zusammengesetzte Fremdschlüssel). Mit dem Dokument oder der Akte verschwindet sie.

Rechte der Laufzeitrolle (E-19): lesen, anlegen und löschen; ändern nur Ergebnis und
Schlüsselversion (Schlüsselwechsel, E-52).

Audit-Log (E-55): Das Senden steht dort als ``lesen`` des Dokuments mit Zugang ``sprachmodell``;
das schreibt die Anwendung. Was die Person übernimmt, steht unter dem, was dabei entsteht. Diese
Tabelle steht nicht darin, wie der Verlauf des Chats.

Rückweg: Er bricht ab, solange es ein Ergebnis gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | tuple[str, ...] | None = "0041"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM; Höchstlänge des Ergebnisses in Byte.
UEBERHANG = 28
ERGEBNIS = 1_000_000


def upgrade() -> None:
    op.create_table(
        "auslesung",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("dokument_id", sa.Uuid(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("ergebnis", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auslesung")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_auslesung_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "akte_id"],
            ["akte.haushalt_id", "akte.id"],
            name=op.f("fk_auslesung_haushalt_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["akte_id", "dokument_id"],
            ["akte_dokument.akte_id", "akte_dokument.dokument_id"],
            name=op.f("fk_auslesung_akte_id_akte_dokument"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_auslesung_benutzer_id_benutzer"),
        ),
        sa.CheckConstraint(
            f"octet_length(ergebnis) BETWEEN {UEBERHANG + 1} AND {ERGEBNIS}",
            name=op.f("ck_auslesung_ergebnis_laenge"),
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_auslesung_schluesselversion")),
    )
    for spalte in ("haushalt_id", "akte_id", "dokument_id", "benutzer_id"):
        op.create_index(op.f(f"ix_auslesung_{spalte}"), "auslesung", [spalte])
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.auslesung TO {APP}")
    op.execute(f"GRANT UPDATE (ergebnis, schluesselversion) ON public.auslesung TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.auslesung IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.auslesung) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0042 würde ausgelesene Schreiben löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("auslesung")
