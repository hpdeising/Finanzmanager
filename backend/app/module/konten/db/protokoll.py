# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-68).

Das Audit-Log nennt nur Namen geänderter Felder, nie Werte.
"""

from app.kern.audit import REGISTER, Protokolliert

REGISTER.melde_an(Protokolliert("bankkonto"))
REGISTER.melde_an(Protokolliert("umsatz_import"))
REGISTER.melde_an(Protokolliert("umsatz"))
