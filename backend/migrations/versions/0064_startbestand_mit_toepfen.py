# SPDX-License-Identifier: AGPL-3.0-or-later
"""Startbestand der Liquidität: Ein Konto mit Töpfen zählt ganz (M9g).

Revision: 0064
Vorgänger: 0063

Umsetzung von Fachkonzept Kap. 4.5 und 5.6 und E-78, ergänzt am 30.12.2026.

Bisher stand die Kennung eines Kontos mit Töpfen in ``liquiditaet_einstellung.geldbestaende`` nur
für „noch nicht zugeordnet“. Jetzt steht sie für den ganzen Kontostand, und „noch nicht
zugeordnet“ hat eine eigene. Jede Auswahl wird so umgestellt, dass der Startbestand gleich bleibt:

- Konto und alle offenen Töpfe gewählt: nur noch das Konto.
- Konto gewählt, aber nicht alle offenen Töpfe: „noch nicht zugeordnet“ und die gewählten Töpfe.
  Dasselbe gilt, wenn in einem geschlossenen Topf Geld liegt, denn das zählte bisher nicht mit.
- Nur Töpfe gewählt: keine Änderung.

Rückweg: Aus dem Konto werden wieder das Konto und alle offenen Töpfe, aus „noch nicht zugeordnet“
das Konto. Geld in einem geschlossenen Topf zählt danach wie früher nicht mit.
"""

from collections import defaultdict
from collections.abc import Callable

import sqlalchemy as sa
from alembic import op

revision: str = "0064"
down_revision: str | tuple[str, ...] | None = "0063"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

QUELLE = "konten.konto:"
REST = ":rest"

type Toepfe = dict[str, tuple[set[str], set[str], bool]]
"""Je Konto: alle Töpfe, davon die offenen, und ob in einem geschlossenen Geld liegt."""


def _toepfe() -> Toepfe:
    alle: dict[str, set[str]] = defaultdict(set)
    offene: dict[str, set[str]] = defaultdict(set)
    geld: dict[str, bool] = defaultdict(bool)
    for konto, topf, offen, stand in op.get_bind().execute(
        sa.text(
            "SELECT t.hauptkonto_id, t.id, t.geschlossen_am IS NULL,"
            " (SELECT coalesce(sum(p.betrag), 0) FROM public.posting AS p"
            " JOIN public.buchung AS b ON b.id = p.buchung_id WHERE p.konto_id = t.konto_id"
            " AND b.buchungsdatum <= (now() AT TIME ZONE 'Europe/Berlin')::date)"
            " FROM public.bankkonto AS t WHERE t.topf"
        )
    ):
        kennung = f"{QUELLE}{konto}"
        alle[kennung].add(f"{QUELLE}{topf}")
        if offen:
            offene[kennung].add(f"{QUELLE}{topf}")
        elif stand:
            geld[kennung] = True
    return {k: (alle[k], offene[k], geld[k]) for k in alle}


def _stelle_um(neu: Callable[[set[str], Toepfe], set[str]]) -> None:
    verbindung = op.get_bind()
    toepfe = _toepfe()
    for person, geldbestaende in verbindung.execute(
        sa.text(
            "SELECT eigentuemer_id, geldbestaende FROM public.liquiditaet_einstellung FOR UPDATE"
        )
    ).all():
        auswahl = neu(set(geldbestaende), toepfe)
        if auswahl != set(geldbestaende):
            verbindung.execute(
                sa.text(
                    "UPDATE public.liquiditaet_einstellung"
                    " SET geldbestaende = CAST(:auswahl AS text[]) WHERE eigentuemer_id = :person"
                ),
                {"auswahl": sorted(auswahl), "person": person},
            )
    # Aufgeschobene Prüfungen gleich erledigen, sonst ließe sich die Tabelle in derselben
    # Transaktion nicht mehr ändern, auch nicht von späteren Migrationen.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute("SET CONSTRAINTS ALL DEFERRED")


def _hin(auswahl: set[str], toepfe: Toepfe) -> set[str]:
    for konto in auswahl & toepfe.keys():
        alle, offene, geld_in_geschlossenen = toepfe[konto]
        if offene <= auswahl and not geld_in_geschlossenen:
            auswahl = auswahl - alle
        else:
            auswahl = auswahl - {konto} | {konto + REST}
    return auswahl


def _zurueck(auswahl: set[str], toepfe: Toepfe) -> set[str]:
    for konto in auswahl & toepfe.keys():
        auswahl = auswahl | toepfe[konto][1]
    return {k.removesuffix(REST) for k in auswahl}


def upgrade() -> None:
    _stelle_um(_hin)


def downgrade() -> None:
    _stelle_um(_zurueck)
