# SPDX-License-Identifier: AGPL-3.0-or-later
"""Absender der Schreiben am Benutzer, mit dem DEK verschlüsselt.

Revision: 0015
Vorgänger: 0014

Umsetzung von Fachkonzept Kap. 9 und E-47 (Entscheidung vom 08.12.2026) für Meilenstein M8.

- absender: je Benutzer höchstens ein gemerkter Absender. ``inhalt`` ist die Postanschrift,
  verschlüsselt mit AES-256-GCM unter dem DEK des Benutzers (Kap. 11.1): Nonce, Chiffrat und
  Tag. Ohne Anmeldung lässt er sich nicht lesen, auch nicht aus einer Sicherung.
  ``schluesselversion`` nennt die Fassung der Verschlüsselung wie beim Dokument.

Rechte der Laufzeitrolle: lesen, anlegen, löschen; ändern nur Inhalt, Schlüsselversion und
Zeitpunkt. Der Benutzer einer Zeile ändert sich nie.

Rückweg: Er löscht die Tabelle und damit die gemerkten Absender.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | tuple[str, ...] | None = "0014"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "absender",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("inhalt", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column(
            "geaendert_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_absender")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_absender_benutzer_id_benutzer")
        ),
        sa.CheckConstraint(
            "octet_length(inhalt) BETWEEN 29 AND 16384", name=op.f("ck_absender_inhalt_laenge")
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_absender_schluesselversion")),
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.absender TO {APP}")
    op.execute(
        f"GRANT UPDATE (inhalt, schluesselversion, geaendert_am) ON public.absender TO {APP}"
    )


def downgrade() -> None:
    op.drop_table("absender")
