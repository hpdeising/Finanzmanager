# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse in fremder Währung im Depot (M9j).

Revision: 0054
Vorgänger: 0053

Umsetzung von Fachkonzept Kap. 4.5, 5.7 und 11.1 und E-75.

- kurs: Kurs und Währung laut Quelle, Referenzkurs der EZB und dessen Tag, vorläufige Umrechnung.
  Die Angaben gehören immer zum Kurs der Quelle, auch wenn ein anderer Vorrang hat.
- kurs_kennung: Währung beim Zuordnen. Vorhandene Kennungen stehen in Euro, weil sich bisher keine
  andere speichern ließ. Bei einer eigenen Adresse darf die Kennung fehlen, wenn die ISIN genügt.
- kursquelle: Zeitpunkt der Zustimmung zu den Wechselkursen; leer bei allen vorhandenen.
- kurs_offen: geholte Kurse, die noch nicht umgerechnet sind.
- wechselkurs, wechselkurs_stand: Referenzkurse der EZB, gemeinsam für die Installation.

Rechte der Laufzeitrolle (E-19): Wechselkurse legt sie nur an. Wertpapier und Tag eines offenen
Kurses ändern sich nie.

Audit-Log (E-55): Die neuen Tabellen stehen nicht darin. Wechselkurse sind öffentlich, und offene
Kurse stehen dort, sobald sie umgerechnet sind.

Rückweg: Er bricht ab, solange es Kennungen in fremder Währung oder ohne Text, umgerechnete oder
offene Kurse gibt. Wechselkurse und Zustimmungen gehen verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | tuple[str, ...] | None = "0053"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
QUELLENKURS = sa.Numeric(40, 20)


