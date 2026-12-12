# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sperre der Anmeldung je Gerät.

Revision: 0017
Vorgänger: 0016

Umsetzung von Fachkonzept Kap. 11.1 (Sperre, Entscheidung vom 11.12.2026) und E-19.

Bisher sperrten 5 Fehlversuche den Benutzer für alle Geräte. Jetzt wird je Benutzer und
Gerät gezählt. Als Gerät gilt die Adresse des Aufrufers, IPv6 zusammengefasst je /64;
gespeichert wird nur ein HMAC der Adresse.

- geraetesperre: Fehlversuche in Folge und Sperre eines Benutzers auf einem Gerät. ``geraet``
  ist der HMAC-SHA-256 (64 Hexziffern) oder ``lokal`` für den Rechner der Installation.
- fehlversuch: Zeitpunkte der Fehlversuche je Benutzer, für die Sperre des Heimnetzes (mehr
  als 50 in 15 Minuten). Ältere als 15 Minuten löscht die Anwendung.
- benutzer: ``fehlversuche`` und ``gesperrt_bis`` entfallen. Neu ist
  ``heimnetz_gesperrt_bis``: Bis dahin sind alle Geräte im Heimnetz gesperrt. Eine laufende
  Sperre aus der Zeit davor endet mit dem Update.

Rechte der Laufzeitrolle (E-19): Sperren je Gerät lesen, anlegen, in Zähler und Sperre ändern
und löschen; Fehlversuche lesen, anlegen und löschen; am Benutzer nur noch Passwort-Hash und
die Sperre des Heimnetzes ändern.

Rückweg: Er löscht die beiden Tabellen und stellt die Spalten am Benutzer ohne Sperre wieder her.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | tuple[str, ...] | None = "0016"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.drop_column("benutzer", "fehlversuche")
    op.drop_column("benutzer", "gesperrt_bis")
    op.add_column(
        "benutzer", sa.Column("heimnetz_gesperrt_bis", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(f"GRANT UPDATE (heimnetz_gesperrt_bis) ON public.benutzer TO {APP}")

    op.create_table(
        "geraetesperre",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("geraet", sa.Text(), nullable=False),
        sa.Column("fehlversuche", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("gesperrt_bis", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("benutzer_id", "geraet", name=op.f("pk_geraetesperre")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_geraetesperre_benutzer_id_benutzer")
        ),
        sa.CheckConstraint(
            "geraet ~ '^([0-9a-f]{64}|lokal)$'", name=op.f("ck_geraetesperre_geraet_format")
        ),
        sa.CheckConstraint(
            "fehlversuche >= 0", name=op.f("ck_geraetesperre_fehlversuche_nicht_negativ")
        ),
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.geraetesperre TO {APP}")
    op.execute(f"GRANT UPDATE (fehlversuche, gesperrt_bis) ON public.geraetesperre TO {APP}")

    op.create_table(
        "fehlversuch",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("zeitpunkt", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fehlversuch")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_fehlversuch_benutzer_id_benutzer")
        ),
    )
    op.create_index(
        "ix_fehlversuch_benutzer_id_zeitpunkt", "fehlversuch", ["benutzer_id", "zeitpunkt"]
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.fehlversuch TO {APP}")


def downgrade() -> None:
    op.drop_table("fehlversuch")
    op.drop_table("geraetesperre")
    op.drop_column("benutzer", "heimnetz_gesperrt_bis")
    op.add_column(
        "benutzer",
        sa.Column("fehlversuche", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("benutzer", sa.Column("gesperrt_bis", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_benutzer_fehlversuche_nicht_negativ"), "benutzer", "fehlversuche >= 0"
    )
    op.execute(f"GRANT UPDATE (fehlversuche, gesperrt_bis) ON public.benutzer TO {APP}")
