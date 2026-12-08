# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselmodell: umschlossener Haushaltsschlüssel je Benutzer und in der Sitzung.

Revision: 0007
Vorgänger: 0006

Umsetzung von Fachkonzept Kap. 11.1 (Dokumente, Schlüsselmodell) für Meilenstein M8, Teil 2.

- schluessel_umschlag: je Benutzer und Art (``passwort``, ``wiederherstellung``) der DEK,
  umschlossen mit AES-256-GCM unter einem Schlüssel, den Argon2id aus Passwort bzw.
  Wiederherstellungsschlüssel ableitet. Gespeichert sind Salz, Parameter von Argon2id und der
  Umschlag (Nonce, Chiffrat, Tag; 60 Byte). ``bestaetigt_am`` hält fest, wann der Benutzer den
  Wiederherstellungsschlüssel durch erneute Eingabe bestätigt hat (Kap. 11.2, Schritt 6).
- sitzung.dek: der DEK, umschlossen mit einem Schlüssel aus dem Sitzungstoken. Bestehende
  Sitzungen haben keinen und enden deshalb mit dieser Migration; die nächste Anmeldung legt
  für Benutzer aus 0006 den DEK und den Wiederherstellungsschlüssel an.

Rechte der Laufzeitrolle (E-19): Umschläge anlegen und lesen; ändern nur Salz, Parameter,
Umschlag und die beiden Zeitpunkte (neu umschließen, bestätigen); nie löschen.

Rückweg: Er bricht ab, sobald es Umschläge gibt; ohne sie wären alle Dokumente verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | tuple[str, ...] | None = "0006"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "schluessel_umschlag",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("salz", sa.LargeBinary(), nullable=False),
        sa.Column("kdf_speicher", sa.Integer(), nullable=False),
        sa.Column("kdf_durchlaeufe", sa.Integer(), nullable=False),
        sa.Column("kdf_parallel", sa.Integer(), nullable=False),
        sa.Column("umschlag", sa.LargeBinary(), nullable=False),
        sa.Column("umschlossen_am", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bestaetigt_am", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("benutzer_id", "art", name=op.f("pk_schluessel_umschlag")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"],
            ["benutzer.id"],
            name=op.f("fk_schluessel_umschlag_benutzer_id_benutzer"),
        ),
        sa.CheckConstraint(
            "art IN ('passwort', 'wiederherstellung')", name=op.f("ck_schluessel_umschlag_art")
        ),
        sa.CheckConstraint(
            "octet_length(salz) = 16", name=op.f("ck_schluessel_umschlag_salz_laenge")
        ),
        sa.CheckConstraint(
            "octet_length(umschlag) = 60", name=op.f("ck_schluessel_umschlag_umschlag_laenge")
        ),
        sa.CheckConstraint(
            "kdf_speicher >= 8 * kdf_parallel AND kdf_durchlaeufe >= 1 AND kdf_parallel >= 1",
            name=op.f("ck_schluessel_umschlag_kdf_parameter"),
        ),
        sa.CheckConstraint(
            "art = 'wiederherstellung' OR bestaetigt_am IS NULL",
            name=op.f("ck_schluessel_umschlag_bestaetigt_nur_wiederherstellung"),
        ),
    )

    # Sitzungen ohne DEK enden; danach ist die Spalte Pflicht.
    op.execute("DELETE FROM public.sitzung")
    op.add_column("sitzung", sa.Column("dek", sa.LargeBinary(), nullable=False))
    op.create_check_constraint(op.f("ck_sitzung_dek_laenge"), "sitzung", "octet_length(dek) = 60")

    op.execute(f"GRANT SELECT, INSERT ON public.schluessel_umschlag TO {APP}")
    op.execute(
        "GRANT UPDATE (salz, kdf_speicher, kdf_durchlaeufe, kdf_parallel, umschlag,"
        f" umschlossen_am, bestaetigt_am) ON public.schluessel_umschlag TO {APP}"
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.schluessel_umschlag IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.schluessel_umschlag) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0007 würde Schlüssel löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_sitzung_dek_laenge"), "sitzung", type_="check")
    op.drop_column("sitzung", "dek")
    op.drop_table("schluessel_umschlag")