def _regel(tabelle: str, name: str, ausdruck: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(ausdruck, name=op.f(f"ck_{tabelle}_{name}"))


def upgrade() -> None:
    op.add_column("kursquelle", sa.Column("ezb_seit", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "kurs_kennung",
        sa.Column("waehrung", sa.Text(), server_default=sa.text("'EUR'"), nullable=False),
    )
    op.alter_column("kurs_kennung", "waehrung", server_default=None)
    op.alter_column("kurs_kennung", "kennung", nullable=True)
    op.create_check_constraint(
        op.f("ck_kurs_kennung_waehrung"), "kurs_kennung", "waehrung ~ '^[A-Z]{3}$'"
    )
    op.create_check_constraint(
        op.f("ck_kurs_kennung_kennung"), "kurs_kennung", "kennung IS NOT NULL OR quelle = 'eigene'"
    )
    op.add_column("kurs", sa.Column("quelle_kurs", QUELLENKURS, nullable=True))
    op.add_column("kurs", sa.Column("quelle_waehrung", sa.Text(), nullable=True))
    op.add_column("kurs", sa.Column("referenzkurs", sa.Numeric(19, 8), nullable=True))
    op.add_column("kurs", sa.Column("referenz_tag", sa.Date(), nullable=True))
    op.add_column(
        "kurs",
        sa.Column("umrechnung_vorlaeufig", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_kurs_umrechnung"),
        "kurs",
        "num_nulls(quelle_kurs, quelle_waehrung, referenzkurs, referenz_tag) IN (0, 4)"
        " AND (quelle_kurs IS NULL OR abgerufen IS NOT NULL"
        " OR herkunft IS NOT DISTINCT FROM 'quelle')"
        " AND (quelle_kurs IS NOT NULL OR NOT umrechnung_vorlaeufig)",
    )
    op.create_check_constraint(
        op.f("ck_kurs_umrechnung_werte"),
        "kurs",
        "quelle_kurs > 0 AND referenzkurs > 0"
        " AND quelle_waehrung ~ '^[A-Z]{3}$' AND quelle_waehrung <> 'EUR'"
        " AND referenz_tag BETWEEN tag - 7 AND tag",
    )
    op.create_table(
        "kurs_offen",
        sa.Column("wertpapier_id", sa.Uuid(), nullable=False),
        sa.Column("tag", sa.Date(), nullable=False),
        sa.Column("kurs", QUELLENKURS, nullable=False),
        sa.Column("waehrung", sa.Text(), nullable=False),
        sa.Column("vorlaeufig", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("wertpapier_id", "tag", name=op.f("pk_kurs_offen")),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"],
            ["wertpapier.id"],
            name=op.f("fk_kurs_offen_wertpapier_id_wertpapier"),
            ondelete="CASCADE",
        ),
        _regel("kurs_offen", "kurs", "kurs > 0"),
        _regel("kurs_offen", "waehrung", "waehrung ~ '^[A-Z]{3}$' AND waehrung <> 'EUR'"),
    )
    op.create_table(
        "wechselkurs",
        sa.Column("tag", sa.Date(), nullable=False),
        sa.Column("waehrung", sa.Text(), nullable=False),
        sa.Column("kurs", sa.Numeric(19, 8), nullable=False),
        sa.PrimaryKeyConstraint("tag", "waehrung", name=op.f("pk_wechselkurs")),
        _regel("wechselkurs", "kurs", "kurs > 0"),
        _regel("wechselkurs", "waehrung", "waehrung ~ '^[A-Z]{3}$' AND waehrung <> 'EUR'"),
    )
    op.create_table(
        "wechselkurs_stand",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("von", sa.Date(), nullable=True),
        sa.Column("bis", sa.Date(), nullable=True),
        sa.Column("versuch_tag", sa.Date(), nullable=True),
        sa.Column("geladen_tag", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wechselkurs_stand")),
        _regel("wechselkurs_stand", "id", "id = 1"),
        _regel(
            "wechselkurs_stand",
            "zeitraum",
            "num_nulls(von, bis, geladen_tag) IN (0, 3) AND (von IS NULL OR von <= bis)",
        ),
    )
    op.execute(f"GRANT UPDATE (ezb_seit) ON public.kursquelle TO {APP}")
    op.execute(f"GRANT UPDATE (waehrung) ON public.kurs_kennung TO {APP}")
    op.execute(
        "GRANT UPDATE (quelle_kurs, quelle_waehrung, referenzkurs, referenz_tag,"
        f" umrechnung_vorlaeufig) ON public.kurs TO {APP}"
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.kurs_offen TO {APP}")
    op.execute(f"GRANT UPDATE (kurs, waehrung, vorlaeufig) ON public.kurs_offen TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON public.wechselkurs TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON public.wechselkurs_stand TO {APP}")
    op.execute(
        f"GRANT UPDATE (von, bis, versuch_tag, geladen_tag) ON public.wechselkurs_stand TO {APP}"
    )


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.kurs, public.kurs_kennung, public.kurs_offen IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.kurs_offen)"
        " OR EXISTS (SELECT 1 FROM public.kurs WHERE quelle_kurs IS NOT NULL)"
        " OR EXISTS (SELECT 1 FROM public.kurs_kennung"
        " WHERE waehrung <> 'EUR' OR kennung IS NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0054 würde Kurse oder Kennungen in fremder Währung verfälschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("wechselkurs_stand")
    op.drop_table("wechselkurs")
    op.drop_table("kurs_offen")
    op.drop_constraint(op.f("ck_kurs_umrechnung_werte"), "kurs")
    op.drop_constraint(op.f("ck_kurs_umrechnung"), "kurs")
    for spalte in (
        "umrechnung_vorlaeufig",
        "referenz_tag",
        "referenzkurs",
        "quelle_waehrung",
        "quelle_kurs",
    ):
        op.drop_column("kurs", spalte)
    op.drop_constraint(op.f("ck_kurs_kennung_kennung"), "kurs_kennung")
    op.drop_constraint(op.f("ck_kurs_kennung_waehrung"), "kurs_kennung")
    op.alter_column("kurs_kennung", "kennung", nullable=False)
    op.drop_column("kurs_kennung", "waehrung")
    op.drop_column("kursquelle", "ezb_seit")
