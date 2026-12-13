# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einladung weiterer Benutzer (M9a).

Revision: 0021
Vorgänger: 0020

Umsetzung von Fachkonzept Kap. 4.5 und 11.1, E-51 und E-53.

- einladung: je offene Einladung der DEK, umschlossen mit einem Schlüssel aus dem
  Einladungscode (Argon2id, eigenes Salz, AES-256-GCM; die Zusatzdaten nennen Haushalt und
  Einladung), wer eingeladen hat, bis wann sie gilt und, bei der Einladung der zweiten Person,
  die gewählte Betriebsart. Der Code selbst steht nirgends.
- haushalt.betriebsart: Die Laufzeitrolle darf sie ändern; die Annahme der ersten Einladung
  setzt sie von ``einzel`` auf die gewählte (E-53).
- sicherungsauftrag.anlass: neu ``einladung_angenommen`` (Kap. 11.1, E-56).

Rechte der Laufzeitrolle an ``einladung`` (E-19): lesen, anlegen und löschen (Annahme, Rückzug,
Ablauf), nichts ändern. Die Tabelle steht im Audit-Log (E-55). Ihre Zeilen kommen nicht in die
Sicherung (Kap. 11.1, Backups).

Rückweg: Er bricht ab, solange es Einladungen oder Aufträge aus angenommenen Einladungen gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | tuple[str, ...] | None = "0020"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ANLAESSE_ALT = (
    "'passwort_geaendert', 'passwort_zurueckgesetzt', 'wiederherstellungsschluessel_bestaetigt'"
)
ANLAESSE_NEU = f"{ANLAESSE_ALT}, 'einladung_angenommen'"


def upgrade() -> None:
    op.create_table(
        "einladung",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eingeladen_von", sa.Uuid(), nullable=False),
        sa.Column("betriebsart", sa.Text(), nullable=True),
        sa.Column("salz", sa.LargeBinary(), nullable=False),
        sa.Column("kdf_speicher", sa.Integer(), nullable=False),
        sa.Column("kdf_durchlaeufe", sa.Integer(), nullable=False),
        sa.Column("kdf_parallel", sa.Integer(), nullable=False),
        sa.Column("umschlag", sa.LargeBinary(), nullable=False),
        sa.Column("gueltig_bis", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_einladung")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_einladung_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["eingeladen_von", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_einladung_eingeladen_von_benutzer"),
        ),
        sa.CheckConstraint(
            "betriebsart IN ('haushalt_gemeinsam', 'haushalt_getrennt')",
            name=op.f("ck_einladung_betriebsart"),
        ),
        sa.CheckConstraint("octet_length(salz) = 16", name=op.f("ck_einladung_salz_laenge")),
        sa.CheckConstraint(
            "octet_length(umschlag) = 60", name=op.f("ck_einladung_umschlag_laenge")
        ),
        sa.CheckConstraint(
            "kdf_speicher >= 8 * kdf_parallel AND kdf_durchlaeufe >= 1 AND kdf_parallel >= 1",
            name=op.f("ck_einladung_kdf_parameter"),
        ),
    )
    op.create_index(op.f("ix_einladung_haushalt_id"), "einladung", ["haushalt_id"])
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.einladung TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.einladung DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    op.execute("ALTER TABLE public.einladung ENABLE ALWAYS TRIGGER audit_log")

    op.execute(f"GRANT UPDATE (betriebsart) ON public.haushalt TO {APP}")

    op.drop_constraint(op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag")
    op.create_check_constraint(
        op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag", f"anlass IN ({ANLAESSE_NEU})"
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.einladung, public.sicherungsauftrag IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.einladung)"
        " OR EXISTS (SELECT 1 FROM public.sicherungsauftrag"
        " WHERE anlass = 'einladung_angenommen') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0021 würde Einladungen oder Aufträge löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag")
    op.create_check_constraint(
        op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag", f"anlass IN ({ANLAESSE_ALT})"
    )
    op.execute(f"REVOKE UPDATE (betriebsart) ON public.haushalt FROM {APP}")
    op.drop_table("einladung")
