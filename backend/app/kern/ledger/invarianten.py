# SPDX-License-Identifier: AGPL-3.0-or-later
"""Invarianten des Buchungskerns über den ganzen Bestand prüfen (Fachkonzept 4.4, E-44).

Beim Einfügen setzen Trigger diese Regeln durch (Migrationen 0001, 0002, 0056). Eine
Wiederherstellung spielt die Daten aber vor den Triggern ein (``pg_restore`` legt sie danach
an), also prüft der Prüflauf sie hier noch einmal mengenweise:

- jede Buchung hat mindestens zwei Postings auf mindestens zwei Konten, die Summe ist null,
  alle Konten gehören zum Haushalt der Buchung und haben dieselbe Währung (E-77);
- ein Storno negiert seine Buchung genau, die selbst kein Storno ist, im selben Haushalt,
  mit derselben Wertstellung, stornierbar, und sein Buchungsdatum liegt nicht davor (E-28);
- keine Buchung liegt in einem Zeitraum, der beim Erfassen schon gesperrt war (E-27).

Das Ergebnis nennt nur Regel und Buchungs-ID, keine Beträge oder Texte (CLAUDE.md, Logs).
"""

import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy import Connection, text

_PRUEFUNGEN: Final = {
    "buchung_postings_konten_summe": """
        SELECT b.id FROM public.buchung AS b
          LEFT JOIN public.posting AS p ON p.buchung_id = b.id
         GROUP BY b.id
        HAVING count(p.id) < 2 OR count(DISTINCT p.konto_id) < 2
            OR coalesce(sum(p.betrag), 0) <> 0
    """,
    "buchung_ein_haushalt": """
        SELECT DISTINCT b.id FROM public.buchung AS b
          JOIN public.posting AS p ON p.buchung_id = b.id
          JOIN public.konto AS k ON k.id = p.konto_id
         WHERE k.haushalt_id <> b.haushalt_id
    """,
    "buchung_eine_waehrung": """
        SELECT p.buchung_id FROM public.posting AS p
          JOIN public.konto AS k ON k.id = p.konto_id
         GROUP BY p.buchung_id
        HAVING count(DISTINCT k.waehrung) > 1
    """,
    "storno_original": """
        SELECT s.id FROM public.buchung AS s
          JOIN public.buchung AS o ON o.id = s.storno_von
         WHERE o.storno_von IS NOT NULL OR o.haushalt_id <> s.haushalt_id
            OR o.wertstellung <> s.wertstellung OR NOT o.stornierbar
            OR s.buchungsdatum < o.buchungsdatum
    """,
    "storno_spiegelbildlich": """
        SELECT s.id FROM public.buchung AS s
         WHERE s.storno_von IS NOT NULL AND EXISTS (
            (SELECT p.konto_id, p.betrag FROM public.posting AS p WHERE p.buchung_id = s.id
             EXCEPT ALL
             SELECT o.konto_id, -o.betrag FROM public.posting AS o
              WHERE o.buchung_id = s.storno_von)
            UNION ALL
            (SELECT o.konto_id, -o.betrag FROM public.posting AS o
              WHERE o.buchung_id = s.storno_von
             EXCEPT ALL
             SELECT p.konto_id, p.betrag FROM public.posting AS p WHERE p.buchung_id = s.id))
    """,
    # Gesperrt war, was eine Sperre aus einer früheren Transaktion abdeckte. Eine Sperre aus
    # derselben Transaktion (gleiches erfasst_am) kann nach dem Posting entstanden sein.
    "posting_konto_gesperrt": """
        SELECT DISTINCT b.id FROM public.buchung AS b
          JOIN public.posting AS p ON p.buchung_id = b.id
          JOIN public.konto_sperre AS s ON s.konto_id = p.konto_id
         WHERE s.erfasst_am < b.erfasst_am AND b.buchungsdatum <= s.gesperrt_bis
    """,
}


@dataclass(frozen=True, slots=True)
class Verstoss:
    regel: str
    buchung_id: uuid.UUID


def pruefe_invarianten(verbindung: Connection) -> list[Verstoss]:
    """Alle Verstöße im Bestand; leer, wenn alles stimmt."""
    verstoesse: list[Verstoss] = []
    for regel, sql in _PRUEFUNGEN.items():
        verstoesse.extend(
            Verstoss(regel=regel, buchung_id=buchung_id)
            for buchung_id in verbindung.execute(text(sql)).scalars()
        )
    return verstoesse
