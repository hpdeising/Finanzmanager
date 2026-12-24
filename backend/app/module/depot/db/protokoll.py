# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-71).

Es nennt nur Namen von Feldern, nie Werte. Kurse stehen unter ihrem Wertpapier.
"""

from app.kern.audit import REGISTER, Protokolliert

for _eintrag in (
    Protokolliert("depot"),
    Protokolliert("wertpapier"),
    Protokolliert("depot_vorgang"),
    Protokolliert("kurs", entitaet="wertpapier_id"),
    Protokolliert("sparplan"),
):
    REGISTER.melde_an(_eintrag)
