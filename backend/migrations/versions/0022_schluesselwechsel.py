# SPDX-License-Identifier: AGPL-3.0-or-later
"""Entfernen eines Benutzers und Schlüsselwechsel (M9a).

Revision: 0022
Vorgänger: 0021

Umsetzung von Fachkonzept Kap. 4.5 und 11.1, E-52.

- schluesselwechsel: je Wechsel alte und neue Schlüsselversion, der alte DEK umschlossen mit
  dem neuen, solange der Wechsel läuft, Beginn und Ende. Je Haushalt läuft höchstens einer.
- Rechte der Laufzeitrolle (E-19):
  - ``schluesselwechsel``: lesen, anlegen, den alten DEK löschen und das Ende setzen.
  - ``schluessel_umschlag``: löschen, nur beim Entfernen eines Benutzers.
  - ``dokument.schluesselversion`` ändern: Die Neuverschlüsselung zählt sie hoch.
  - ``sitzung.dek`` und ``sitzung.schluesselversion`` ändern: Die Sitzung, die den Wechsel
    beginnt, bekommt den neuen DEK.
- sitzung.schluesselversion: Version des DEK, den die Sitzung hält. Eine Sitzung mit einer
  anderen als der aktuellen Version des Haushalts endet bei der nächsten Anfrage (E-52).
  Bestehende Sitzungen halten Version 1; einen Standardwert gibt es danach nicht, jede neue
  Sitzung nennt ihre Version.
  - ``sicherungsschluessel``: das Schlüsselpaar der Sicherung ersetzen.
- sicherungsauftrag.anlass: neu ``schluesselwechsel_beendet`` (Kap. 11.1, E-52).

Die Tabelle steht im Audit-Log (E-55).

Rückweg: Er bricht ab, sobald es einen Schlüsselwechsel gab; die alte Fassung kennt nur eine
Schlüsselversion je Haushalt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | tuple[str, ...] | None = "0021"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ANLAESSE_ALT = (
    "'passwort_geaendert', 'passwort_zurueckgesetzt', 'wiederherstellungsschluessel_bestaetigt',"
    " 'einladung_angenommen'"
)
ANLAESSE_NEU = f"{ANLAESSE_ALT}, 'schluesselwechsel_beendet'"


def upgrade() -> None:
    op.create_table(
        "schluesselwechsel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("alte_version", sa.Integer(), nullable=False),
        sa.Column("neue_version", sa.Integer(), nullable=False),
        sa.Column("alter_dek", sa.LargeBinary(), nullable=True),
        sa.Column("begonnen_am", sa.DateTime(timezone=True), nullable=False),
        sa.Column("beendet_am", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schluesselwechsel")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_schluesselwechsel_haushalt_id_haushalt")
        ),
        sa.CheckConstraint(
            "alte_version >= 1 AND neue_version = alte_version + 1",
            name=op.f("ck_schluesselwechsel_versionen"),
        ),
        sa.CheckConstraint(
            "(beendet_am IS NULL AND alter_dek IS NOT NULL AND octet_length(alter_dek) = 60)"
            " OR (beendet_am IS NOT NULL AND alter_dek IS NULL AND beendet_am >= begonnen_am)",
            name=op.f("ck_schluesselwechsel_stand"),
        ),
    )
    op.create_index(
        "ix_schluesselwechsel_laufend",
        "schluesselwechsel",
        ["haushalt_id"],
        unique=True,
        postgresql_where=sa.text("beendet_am IS NULL"),
    )
    op.execute(f"GRANT SELECT, INSERT ON public.schluesselwechsel TO {APP}")
    op.execute(f"GRANT UPDATE (alter_dek, beendet_am) ON public.schluesselwechsel TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.schluesselwechsel DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    op.execute("ALTER TABLE public.schluesselwechsel ENABLE ALWAYS TRIGGER audit_log")

    op.execute(f"GRANT DELETE ON public.schluessel_umschlag TO {APP}")
    op.execute(f"GRANT UPDATE (schluesselversion) ON public.dokument TO {APP}")
    op.add_column(
        "sitzung",
        sa.Column("schluesselversion", sa.Integer(), server_default="1", nullable=False),
    )
    op.alter_column("sitzung", "schluesselversion", server_default=None)
    op.create_check_constraint(
        op.f("ck_sitzung_schluesselversion"), "sitzung", "schluesselversion >= 1"
    )
    op.execute(f"GRANT UPDATE (dek, schluesselversion) ON public.sitzung TO {APP}")
    op.execute(
        f"GRANT UPDATE (oeffentlich, privat, angelegt_am) ON public.sicherungsschluessel TO {APP}"
    )

    op.drop_constraint(op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag")
    op.create_check_constraint(
        op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag", f"anlass IN ({ANLAESSE_NEU})"
    )


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.schluesselwechsel, public.sicherungsauftrag IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.schluesselwechsel)"
        " OR EXISTS (SELECT 1 FROM public.sicherungsauftrag"
        " WHERE anlass = 'schluesselwechsel_beendet') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0022 würde Schlüsselwechsel verwerfen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag")
    op.create_check_constraint(
        op.f("ck_sicherungsauftrag_anlass"), "sicherungsauftrag", f"anlass IN ({ANLAESSE_ALT})"
    )
    op.execute(
        "REVOKE UPDATE (oeffentlich, privat, angelegt_am) ON public.sicherungsschluessel"
        f" FROM {APP}"
    )
    op.execute(f"REVOKE UPDATE (dek, schluesselversion) ON public.sitzung FROM {APP}")
    op.drop_column("sitzung", "schluesselversion")
    op.execute(f"REVOKE UPDATE (schluesselversion) ON public.dokument FROM {APP}")
    op.execute(f"REVOKE DELETE ON public.schluessel_umschlag FROM {APP}")
    op.drop_table("schluesselwechsel")
