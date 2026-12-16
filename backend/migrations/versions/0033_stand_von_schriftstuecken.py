# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand von Schriftstücken an Akte und Gläubiger (M9b).

Revision: 0033
Vorgänger: 0032

Umsetzung von Fachkonzept Kap. 4.5 und 9 und E-60.

- akte_dokument und glaeubiger_dokument bekommen je Bezeichnung, Datum des Schreibens,
  versendet am und gegenstandslos. Die Bezeichnung hat bis 2.000 Zeichen und ist mit dem DEK
  verschlüsselt (E-62); ihre Schlüsselversion steht daneben und ist ``NULL`` genau dann, wenn es
  keine Bezeichnung gibt. Gegenstandslos ist ``false``, bis der Nutzer es setzt. Bestehende
  Zuordnungen bleiben ohne Angaben.

Rechte der Laufzeitrolle (E-19): An beiden Tabellen ändert sie nur diese Spalten und die
Schlüsselversion; Akte, Gläubiger, Dokument, Eigentümer und die Kennzeichnung als Entwurf
ändern sich so nie. Datei und Inhalt bleiben unveränderlich (E-43). Das Audit-Log (Migrationen
0019 und 0031) hält jede Änderung mit den Namen der Felder fest.

Rückweg: Er bricht ab, sobald eine Zuordnung Angaben trägt; sie gingen sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | tuple[str, ...] | None = "0032"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
BEZEICHNUNG = 2_000
TABELLEN = ("akte_dokument", "glaeubiger_dokument")
SPALTEN = "bezeichnung, schluesselversion, datum_schreiben, versendet_am, gegenstandslos"


def upgrade() -> None:
    for tabelle in TABELLEN:
        op.add_column(tabelle, sa.Column("bezeichnung", sa.LargeBinary(), nullable=True))
        op.add_column(tabelle, sa.Column("schluesselversion", sa.Integer(), nullable=True))
        op.add_column(tabelle, sa.Column("datum_schreiben", sa.Date(), nullable=True))
        op.add_column(tabelle, sa.Column("versendet_am", sa.Date(), nullable=True))
        op.add_column(
            tabelle,
            sa.Column(
                "gegenstandslos", sa.Boolean(), server_default=sa.text("false"), nullable=False
            ),
        )
        op.create_check_constraint(
            op.f(f"ck_{tabelle}_bezeichnung_laenge"),
            tabelle,
            f"octet_length(bezeichnung) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * BEZEICHNUNG}",
        )
        op.create_check_constraint(
            op.f(f"ck_{tabelle}_schluesselversion"), tabelle, "schluesselversion >= 1"
        )
        op.create_check_constraint(
            op.f(f"ck_{tabelle}_texte_version"),
            tabelle,
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)",
        )
        op.execute(f"GRANT UPDATE ({SPALTEN}) ON public.{tabelle} TO {APP}")


def downgrade() -> None:
    for tabelle in TABELLEN:
        op.execute(f"LOCK TABLE public.{tabelle} IN ACCESS EXCLUSIVE MODE")
        op.execute(
            "DO $$ BEGIN"  # noqa: S608
            f" IF EXISTS (SELECT 1 FROM public.{tabelle}"
            " WHERE bezeichnung IS NOT NULL OR datum_schreiben IS NOT NULL"
            " OR versendet_am IS NOT NULL OR gegenstandslos) THEN"
            " RAISE EXCEPTION USING"
            " MESSAGE = 'Rückweg von 0033 würde Angaben zu Schriftstücken löschen; abgebrochen.',"
            " ERRCODE = 'object_not_in_prerequisite_state';"
            " END IF;"
            " END $$"
        )
    for tabelle in TABELLEN:
        op.execute(f"REVOKE UPDATE ({SPALTEN}) ON public.{tabelle} FROM {APP}")
        for spalte in ("gegenstandslos", "versendet_am", "datum_schreiben"):
            op.drop_column(tabelle, spalte)
        op.drop_constraint(op.f(f"ck_{tabelle}_texte_version"), tabelle, type_="check")
        op.drop_constraint(op.f(f"ck_{tabelle}_schluesselversion"), tabelle, type_="check")
        op.drop_constraint(op.f(f"ck_{tabelle}_bezeichnung_laenge"), tabelle, type_="check")
        op.drop_column(tabelle, "schluesselversion")
        op.drop_column(tabelle, "bezeichnung")
