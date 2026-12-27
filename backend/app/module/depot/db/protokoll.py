# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-71).

Es nennt nur Namen von Feldern, nie Werte. Kurse, Kennungen und Kürzel stehen unter ihrem
Wertpapier, der Kursabruf unter der Person (E-73, E-74). Tag und Ergebnis eines Abrufs sind kein
eigener Eintrag. Noch nicht umgerechnete Kurse und die öffentlichen Wechselkurse stehen nicht
darin (E-75).
"""

from app.kern.audit import REGISTER, Protokolliert

for _eintrag in (
    Protokolliert("depot"),
    Protokolliert("wertpapier"),
    Protokolliert("depot_vorgang"),
    Protokolliert("kurs", entitaet="wertpapier_id"),
    Protokolliert("sparplan"),
    Protokolliert(
        "kursquelle",
        entitaet="benutzer_id",
        ohne=frozenset({"geaendert_am", "abruf_tag", "abruf_am", "abruf_ergebnis", "abruf_offen"}),
    ),
    Protokolliert("kurs_kennung", entitaet="wertpapier_id"),
    Protokolliert("auszug_kuerzel", entitaet="wertpapier_id"),
):
    REGISTER.melde_an(_eintrag)
