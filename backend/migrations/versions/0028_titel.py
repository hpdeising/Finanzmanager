# SPDX-License-Identifier: AGPL-3.0-or-later
"""Titel einer Akte (M9b).

Revision: 0028
Vorgänger: 0027

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-59.

- titel: beliebig viele Titel je Akte mit Art (``vollstreckungsbescheid``, ``urteil``,
  ``versaeumnisurteil``, ``kostenfestsetzungsbeschluss``, ``vergleich_gerichtlich``,
  ``vollstreckbare_urkunde``, ``verwaltungsakt``, ``sonstiger``, ``unbekannt``), Stelle (Gericht
  oder Behörde) und Aktenzeichen als je eine Zeile bis 300 Zeichen ohne Steuerzeichen, Land
  (zwei Großbuchstaben; welche Länder es gibt, prüft die Anwendung gegen die Stammdaten),
  Tag des Erlasses und Nachweis (``liegt_vor``, ``behauptet``). Land und Tag des Erlasses sind
  optional. Die Laufnummer hält die Reihenfolge der Erfassung, auch innerhalb einer
  Transaktion. Mit der Akte verschwinden ihre Titel.
- ereignis.titel_id: Zustellung und Rechtskraft bleiben Ereignisse und verweisen optional auf
  ihren Titel. Der Titel gehört zur Akte des Ereignisses (zusammengesetzter Fremdschlüssel,
  dafür eine Eindeutigkeit über Akte und ID). Einen Titel, auf den ein Ereignis verweist,
  lehnt die Datenbank zu löschen ab. Bestehende Ereignisse verweisen auf keinen Titel; die
  Migration legt keine Titel an.

Rechte der Laufzeitrolle (E-19): ``titel`` lesen, anlegen, seine Angaben ändern und löschen.
``ereignis.titel_id`` deckt das Tabellenrecht aus Migration 0003. Das Audit-Log (Migration 0019)
protokolliert den Titel unter seiner Akte.

Rückweg: Er bricht ab, sobald es einen Titel gibt; der ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | tuple[str, ...] | None = "0027"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ZEILE = 300
ARTEN = (
    "'vollstreckungsbescheid', 'urteil', 'versaeumnisurteil', 'kostenfestsetzungsbeschluss',"
    " 'vergleich_gerichtlich', 'vollstreckbare_urkunde', 'verwaltungsakt', 'sonstiger',"
    " 'unbekannt'"
)
NACHWEISE = "'liegt_vor', 'behauptet'"


def _zeile(spalte: str) -> str:
    return rf"char_length({spalte}) BETWEEN 1 AND {ZEILE} AND {spalte} !~ '[\x01-\x1f]'"


def upgrade() -> None:
    op.create_table(
        "titel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("stelle", sa.Text(), nullable=False),
        sa.Column("land", sa.Text(), nullable=True),
        sa.Column("aktenzeichen", sa.Text(), nullable=False),
        sa.Column("erlassen_am", sa.Date(), nullable=True),
        sa.Column("nachweis", sa.Text(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("laufnummer", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_titel")),
        sa.ForeignKeyConstraint(
            ["akte_id"], ["akte.id"], name=op.f("fk_titel_akte_id_akte"), ondelete="CASCADE"
        ),
        sa.UniqueConstraint("akte_id", "id", name=op.f("uq_titel_akte_id")),
        sa.CheckConstraint(f"art IN ({ARTEN})", name=op.f("ck_titel_art")),
        sa.CheckConstraint(f"nachweis IN ({NACHWEISE})", name=op.f("ck_titel_nachweis")),
        sa.CheckConstraint(_zeile("stelle"), name=op.f("ck_titel_stelle")),
        sa.CheckConstraint(_zeile("aktenzeichen"), name=op.f("ck_titel_aktenzeichen")),
        sa.CheckConstraint("land ~ '^[A-Z]{2}$'", name=op.f("ck_titel_land")),
    )
    op.create_index(op.f("ix_titel_akte_id"), "titel", ["akte_id"])

    op.add_column("ereignis", sa.Column("titel_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_ereignis_akte_id_titel"),
        "ereignis",
        "titel",
        ["akte_id", "titel_id"],
        ["akte_id", "id"],
    )
    op.create_index(op.f("ix_ereignis_titel_id"), "ereignis", ["titel_id"])

    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.titel TO {APP}")
    op.execute(
        "GRANT UPDATE (art, stelle, land, aktenzeichen, erlassen_am, nachweis)"
        f" ON public.titel TO {APP}"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.titel DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('akte_id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.titel ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.titel, public.ereignis IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.titel) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0028 würde Titel löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_index(op.f("ix_ereignis_titel_id"), table_name="ereignis")
    op.drop_constraint(op.f("fk_ereignis_akte_id_titel"), "ereignis", type_="foreignkey")
    op.drop_column("ereignis", "titel_id")
    op.drop_table("titel")
