# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beispielakte für den Testbetrieb: der konstruierte Fall GK-0001 mit erfundenen Daten.

Aufruf im Testbetrieb (README, „Ausprobieren“)::

    docker compose run --rm backend python -m app.module.verbindlichkeiten.beispiel

Bestandteile, Zinsregeln, Zahlungen und Aktenparameter sind die des Golden Files
``tests/golden/verbindlichkeiten/konstruiert/GK-0001.yaml``; ein Test hält beide gleich. Dazu
kommen ein erfundener Gläubiger und, weil der Fall auf einem Vollstreckungsbescheid beruht, die
Zustellung des Vollstreckungsbescheids mit einem erfundenen Datum; sie ändert die Berechnung
nicht. Der Befehl ist wiederholbar: Gibt es die Beispielakte schon, legt er keine zweite an.
"""

import sys
import uuid
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db import erzeuge_engine, sitzungsfabrik
from app.kern.sicherheit import Benutzer
from app.kern.web import installierter_haushalt
from app.module.verbindlichkeiten.akten import (
    erfasse_ereignis,
    erfasse_zahlung,
    lege_akte_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.db import Akte, AkteAktenzeichen, Glaeubiger
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Stelle,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zahlung,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
)

AKTENZEICHEN: Final = "GK-0001"
GLAEUBIGER: Final = "Beispiel Inkasso GmbH"
GLAEUBIGER_ANSCHRIFT: Final = "Musterstraße 1\n12345 Musterstadt"

PARAMETER: Final = Aktenparameter(
    anrechnung=Anrechnungsregel.BGB_367,
    tageszaehlung=Tageszaehlung.ACT_365,
    zinsbeginn=Zinsbeginn.GENANNTER_TAG,
    zahltag=Zahltag.ALTER_BETRAG,
    teilung=Teilung.KALENDER,
    teilungstage=frozenset(),
)
BESTANDTEILE: Final = (
    Bestandteil(
        "hauptforderung",
        Bestandteilart.HAUPTFORDERUNG,
        Decimal("2400.00"),
        (Zinsregel(Zinsregeltyp.GESETZLICH_288_1, ab=date(2024, 4, 16)),),
    ),
    Bestandteil(
        "kosten_vorgerichtlich",
        Bestandteilart.KOSTEN_VORGERICHTLICH,
        Decimal("159.40"),
        (Zinsregel(Zinsregeltyp.KEINE),),
    ),
)
ZAHLUNGEN: Final = (
    Zahlung(date(2024, 9, 20), Decimal("200.00")),
    Zahlung(date(2025, 3, 14), Decimal("800.00")),
)
EREIGNISSE: Final = (Ereignis(Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID, date(2024, 6, 3)),)


HAUSHALT_FEHLT: Final = (
    "Der Haushalt ist noch nicht eingerichtet. Erst die Oberfläche öffnen und das Bundesland "
    "wählen, dann den Befehl wiederholen."
)


def vorhandene_beispielakte(session: Session, haushalt_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalars(
        select(Akte.id)
        .join(Glaeubiger, Glaeubiger.id == Akte.glaeubiger_id)
        .join(AkteAktenzeichen, AkteAktenzeichen.akte_id == Akte.id)
        .where(
            Akte.haushalt_id == haushalt_id,
            AkteAktenzeichen.stelle == Stelle.GLAEUBIGER.value,
            AkteAktenzeichen.aktenzeichen == AKTENZEICHEN,
            Glaeubiger.name == GLAEUBIGER,
        )
    ).first()


def _verwalter(session: Session, haushalt_id: uuid.UUID) -> uuid.UUID:
    """Die Beispielakte gehört der ersten aktiven Person mit der Rolle Verwalter (Kap. 4.5)."""
    verwalter = session.scalars(
        select(Benutzer.id)
        .where(
            Benutzer.haushalt_id == haushalt_id,
            Benutzer.verwalter,
            Benutzer.deaktiviert_am.is_(None),
        )
        .order_by(Benutzer.angelegt_am, Benutzer.id)
        .limit(1)
    ).first()
    if verwalter is None:
        raise SystemExit(HAUSHALT_FEHLT)
    return verwalter


def lege_beispielakte_an(session: Session, *, haushalt_id: uuid.UUID) -> tuple[uuid.UUID, bool]:
    """Legt die Beispielakte im Haushalt an; liefert ihre ID und ob sie neu ist."""
    if (vorhanden := vorhandene_beispielakte(session, haushalt_id)) is not None:
        return vorhanden, False
    eigentuemer_id = _verwalter(session, haushalt_id)
    # Die Beispielakte legt der Verwalter an; so steht sie auch im Audit-Log (E-55).
    handle_als(session, eigentuemer_id)
    glaeubiger_id = lege_glaeubiger_an(
        session,
        haushalt_id=haushalt_id,
        angelegt_von=eigentuemer_id,
        name=GLAEUBIGER,
        anschrift=GLAEUBIGER_ANSCHRIFT,
    )
    akte_id = lege_akte_an(
        session,
        haushalt_id=haushalt_id,
        eigentuemer_id=eigentuemer_id,
        glaeubiger_id=glaeubiger_id,
        parameter=PARAMETER,
        aktenzeichen_glaeubiger=AKTENZEICHEN,
    )
    for bestandteil in BESTANDTEILE:
        lege_bestandteil_an(session, akte_id=akte_id, bestandteil=bestandteil)
    for ereignis in EREIGNISSE:
        erfasse_ereignis(session, akte_id=akte_id, ereignis=ereignis)
    for zahlung in ZAHLUNGEN:
        erfasse_zahlung(session, akte_id=akte_id, zahlung=zahlung)
    return akte_id, True


def im_haushalt_der_installation(session: Session) -> tuple[uuid.UUID, bool]:
    """Beispielakte im Haushalt der Installation; bricht ab, solange es keinen gibt."""
    haushalt = installierter_haushalt(session)
    if haushalt is None:
        raise SystemExit(HAUSHALT_FEHLT)
    return lege_beispielakte_an(session, haushalt_id=haushalt.id)


def main() -> None:
    """Einstieg für den Testbetrieb; die Meldungen nennen nur das erfundene Aktenzeichen."""
    with sitzungsfabrik(erzeuge_engine())() as session:
        _, neu = im_haushalt_der_installation(session)
        session.commit()
    if neu:
        sys.stdout.write(f"Beispielakte {AKTENZEICHEN} angelegt.\n")
    else:
        sys.stdout.write(f"Die Beispielakte {AKTENZEICHEN} gibt es schon; nichts geändert.\n")


if __name__ == "__main__":
    main()
