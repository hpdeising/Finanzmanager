# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einrichtung des Chats in der Akte (M9d).

Revision: 0040
Vorgänger: 0039

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 („Chat in der Akte (M9d, E-66)“).

- chat_einrichtung: je Benutzer höchstens eine Zeile, nur solange der Chat eingeschaltet ist.
  Anbieter, Adresse (nur bei ``anderer``), API-Schlüssel (verschlüsselt mit dem DEK, E-62; leer
  nur bei ``anderer``), Schlüsselversion, Modell und Denkaufwand (leer, bis die Person wählt),
  Höchstlänge einer Antwort laut Modellliste, angelegt am, geändert am.

Rechte der Laufzeitrolle (E-19): lesen, anlegen, löschen; ändern alles außer Benutzer und
„angelegt am“. Den Schlüssel ändert auch der Schlüsselwechsel (E-52).

Audit-Log (E-55): Einrichten, Ändern und Entfernen unter dem Benutzer, mit den Namen der Felder,
nie mit Werten; Zugang ``anmeldung``.

Rückweg: Er bricht ab, solange es eine Einrichtung gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | tuple[str, ...] | None = "0039"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ANBIETER = "'anthropic', 'google', 'mistral', 'openai', 'anderer'"
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM; Höchstlänge des Schlüssels in Byte.
UEBERHANG = 28
SCHLUESSEL = 4000
REGELN = {
    "anbieter": f"anbieter IN ({ANBIETER})",
    "adresse": "(anbieter = 'anderer') = (adresse IS NOT NULL)",
    "adresse_laenge": "char_length(adresse) BETWEEN 1 AND 500",
    "schluessel": "anbieter = 'anderer' OR schluessel IS NOT NULL",
    "schluessel_laenge": (
        f"octet_length(schluessel) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + SCHLUESSEL}"
    ),
    "schluesselversion": "schluesselversion >= 1",
    "modell_laenge": "char_length(modell) BETWEEN 1 AND 200",
    "denkaufwand_laenge": "char_length(denkaufwand) BETWEEN 1 AND 50",
    "nur_mit_modell": (
        "modell IS NOT NULL OR (denkaufwand IS NULL AND antwort_hoechstens IS NULL)"
    ),
    "antwort_hoechstens": "antwort_hoechstens >= 1",
}


def _zeitpunkt(name: str) -> sa.Column[object]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "chat_einrichtung",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("anbieter", sa.Text(), nullable=False),
        sa.Column("adresse", sa.Text(), nullable=True),
        sa.Column("schluessel", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("modell", sa.Text(), nullable=True),
        sa.Column("denkaufwand", sa.Text(), nullable=True),
        sa.Column("antwort_hoechstens", sa.Integer(), nullable=True),
        _zeitpunkt("angelegt_am"),
        _zeitpunkt("geaendert_am"),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_chat_einrichtung")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_chat_einrichtung_benutzer_id_benutzer")
        ),
        *(
            sa.CheckConstraint(ausdruck, name=op.f(f"ck_chat_einrichtung_{name}"))
            for name, ausdruck in REGELN.items()
        ),
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.chat_einrichtung TO {APP}")
    op.execute(
        "GRANT UPDATE (anbieter, adresse, schluessel, schluesselversion, modell, denkaufwand,"
        f" antwort_hoechstens, geaendert_am) ON public.chat_einrichtung TO {APP}"
    )
    # Audit-Log (Migration 0019): die Einrichtung unter ihrem Benutzer.
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.chat_einrichtung DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('benutzer_id', 'geaendert_am')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.chat_einrichtung ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.chat_einrichtung IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.chat_einrichtung) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0040 würde Einrichtungen des Chats löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("chat_einrichtung")
