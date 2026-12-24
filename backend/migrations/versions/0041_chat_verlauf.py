# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verlauf des Chats und Erlaubnis an der Akte (M9d).

Revision: 0041
Vorgänger: 0040

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 („Chat in der Akte (M9d, E-66)“).

- akte.sprachmodell_andere: Andere dürfen die Akte mit einem Sprachmodell besprechen, im Chat
  und über den MCP-Server. Vorgabe nein, auch für bestehende Akten.
- chat_gespraech: Haushalt, Akte, Benutzer, begonnen am. Akte und Benutzer gehören zum Haushalt
  der Zeile (zusammengesetzte Fremdschlüssel); mit der Akte verschwinden ihre Gespräche.
- chat_nachricht: Gespräch, Laufnummer, Rolle, Inhalt (verschlüsselt mit dem DEK, E-62),
  Schlüsselversion, Stand, verbrauchte Token, angelegt am. Mit dem Gespräch verschwinden seine
  Nachrichten.

Rechte der Laufzeitrolle (E-19): lesen, anlegen und löschen; ändern nur Inhalt und
Schlüsselversion einer Nachricht (Schlüsselwechsel, E-52). ``akte`` darf sie schon ändern
(Migration 0003).

Audit-Log (E-55): Die Einstellung steht unter der Akte, mit ihrem Namen; der Trigger an ``akte``
erfasst sie. Der Verlauf steht nicht darin.

Rückweg: Er bricht ab, solange es ein Gespräch gibt oder eine Akte die Einstellung trägt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | tuple[str, ...] | None = "0040"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM; Höchstlänge des Inhalts in Byte.
UEBERHANG = 28
INHALT = 1_300_000
REGELN = {
    "laufnummer": "laufnummer >= 1",
    "rolle": "rolle IN ('person', 'modell')",
    "stand": "stand IN ('vollstaendig', 'abgebrochen', 'fehlgeschlagen')",
    "person": "rolle = 'modell' OR (stand = 'vollstaendig' AND eingabe_token IS NULL"
    " AND ausgabe_token IS NULL)",
    "token": "eingabe_token >= 0 AND ausgabe_token >= 0",
    "inhalt_laenge": f"octet_length(inhalt) BETWEEN {UEBERHANG + 1} AND {INHALT}",
    "schluesselversion": "schluesselversion >= 1",
}


def _uuid(name: str, *, schluessel: bool = False) -> sa.Column[object]:
    vorgabe = sa.text("gen_random_uuid()") if schluessel else None
    return sa.Column(name, sa.Uuid(), server_default=vorgabe, nullable=False)


def _zeitpunkt(name: str) -> sa.Column[object]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.add_column(
        "akte",
        sa.Column(
            "sprachmodell_andere", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_table(
        "chat_gespraech",
        _uuid("id", schluessel=True),
        _uuid("haushalt_id"),
        _uuid("akte_id"),
        _uuid("benutzer_id"),
        _zeitpunkt("begonnen_am"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_gespraech")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_chat_gespraech_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "akte_id"],
            ["akte.haushalt_id", "akte.id"],
            name=op.f("fk_chat_gespraech_haushalt_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_chat_gespraech_benutzer_id_benutzer"),
        ),
    )
    for spalte in ("haushalt_id", "akte_id", "benutzer_id"):
        op.create_index(op.f(f"ix_chat_gespraech_{spalte}"), "chat_gespraech", [spalte])
    op.create_table(
        "chat_nachricht",
        _uuid("id", schluessel=True),
        _uuid("gespraech_id"),
        sa.Column("laufnummer", sa.Integer(), nullable=False),
        sa.Column("rolle", sa.Text(), nullable=False),
        sa.Column("inhalt", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("stand", sa.Text(), nullable=False),
        sa.Column("eingabe_token", sa.BigInteger(), nullable=True),
        sa.Column("ausgabe_token", sa.BigInteger(), nullable=True),
        _zeitpunkt("angelegt_am"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_nachricht")),
        sa.ForeignKeyConstraint(
            ["gespraech_id"],
            ["chat_gespraech.id"],
            name=op.f("fk_chat_nachricht_gespraech_id_chat_gespraech"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "gespraech_id", "laufnummer", name=op.f("uq_chat_nachricht_gespraech_id")
        ),
        *(
            sa.CheckConstraint(regel, name=op.f(f"ck_chat_nachricht_{name}"))
            for name, regel in REGELN.items()
        ),
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.chat_gespraech TO {APP}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.chat_nachricht TO {APP}")
    op.execute(f"GRANT UPDATE (inhalt, schluesselversion) ON public.chat_nachricht TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.akte, public.chat_gespraech IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.chat_gespraech)"
        " OR EXISTS (SELECT 1 FROM public.akte WHERE sprachmodell_andere) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0041 würde den Verlauf des Chats oder die Einstellung an einer"
        " Akte löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("chat_nachricht")
    op.drop_table("chat_gespraech")
    op.drop_column("akte", "sprachmodell_andere")
