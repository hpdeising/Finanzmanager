# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abgelegte Schreiben als Entwurf kennzeichnen (Fachkonzept Kap. 9, 4.5).

Ein erzeugtes Schreiben wird auf Wunsch als Dokument der Akte abgelegt (Entscheidung vom
08.12.2026). Die Spalte ``akte_dokument.entwurf`` kennzeichnet es; bestehende Zeilen sind
hochgeladene Dokumente und keine Entwürfe. Die Rechte der Laufzeitrolle bleiben: Sie legt
Zeilen an und liest sie, ändert sie aber nicht (Migration 0008).

Rückweg: Die Spalte entfällt; das abgelegte PDF bleibt als gewöhnliches Dokument der Akte.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | tuple[str, ...] | None = "0010"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "akte_dokument",
        sa.Column("entwurf", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("akte_dokument", "entwurf")
