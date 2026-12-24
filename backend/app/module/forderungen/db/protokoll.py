# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-70).

Was zu einer Forderung gehört, steht unter ihr; Bestandteile, Ereignisse und Wiedervorlagen
unter ihrer eigenen ID, Zinsregeln unter ihrem Bestandteil. Es nennt nur Namen von Feldern, nie
Werte.
"""

from app.kern.audit import REGISTER, Protokolliert

for _eintrag in (
    Protokolliert("schuldner"),
    Protokolliert("forderung"),
    Protokolliert("forderung_konto", entitaet="forderung_id"),
    Protokolliert("forderung_bestandteil"),
    Protokolliert("forderung_zinsregel", entitaet="bestandteil_id"),
    Protokolliert("forderung_titel", entitaet="forderung_id"),
    Protokolliert("forderung_ereignis"),
    Protokolliert("forderung_dokument", entitaet="forderung_id"),
    Protokolliert("forderung_wiedervorlage"),
):
    REGISTER.melde_an(_eintrag)
