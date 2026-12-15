# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tag der Eröffnung und verschlüsselte Texte an der Akte (M9b).

Revision: 0025
Vorgänger: 0024

Umsetzung von Fachkonzept Kap. 4.3, 4.5 und 11.1, E-57, E-62 und E-63.

- akte.eroeffnet_am: Tag der Eröffnung. Bisher berechnet aus ``angelegt_am`` in der Zeitzone
  der Installation; bestehende Akten bekommen genau diesen Tag. Neue Akten bekommen ihn als
  Vorgabe von der Datenbank, aus demselben Zeitpunkt wie ``angelegt_am``. Eine übernommene Akte
  darf einen anderen Tag mitbringen (E-63).
- akte.rechtsgrund, akte.notiz, akte.einschaetzung: Texte des Nutzers, verschlüsselt mit dem
  DEK des Haushalts (AES-256-GCM: Nonce, Chiffrat und Tag, E-62). Leer ist ``NULL``.
  Rechtsgrund bis 1.000 Zeichen, Notiz und Einschätzung bis 20.000 Zeichen; in UTF-8 sind das
  höchstens 4 Byte je Zeichen, dazu 28 Byte für Nonce und Tag.
- akte.schluesselversion: Version des DEK für alle Texte der Zeile; ``NULL`` genau dann, wenn
  die Akte keinen Text hat.

Die Laufzeitrolle darf ``akte`` schon ändern (Migration 0003). Der Trigger des Audit-Logs
(Migration 0019) nennt geänderte Texte mit dem Feldnamen, ohne Wert (E-55).

Die Zeitzone ``Europe/Berlin`` ist die der Installation (``app.kern.zeit.ZEITZONE``).

Rückweg: Er bricht ab, sobald eine Akte einen Text hat oder einen Tag der Eröffnung, der nicht
der Tag ihrer Anlage ist; beides ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | tuple[str, ...] | None = "0024"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
TEXTE = (("rechtsgrund", 1_000), ("notiz", 20_000), ("einschaetzung", 20_000))


def upgrade() -> None:
    op.add_column("akte", sa.Column("eroeffnet_am", sa.Date(), nullable=True))
    op.execute(
        "UPDATE public.akte SET eroeffnet_am = (angelegt_am AT TIME ZONE 'Europe/Berlin')::date"
    )
    # Das UPDATE hinterlässt zurückgestellte Ereignisse des Audit-Triggers (Migration 0019);
    # mit ihnen lehnt PostgreSQL jedes weitere ALTER TABLE in dieser Transaktion ab. Sofort
    # ausgelöst schreibt der Trigger nichts, weil die Eigentümerrolle handelt; danach gilt
    # wieder „am Ende der Transaktion“.
    op.execute("SET CONSTRAINTS public.audit_log IMMEDIATE")
    op.execute("SET CONSTRAINTS public.audit_log DEFERRED")
    op.alter_column(
        "akte",
        "eroeffnet_am",
        nullable=False,
        server_default=sa.text("(now() AT TIME ZONE 'Europe/Berlin')::date"),
    )
    for spalte, zeichen in TEXTE:
        op.add_column("akte", sa.Column(spalte, sa.LargeBinary(), nullable=True))
        op.create_check_constraint(
            op.f(f"ck_akte_{spalte}_laenge"),
            "akte",
            f"octet_length({spalte}) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * zeichen}",
        )
    op.add_column("akte", sa.Column("schluesselversion", sa.Integer(), nullable=True))
    op.create_check_constraint(op.f("ck_akte_schluesselversion"), "akte", "schluesselversion >= 1")
    op.create_check_constraint(
        op.f("ck_akte_texte_version"),
        "akte",
        "(schluesselversion IS NULL)"
        " = (rechtsgrund IS NULL AND notiz IS NULL AND einschaetzung IS NULL)",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.akte IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.akte WHERE schluesselversion IS NOT NULL"
        " OR eroeffnet_am <> (angelegt_am AT TIME ZONE 'Europe/Berlin')::date) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0025 würde Texte oder den Tag der Eröffnung löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_akte_texte_version"), "akte", type_="check")
    op.drop_constraint(op.f("ck_akte_schluesselversion"), "akte", type_="check")
    op.drop_column("akte", "schluesselversion")
    for spalte, _ in reversed(TEXTE):
        op.drop_constraint(op.f(f"ck_akte_{spalte}_laenge"), "akte", type_="check")
        op.drop_column("akte", spalte)
    op.drop_column("akte", "eroeffnet_am")
