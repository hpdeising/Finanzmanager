# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alembic-Umgebung.

Migrationen laufen mit der Eigentümerrolle (Fachkonzept 11.1, E-19). Die Adresse kommt aus
``FINANZMANAGER_MIGRATION_DATABASE_URL`` oder, in Tests, als offene Verbindung über
``config.attributes["connection"]``; eine übergebene Verbindung hat Vorrang. Offline-
Migrationen (``--sql``) sind nicht vorgesehen.
"""

import os

from alembic import context
from sqlalchemy import Connection

from app.kern.audit import AuditEintrag
from app.kern.db import Basis, erzeuge_engine
from app.kern.db.bootstrap import MIGRATION_URL_VARIABLE
from app.kern.dokumente import Absender, Dokument
from app.kern.haushalt import Haushalt
from app.kern.import_.modelle import CsvProfilZeile, ImportLauf, ImportZeile, ImportZeileBuchung
from app.kern.ledger import Buchung, Konto, Posting
from app.kern.sicherheit.modelle import (
    Benutzer,
    Benutzerschluessel,
    DekUmschlag,
    Einladung,
    Fehlversuch,
    GeraeteSperre,
    SchluesselUmschlag,
    Schluesselwechsel,
    Sitzung,
)
from app.kern.sicherung.modelle import (
    Sicherungsauftrag,
    Sicherungsschluessel,
    SicherungsstandZeile,
)
from app.kern.wechselkurse import (
    EigenerWechselkurs,
    WechselkursStandZeile,
    WechselkursZeile,
    WechselkursZustimmung,
)
from app.module.depot.db import (
    DepotVorgang,
    DepotZeile,
    KursZeile,
    SparplanZeile,
    WertpapierZeile,
)
from app.module.forderungen.db import (
    ForderungBestandteil,
    ForderungDokument,
    ForderungEreignis,
    ForderungKonto,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    ForderungZinsregel,
    Schuldner,
)
from app.module.konten.db import (
    Bankkonto,
    Budget,
    Kategorie,
    Kategorieregel,
    Umbuchung,
    Umsatzimport,
    UmsatzKategorie,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.liquiditaet.db import (
    Liquiditaetseinstellung,
    Liquiditaetsposten,
    Liquiditaetsstand,
)
from app.module.verbindlichkeiten.db import (
    Akte,
    AkteDokument,
    AkteFreigabe,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisBeleg,
    EreignisZeile,
    Glaeubiger,
    ZinsregelZeile,
)

# Der Import registriert die Tabellen in Basis.metadata; der Vergleich von Modellen und
# Migration (tests/migrations) braucht sie.
MODELLE = (
    Haushalt,
    AuditEintrag,
    Konto,
    Buchung,
    Posting,
    Benutzer,
    Sitzung,
    GeraeteSperre,
    Fehlversuch,
    SchluesselUmschlag,
    Benutzerschluessel,
    DekUmschlag,
    Einladung,
    Schluesselwechsel,
    CsvProfilZeile,
    ImportLauf,
    ImportZeile,
    ImportZeileBuchung,
    Dokument,
    Sicherungsauftrag,
    Sicherungsschluessel,
    SicherungsstandZeile,
    WechselkursZeile,
    WechselkursStandZeile,
    WechselkursZustimmung,
    EigenerWechselkurs,
    Glaeubiger,
    Akte,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    ZinsregelZeile,
    EreignisZeile,
    AkteDokument,
    EreignisBeleg,
    Absender,
    AkteFreigabe,
    Liquiditaetseinstellung,
    Liquiditaetsposten,
    Liquiditaetsstand,
    Bankkonto,
    Umsatzimport,
    UmsatzZeile,
    Kategorie,
    UmsatzKategorie,
    Kategorieregel,
    Budget,
    UmsatzVerknuepfung,
    Umbuchung,
    Schuldner,
    ForderungZeile,
    ForderungKonto,
    ForderungBestandteil,
    ForderungZinsregel,
    ForderungTitel,
    ForderungEreignis,
    ForderungDokument,
    ForderungWiedervorlage,
    DepotZeile,
    WertpapierZeile,
    DepotVorgang,
    KursZeile,
    SparplanZeile,
)


def _migriere(verbindung: Connection) -> None:
    context.configure(connection=verbindung, target_metadata=Basis.metadata)
    with context.begin_transaction():
        context.run_migrations()


def _starte() -> None:
    if context.is_offline_mode():
        msg = "Offline-Migrationen (--sql) sind nicht vorgesehen."
        raise RuntimeError(msg)
    uebergeben = context.config.attributes.get("connection")
    if isinstance(uebergeben, Connection):
        _migriere(uebergeben)
        return
    url = os.environ.get(MIGRATION_URL_VARIABLE)
    if not url:
        msg = f"Umgebungsvariable {MIGRATION_URL_VARIABLE} ist nicht gesetzt."
        raise RuntimeError(msg)
    engine = erzeuge_engine(url)
    try:
        with engine.begin() as verbindung:
            _migriere(verbindung)
    finally:
        engine.dispose()


_starte()
