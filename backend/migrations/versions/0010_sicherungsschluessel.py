# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherungsschlüssel des Haushalts.

Revision: 0010
Vorgänger: 0009

Umsetzung von Fachkonzept Kap. 11.1 (Sicherung) und E-44 für Meilenstein M8, Teil 4.

- sicherungsschluessel: je Haushalt ein Schlüsselpaar für HPKE (RFC 9180, X25519). Der
  öffentliche Schlüssel (32 Byte) verschlüsselt jede Sicherung, ohne dass dafür jemand
  angemeldet sein muss. Der private Schlüssel ist mit dem DEK umschlossen (AES-256-GCM, Nonce,
  Chiffrat, Tag; 60 Byte); ihn öffnet nur, wer Passwort oder Wiederherstellungsschlüssel kennt.

Rechte der Laufzeitrolle (E-19): anlegen und lesen. Ein Sicherungsschlüssel wird nie geändert
oder gelöscht; ein Wechsel des DEK ist in M8 nicht vorgesehen.

Rückweg: Er löscht die Tabelle. Ältere Sicherungen bleiben lesbar, weil jede ihren
umschlossenen privaten Schlüssel im Kopf trägt; die nächste Anmeldung legt ein neues Paar an.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | tuple[str, ...] | None = "0009"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "sicherungsschluessel",
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("oeffentlich", sa.LargeBinary(), nullable=False),
        sa.Column("privat", sa.LargeBinary(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("haushalt_id", name=op.f("pk_sicherungsschluessel")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_sicherungsschluessel_haushalt_id_haushalt"),
        ),
        sa.CheckConstraint(
            "octet_length(oeffentlich) = 32",
            name=op.f("ck_sicherungsschluessel_oeffentlich_laenge"),
        ),
        sa.CheckConstraint(
            "octet_length(privat) = 60", name=op.f("ck_sicherungsschluessel_privat_laenge")
        ),
    )
    op.execute(f"GRANT SELECT, INSERT ON public.sicherungsschluessel TO {APP}")


def downgrade() -> None:
    op.drop_table("sicherungsschluessel")
