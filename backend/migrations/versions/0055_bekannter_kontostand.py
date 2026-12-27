# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bekannter Kontostand als fester Punkt eines Kontos (M9f).

Revision: 0055
Vorgänger: 0054

Umsetzung von Fachkonzept Kap. 4.5, 5.8 und 8, E-76:

- ``bankkonto``: bekannter Stand am Ende des Tages ``bekannt_am``, beide leer ohne bekannten
  Stand; ``bekannt_offen`` sagt, dass an diesem Tag noch Umsätze folgen konnten. Anfangsbestand
  und Beginn rechnet das Programm ab jetzt daraus.
- ``umsatz.nach_stand``: Der Umsatz trägt den Tag des bekannten Stands, kam aber erst danach.
- ``csv_profil.spalte_saldo``: Spalte mit dem Saldo nach jedem Umsatz.

Bestehende Konten: Der Anfangsbestand am Anfang eines Tages wird zum bekannten Stand am Ende des
Vortags. Keine Buchung ändert sich, alle Kontostände bleiben gleich.

Rechte der Laufzeitrolle (E-19): Sie darf die neuen Spalten ändern; an ``csv_profil`` hat sie das
Recht für die ganze Tabelle. Das Audit-Log protokolliert sie wie die übrigen Spalten.

Rückweg: entfernt die Spalten. Anfangsbestand, Beginn und Buchungen bleiben; ein Stand, den die
Person zu einem späteren Tag angegeben hat, steckt darin.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | tuple[str, ...] | None = "0054"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.add_column("bankkonto", sa.Column("bekannter_stand", sa.Numeric(19, 4), nullable=True))
    op.add_column("bankkonto", sa.Column("bekannt_am", sa.Date(), nullable=True))
    op.add_column(
        "bankkonto",
        sa.Column("bekannt_offen", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute(
        "UPDATE public.bankkonto SET bekannter_stand = anfangsbestand,"
        " bekannt_am = greatest(anfang_am - 1, DATE '0001-01-01')"
    )
    # Mit Konten im Bestand stehen jetzt aufgeschobene Prüfungen an (Audit-Log), und die Tabelle
    # ließe sich in derselben Transaktion nicht weiter ändern, auch nicht von späteren Migrationen.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute("SET CONSTRAINTS ALL DEFERRED")
    op.create_check_constraint(
        op.f("ck_bankkonto_bekannt"),
        "bankkonto",
        "(bekannter_stand IS NULL) = (bekannt_am IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_bankkonto_bekannt_offen"),
        "bankkonto",
        "NOT bekannt_offen OR bekannt_am IS NOT NULL",
    )
    op.add_column(
        "umsatz", sa.Column("nach_stand", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("csv_profil", sa.Column("spalte_saldo", sa.Text(), nullable=True))
    op.execute(
        f"GRANT UPDATE (bekannter_stand, bekannt_am, bekannt_offen) ON public.bankkonto TO {APP}"
    )
    op.execute(f"GRANT UPDATE (nach_stand) ON public.umsatz TO {APP}")


def downgrade() -> None:
    op.drop_column("csv_profil", "spalte_saldo")
    op.drop_column("umsatz", "nach_stand")
    for spalte in ("bekannt_offen", "bekannt_am", "bekannter_stand"):
        op.drop_column("bankkonto", spalte)
