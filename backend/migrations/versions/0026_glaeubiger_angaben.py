# SPDX-License-Identifier: AGPL-3.0-or-later
"""Art, Kontaktangaben und verschlüsselte Notiz am Gläubiger (M9b).

Revision: 0026
Vorgänger: 0025

Umsetzung von Fachkonzept Kap. 4.5 und 11.1, E-57 und E-62.

- glaeubiger.art: ``originaerglaeubiger``, ``inkasso``, ``erwerber``, ``rechtsanwalt`` oder
  ``sonstige``; ``NULL`` heißt: nicht angegeben. Bestehende Gläubiger bleiben ohne Art, weil
  die Migration sie nicht kennt.
- glaeubiger.ansprechpartner, glaeubiger.telefon, glaeubiger.email: je eine Zeile bis 300
  Zeichen ohne Steuerzeichen, lesbar.
- glaeubiger.notiz: Text des Nutzers bis 20.000 Zeichen, verschlüsselt mit dem DEK des
  Haushalts (AES-256-GCM: Nonce, Chiffrat und Tag, E-62); in UTF-8 höchstens 4 Byte je Zeichen,
  dazu 28 Byte für Nonce und Tag. Leer ist ``NULL``.
- glaeubiger.schluesselversion: Version des DEK der Notiz; ``NULL`` genau dann, wenn es keine
  Notiz gibt.

Die freien Felder ``vertreter`` und ``kontakt`` bleiben im Klartext stehen: Die Migration kennt
den DEK nicht und kann die Notiz nicht verschlüsseln. Beim nächsten Zugang mit dem DEK, etwa
der ersten Anmeldung danach, schreibt die Anwendung sie in die Notiz und leert sie in derselben
Transaktion. Eine spätere Migration entfernt die beiden Spalten.

Die Laufzeitrolle darf ``glaeubiger`` schon ändern (Migration 0003). Der Trigger des
Audit-Logs (Migration 0019) nennt eine geänderte Notiz mit dem Feldnamen, ohne Wert (E-55).

Rückweg: Er bricht ab, sobald ein Gläubiger eine Art, eine Kontaktangabe oder eine Notiz hat;
das ginge sonst verloren. Auch eine übertragene Notiz zählt, denn ihre freien Felder sind dann
schon leer.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | tuple[str, ...] | None = "0025"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
NOTIZ = 20_000
ZEILE = 300
KONTAKT = ("ansprechpartner", "telefon", "email")
ARTEN = "'originaerglaeubiger', 'inkasso', 'erwerber', 'rechtsanwalt', 'sonstige'"


def upgrade() -> None:
    op.add_column("glaeubiger", sa.Column("art", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_glaeubiger_art"), "glaeubiger", f"art IN ({ARTEN})")
    for spalte in KONTAKT:
        op.add_column("glaeubiger", sa.Column(spalte, sa.Text(), nullable=True))
        op.create_check_constraint(
            op.f(f"ck_glaeubiger_{spalte}"),
            "glaeubiger",
            rf"char_length({spalte}) BETWEEN 1 AND {ZEILE} AND {spalte} !~ '[\x01-\x1f]'",
        )
    op.add_column("glaeubiger", sa.Column("notiz", sa.LargeBinary(), nullable=True))
    op.create_check_constraint(
        op.f("ck_glaeubiger_notiz_laenge"),
        "glaeubiger",
        f"octet_length(notiz) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * NOTIZ}",
    )
    op.add_column("glaeubiger", sa.Column("schluesselversion", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_glaeubiger_schluesselversion"), "glaeubiger", "schluesselversion >= 1"
    )
    op.create_check_constraint(
        op.f("ck_glaeubiger_texte_version"),
        "glaeubiger",
        "(schluesselversion IS NULL) = (notiz IS NULL)",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.glaeubiger IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.glaeubiger WHERE art IS NOT NULL"
        " OR ansprechpartner IS NOT NULL OR telefon IS NOT NULL OR email IS NOT NULL"
        " OR schluesselversion IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0026 würde Angaben oder Notizen von Gläubigern löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_glaeubiger_texte_version"), "glaeubiger", type_="check")
    op.drop_constraint(op.f("ck_glaeubiger_schluesselversion"), "glaeubiger", type_="check")
    op.drop_column("glaeubiger", "schluesselversion")
    op.drop_constraint(op.f("ck_glaeubiger_notiz_laenge"), "glaeubiger", type_="check")
    op.drop_column("glaeubiger", "notiz")
    for spalte in reversed(KONTAKT):
        op.drop_constraint(op.f(f"ck_glaeubiger_{spalte}"), "glaeubiger", type_="check")
        op.drop_column("glaeubiger", spalte)
    op.drop_constraint(op.f("ck_glaeubiger_art"), "glaeubiger", type_="check")
    op.drop_column("glaeubiger", "art")
