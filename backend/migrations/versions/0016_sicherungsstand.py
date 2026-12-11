# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand der Sicherung je Haushalt.

Revision: 0016
Vorgänger: 0015

Umsetzung von Fachkonzept Kap. 11.1 (Stand der Sicherung, M9) und E-19.

Nach jedem Versuch, täglich, auf Auftrag oder mit ``sichern.sh``, hält der Finanzmanager
Zeitpunkt und Ergebnis fest. Die Oberfläche warnt danach, wenn der letzte Versuch gescheitert
ist, die letzte Sicherung älter als 36 Stunden ist oder es noch keine gibt.

- sicherungsstand: eine Zeile je Haushalt. ``versuch_am`` ist der letzte Versuch,
  ``ergebnis`` sein Ergebnis (``erfolg``, ``ziel_ohne_markierung`` oder ``fehlgeschlagen``),
  ``erfolg_am`` die letzte gelungene Sicherung. Keine Inhalte, Pfade oder Fehlertexte. Die
  Regel ``ck_sicherungsstand_erfolg`` legt fest: Nach einem Erfolg ist ``erfolg_am`` der
  Zeitpunkt des Versuchs, sonst früher oder leer.

Rechte der Laufzeitrolle (E-19): nur lesen. Schreiben darf allein die Eigentümerrolle, mit
der der Dienst ``sicherung`` und ``sichern`` arbeiten.

Rückweg: Er löscht die Tabelle.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | tuple[str, ...] | None = "0015"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "sicherungsstand",
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("versuch_am", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ergebnis", sa.Text(), nullable=False),
        sa.Column("erfolg_am", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("haushalt_id", name=op.f("pk_sicherungsstand")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_sicherungsstand_haushalt_id_haushalt"),
        ),
        sa.CheckConstraint(
            "ergebnis IN ('erfolg', 'ziel_ohne_markierung', 'fehlgeschlagen')",
            name=op.f("ck_sicherungsstand_ergebnis"),
        ),
        sa.CheckConstraint(
            "(ergebnis = 'erfolg' AND erfolg_am IS NOT NULL AND erfolg_am = versuch_am)"
            " OR (ergebnis <> 'erfolg' AND (erfolg_am IS NULL OR erfolg_am <= versuch_am))",
            name=op.f("ck_sicherungsstand_erfolg"),
        ),
    )
    op.execute(f"GRANT SELECT ON public.sicherungsstand TO {APP}")


def downgrade() -> None:
    op.drop_table("sicherungsstand")
