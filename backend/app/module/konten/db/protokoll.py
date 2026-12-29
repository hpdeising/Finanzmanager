# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-68).

Das Audit-Log nennt nur Namen geänderter Felder, nie Werte.
"""

from app.kern.audit import REGISTER, Protokolliert

REGISTER.melde_an(Protokolliert("bankkonto"))
REGISTER.melde_an(Protokolliert("konto_merkmal"))
REGISTER.melde_an(Protokolliert("fonds_zeile"))
REGISTER.melde_an(Protokolliert("gegenseite"))
REGISTER.melde_an(Protokolliert("gegenseite_vorher", entitaet="umsatz_id"))
REGISTER.melde_an(Protokolliert("eigener_name"))
REGISTER.melde_an(Protokolliert("umsatz_import"))
REGISTER.melde_an(Protokolliert("umsatz"))
REGISTER.melde_an(Protokolliert("kategorie"))
REGISTER.melde_an(Protokolliert("umsatz_kategorie", entitaet="umsatz_id"))
REGISTER.melde_an(Protokolliert("kategorie_regel"))
REGISTER.melde_an(Protokolliert("budget"))
REGISTER.melde_an(Protokolliert("umsatz_verknuepfung", entitaet="umsatz_id"))
REGISTER.melde_an(Protokolliert("umbuchung", entitaet="abgang_id"))
