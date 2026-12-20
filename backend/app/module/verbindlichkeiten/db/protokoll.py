# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls, die das Audit-Log protokolliert (Fachkonzept 4.5, 11.1, E-55).

Protokolliert werden Akten und alles, was zu ihnen gehört, Gläubiger, Vertreter, Freigaben,
der Absender und die Herkunftsschlüssel einer Übernahme (E-63). Bei Verknüpfungstabellen ist
die Entität die Seite, zu der die Verknüpfung gehört: die Akte, auch beim Aktenzeichen; beim
Beleg das Ereignis; beim Dokument am Gläubiger der Gläubiger. Eine Wiedervorlage hängt an einer
Akte oder an einem Gläubiger und steht unter ihrer eigenen ID, ebenso ein Herkunftsschlüssel.
Eine Festschreibung steht unter ihrer Akte, jede ihrer Buchungen unter der Festschreibung.
Bei einem Vorschlag eines Sprachmodells protokolliert der Trigger nur Änderungen: Übernehmen,
Verwerfen und Schlüsselwechsel. Das Anlegen schreibt der MCP-Server mit Zugang
``sprachmodell`` (Kap. 11.1, M9c).
"""

from app.kern.audit import REGISTER, Protokolliert

for _eintrag in (
    Protokolliert("glaeubiger"),
    Protokolliert("akte"),
    Protokolliert("akte_konto", entitaet="akte_id"),
    Protokolliert("akte_teilungstag", entitaet="akte_id"),
    Protokolliert("akte_freigabe", entitaet="akte_id"),
    Protokolliert("akte_dokument", entitaet="akte_id"),
    Protokolliert("akte_aktenzeichen", entitaet="akte_id"),
    Protokolliert("titel", entitaet="akte_id"),
    Protokolliert("vertreter"),
    Protokolliert("bestandteil"),
    Protokolliert("zinsregel"),
    Protokolliert("ereignis"),
    Protokolliert("ereignis_beleg", entitaet="ereignis_id"),
    Protokolliert("glaeubiger_dokument", entitaet="glaeubiger_id"),
    Protokolliert("wiedervorlage"),
    Protokolliert("absender", entitaet="benutzer_id"),
    Protokolliert("herkunft"),
    Protokolliert("festschreibung", entitaet="akte_id"),
    Protokolliert("festschreibung_buchung", entitaet="festschreibung_id"),
    Protokolliert("vorschlag", aktionen=frozenset({"aendern"})),
):
    REGISTER.melde_an(_eintrag)
