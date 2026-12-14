# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine laufende Anfrage und das Entfernen eines Benutzers (Fachkonzept 11.1, E-52).

``pruefe_sitzung`` sperrt die Zeile der Sitzung bis zum Ende der Anfrage. Das Entfernen
löscht die Sitzungen der anderen und wartet deshalb, bis die Anfrage fertig ist; die
Schlüsselversion, die sie am Anfang geprüft hat, gilt so für die ganze Anfrage. Die Daten
sind erfunden; der Test braucht eine eigene Datenbank, weil zwei Verbindungen festschreiben.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import URL, delete, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit.handelnde import handle_als
from app.kern.db import erzeuge_engine
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import Sitzung, pruefe_sitzung, starte_sitzung
from app.kern.sicherheit.anmeldung import token_hash
from tests.datenbank import neue_testdatenbank, sqlstate

T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def test_entfernen_wartet_auf_laufende_anfrage(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        try:
            with Session(app) as vorbereitung:
                haushalt_id = lege_haushalt_an(
                    vorbereitung, betriebsart="einzel", bundesland="SH"
                ).id
                benutzer_id = vorbereitung.execute(
                    text(
                        "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
                        " VALUES (:h, 'person', '$argon2id$attrappe', true) RETURNING id"
                    ),
                    {"h": haushalt_id},
                ).scalar_one()
                handle_als(vorbereitung, benutzer_id)
                token = starte_sitzung(
                    vorbereitung,
                    benutzer_id=benutzer_id,
                    dek=bytes(32),
                    schluesselversion=1,
                    zeitpunkt=T0,
                ).token
                vorbereitung.commit()

            loesche = delete(Sitzung).where(Sitzung.token_hash == token_hash(token))
            with Session(app) as anfrage, Session(app) as entfernen:
                assert pruefe_sitzung(anfrage, token=token, zeitpunkt=T0) is not None
                entfernen.execute(text("SET LOCAL lock_timeout = '200ms'"))
                with pytest.raises(DBAPIError) as gewartet:
                    entfernen.execute(loesche)
                assert sqlstate(gewartet.value) == "55P03"
                entfernen.rollback()

                anfrage.commit()
                entfernen.execute(loesche)
                entfernen.commit()
                assert pruefe_sitzung(anfrage, token=token, zeitpunkt=T0) is None
        finally:
            app.dispose()
