# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-61, E-69).

Der Stand steht unter seiner eigenen ID. Das Audit-Log nennt nur die Namen geänderter Felder,
nie Werte; Notiz und Bezeichnung stehen dort also weder im Klartext noch als Chiffrat (E-62).
"""

from app.kern.audit import REGISTER, Protokolliert

REGISTER.melde_an(Protokolliert("liquiditaetsstand"))
REGISTER.melde_an(Protokolliert("liquiditaet_posten"))
REGISTER.melde_an(Protokolliert("liquiditaet_einstellung", entitaet="eigentuemer_id"))
