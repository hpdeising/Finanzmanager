# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1; E-55, E-61).

Der Stand steht unter seiner eigenen ID. Das Audit-Log nennt nur die Namen geänderter Felder,
nie Werte; die Notiz steht dort also weder im Klartext noch als Chiffrat (E-62).
"""

from app.kern.audit import REGISTER, Protokolliert

REGISTER.melde_an(Protokolliert("liquiditaetsstand"))
