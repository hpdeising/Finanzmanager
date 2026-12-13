# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselpaar je Benutzer und HPKE-Umschlag des DEK (M9a).

Revision: 0020
Vorgänger: 0019

Umsetzung von Fachkonzept Kap. 4.5 und 11.1, E-51 und E-56.

- benutzerschluessel: je Benutzer der öffentliche Schlüssel (X25519, 32 Byte). Der private
  Schlüssel steht nur umschlossen in ``schluessel_umschlag``.
- dek_umschlag: der DEK als HPKE-Umschlag an den öffentlichen Schlüssel eines Benutzers, je
  Benutzer und Schlüsselversion (gekapselter Schlüssel und Chiffrat, 80 Byte).
- schluessel_umschlag.inhalt: was ein Umschlag umschließt, ``dek`` (bis M9) oder ``privat``
  (den privaten Schlüssel des Benutzers, ab M9a). Bestehende Umschläge umschließen den DEK.
  Die Migration kennt kein Passwort und kann sie nicht umstellen; das tut die erste Anmeldung
  nach dem Update (E-56). Bis dahin öffnet das bisherige Passwort weiter den DEK.

Rechte der Laufzeitrolle (E-19): an beiden neuen Tabellen lesen, anlegen und löschen (beim
Entfernen eines Benutzers und nach einem Schlüsselwechsel, E-52), nichts ändern; an
``schluessel_umschlag`` zusätzlich ``inhalt`` ändern. Beide Tabellen stehen im Audit-Log
(E-55), Entität ist der Benutzer.

Rückweg: Er bricht ab, sobald ein Benutzer ein Schlüsselpaar hat oder ein Umschlag den
privaten Schlüssel umschließt; die alte Fassung könnte sonst den DEK nicht mehr öffnen.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | tuple[str, ...] | None = "0019"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
NEUE_TABELLEN = ("benutzerschluessel", "dek_umschlag")


def upgrade() -> None:
    op.create_table(
        "benutzerschluessel",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("oeffentlich", sa.LargeBinary(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_benutzerschluessel")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"],
            ["benutzer.id"],
            name=op.f("fk_benutzerschluessel_benutzer_id_benutzer"),
        ),
        sa.CheckConstraint(
            "octet_length(oeffentlich) = 32", name=op.f("ck_benutzerschluessel_oeffentlich_laenge")
        ),
    )
    op.create_table(
        "dek_umschlag",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("umschlag", sa.LargeBinary(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("benutzer_id", "schluesselversion", name=op.f("pk_dek_umschlag")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"],
            ["benutzerschluessel.benutzer_id"],
            name=op.f("fk_dek_umschlag_benutzer_id_benutzerschluessel"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_dek_umschlag_schluesselversion_positiv")
        ),
        sa.CheckConstraint(
            "octet_length(umschlag) = 80", name=op.f("ck_dek_umschlag_umschlag_laenge")
        ),
    )
    for tabelle in NEUE_TABELLEN:
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        op.execute(
            f"CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('benutzer_id')"
        )
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")

    op.add_column(
        "schluessel_umschlag",
        sa.Column("inhalt", sa.Text(), server_default=sa.text("'dek'"), nullable=False),
    )
    # Neue Umschläge nennen ihren Inhalt ausdrücklich.
    op.alter_column("schluessel_umschlag", "inhalt", server_default=None)
    op.create_check_constraint(
        op.f("ck_schluessel_umschlag_inhalt"), "schluessel_umschlag", "inhalt IN ('dek', 'privat')"
    )
    op.execute(f"GRANT UPDATE (inhalt) ON public.schluessel_umschlag TO {APP}")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.benutzerschluessel, public.dek_umschlag, public.schluessel_umschlag"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.benutzerschluessel)"
        " OR EXISTS (SELECT 1 FROM public.schluessel_umschlag WHERE inhalt = 'privat') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0020 würde Schlüssel der Benutzer löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.execute(f"REVOKE UPDATE (inhalt) ON public.schluessel_umschlag FROM {APP}")
    op.drop_constraint(op.f("ck_schluessel_umschlag_inhalt"), "schluessel_umschlag")
    op.drop_column("schluessel_umschlag", "inhalt")
    op.drop_table("dek_umschlag")
    op.drop_table("benutzerschluessel")
