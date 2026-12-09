# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte als irrtümlich angelegt schließen.

Revision: 0013
Vorgänger: 0012

Umsetzung von Fachkonzept Kap. 6 und E-46 (Entscheidung vom 08.12.2026) für Meilenstein M8.

Eine Akte mit Buchungen, die es nie hätte geben sollen, wird geschlossen: Alle ihre Buchungen
werden storniert, dann wird das Ereignis ``akte_irrtuemlich`` erfasst. Danach nimmt die Akte
nichts mehr an. Das erzwingt die Datenbank, auch am Programm vorbei:

- ``akte_irrtuemlich`` lässt sich nur erfassen, wenn keine Buchung auf einem Konto der Akte
  mehr offen ist (Regel ``akte_irrtuemlich_offene_buchungen``). Offen ist eine Buchung, die
  kein Storno ist und kein Storno hat.
- Danach lehnen Trigger jedes Einfügen, Ändern und Löschen von Ereignissen, Bestandteilen
  und Zinsregeln der Akte ab (Regel ``akte_irrtuemlich_gesperrt``), das Ereignis
  ``akte_irrtuemlich`` eingeschlossen. Zahlungen und Import-Zuordnungen entstehen immer mit
  einem Ereignis und scheitern daran mit.
- Jeder dieser Trigger sperrt die Zeile der Akte bis zum Ende der Transaktion. Schreiben zwei
  Transaktionen gleichzeitig an einer Akte, wartet die zweite und sieht danach, was die erste
  festgeschrieben hat.
- Dokumente und Belege bleiben les- und löschbar (P-10, E-45).

Die Trigger feuern immer, auch bei session_replication_role = replica. Rechte der
Laufzeitrolle ändern sich nicht (E-19).

Rückweg: Er nimmt Trigger und Funktionen zurück.
"""

from alembic import op

revision: str = "0013"
down_revision: str | tuple[str, ...] | None = "0012"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

IRRTUEMLICH = """
CREATE FUNCTION public.verbindlichkeiten_akte_irrtuemlich(p_akte uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.ereignis
         WHERE akte_id = p_akte AND typ = 'akte_irrtuemlich'
    )
$$
"""

SPERRE = """
CREATE FUNCTION public.verbindlichkeiten_akte_irrtuemlich_sperre(p_akte uuid, p_tabelle text)
RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    -- Schreibende Transaktionen einer Akte nacheinander: Wer schließt, sieht jede Buchung,
    -- die eine andere Transaktion vorher festgeschrieben hat, und umgekehrt.
    PERFORM 1 FROM public.akte WHERE id = p_akte FOR NO KEY UPDATE;
    IF public.verbindlichkeiten_akte_irrtuemlich(p_akte) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Die Akte ist als irrtümlich angelegt geschlossen und nimmt nichts mehr an'
                ' (Fachkonzept E-46).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'akte_irrtuemlich_gesperrt', TABLE = p_tabelle;
    END IF;
END
$$
"""

EREIGNIS = """
CREATE FUNCTION public.verbindlichkeiten_ereignis_akte_irrtuemlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(OLD.akte_id, 'ereignis');
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(NEW.akte_id, 'ereignis');
        IF NEW.typ = 'akte_irrtuemlich' AND EXISTS (
            SELECT 1
              FROM public.akte_konto AS ak
              JOIN public.posting AS p ON p.konto_id = ak.konto_id
              JOIN public.buchung AS b ON b.id = p.buchung_id
             WHERE ak.akte_id = NEW.akte_id
               AND b.storno_von IS NULL
               AND NOT EXISTS (SELECT 1 FROM public.buchung AS s WHERE s.storno_von = b.id)
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'Als irrtümlich angelegt wird eine Akte erst geschlossen, wenn alle'
                    ' ihre Buchungen storniert sind (Fachkonzept E-46).',
                ERRCODE = 'restrict_violation',
                CONSTRAINT = 'akte_irrtuemlich_offene_buchungen', TABLE = 'ereignis';
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END
$$
"""

BESTANDTEIL = """
CREATE FUNCTION public.verbindlichkeiten_bestandteil_akte_irrtuemlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(OLD.akte_id, 'bestandteil');
    END IF;
    PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(NEW.akte_id, 'bestandteil');
    RETURN NEW;
END
$$
"""

ZINSREGEL = """
CREATE FUNCTION public.verbindlichkeiten_zinsregel_akte_irrtuemlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_akte uuid;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        SELECT akte_id INTO v_akte FROM public.bestandteil WHERE id = OLD.bestandteil_id;
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(v_akte, 'zinsregel');
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        SELECT akte_id INTO v_akte FROM public.bestandteil WHERE id = NEW.bestandteil_id;
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(v_akte, 'zinsregel');
        RETURN NEW;
    END IF;
    RETURN OLD;
END
$$
"""

TRIGGER = {
    "ereignis": ("INSERT OR UPDATE OR DELETE", "verbindlichkeiten_ereignis_akte_irrtuemlich"),
    "bestandteil": ("INSERT OR UPDATE", "verbindlichkeiten_bestandteil_akte_irrtuemlich"),
    "zinsregel": ("INSERT OR UPDATE OR DELETE", "verbindlichkeiten_zinsregel_akte_irrtuemlich"),
}


def upgrade() -> None:
    for funktion in (IRRTUEMLICH, SPERRE, EREIGNIS, BESTANDTEIL, ZINSREGEL):
        op.execute(funktion)
    for tabelle, (ereignisse, funktion) in TRIGGER.items():
        name = f"{tabelle}_akte_irrtuemlich"
        op.execute(
            f"CREATE TRIGGER {name} BEFORE {ereignisse} ON public.{tabelle}"
            f" FOR EACH ROW EXECUTE FUNCTION public.{funktion}()"
        )
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER {name}")


def downgrade() -> None:
    for tabelle, (_, funktion) in TRIGGER.items():
        op.execute(f"DROP TRIGGER {tabelle}_akte_irrtuemlich ON public.{tabelle}")
        op.execute(f"DROP FUNCTION public.{funktion}()")
    op.execute("DROP FUNCTION public.verbindlichkeiten_akte_irrtuemlich_sperre(uuid, text)")
    op.execute("DROP FUNCTION public.verbindlichkeiten_akte_irrtuemlich(uuid)")
