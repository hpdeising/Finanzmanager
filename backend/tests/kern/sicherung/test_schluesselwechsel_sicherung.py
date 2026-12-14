# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherung während eines Schlüsselwechsels (Fachkonzept 11.1, E-52).

Eine Sicherung, die mitten im Wechsel entsteht, trägt Dokumente beider Schlüsselversionen.
Der Prüflauf der Wiederherstellung öffnet beide, und danach läuft der Wechsel weiter.
Alle Daten sind erfunden.
"""

import pytest
from sqlalchemy import select

from app.kern.dokumente import Ablage, Dokument, DokumentBeschaedigtError, lies_dokument
from app.kern.schluesselwechsel import entferne_benutzer, setze_fort
from app.kern.sicherheit import (
    Benutzer,
    Benutzerschluessel,
    lege_benutzer_an,
    stelle_dek_zu,
    zugang_nach_anmeldung,
)
from app.kern.sicherheit.schluessel import neues_benutzerschluesselpaar
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.kern.dokumente.beispiele import JPEG, PDF
from tests.kern.sicherung.instanz import NEUES_PASSWORT, T0, Instanz, stelle_her
from tests.kern.sicherung.test_rundlauf import sichere

pytestmark = pytest.mark.usefixtures("pg_bin")


def _entferne_zweite_person(instanz: Instanz) -> bytes:
    """Zweite Person anlegen und wieder entfernen; gibt den neuen DEK."""
    with instanz.sitzung() as session:
        weg = lege_benutzer_an(
            session,
            haushalt_id=instanz.haushalt_id,
            anmeldename="max",
            passwort=NEUES_PASSWORT,
            hasher=GUENSTIG,
        )
        _, oeffentlich = neues_benutzerschluesselpaar()
        session.add(Benutzerschluessel(benutzer_id=weg.id, oeffentlich=oeffentlich))
        session.flush()
        stelle_dek_zu(
            session,
            benutzer_id=weg.id,
            haushalt_id=instanz.haushalt_id,
            dek=instanz.dek,
            schluesselversion=1,
        )
        session.flush()
        entferne_benutzer(
            session,
            handelnder=session.get_one(Benutzer, instanz.benutzer_id),
            benutzer_id=weg.id,
            dek=instanz.dek,
            token="00" * 32,
            zeitpunkt=T0,
        )
        session.commit()
    with instanz.sitzung() as session:
        zugang = zugang_nach_anmeldung(
            session,
            benutzer=session.get_one(Benutzer, instanz.benutzer_id),
            passwort=PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )
        session.rollback()
    assert zugang.dek != instanz.dek
    return zugang.dek


def _versionen(instanz: Instanz) -> list[int]:
    return sorted(v for (v,) in instanz.zeilen("SELECT schluesselversion FROM dokument"))


def test_sicherung_mitten_im_wechsel(instanz: Instanz) -> None:
    neuer = _entferne_zweite_person(instanz)
    ablage = Ablage(instanz.ablage)
    with instanz.sitzung() as session:
        stand = setze_fort(
            session, ablage, haushalt_id=instanz.haushalt_id, dek=neuer, zeitpunkt=T0, anzahl=1
        )
        session.commit()
    assert (stand.laeuft, stand.offene_dokumente) == (True, 1)
    assert _versionen(instanz) == [1, 2]

    # Der Prüflauf entschlüsselt beide Versionen, sonst schaltete er nicht um.
    stelle_her(instanz, sichere(instanz))
    assert _versionen(instanz) == [1, 2]

    with instanz.sitzung() as session:
        stand = setze_fort(
            session, ablage, haushalt_id=instanz.haushalt_id, dek=neuer, zeitpunkt=T0
        )
        session.commit()
    assert not stand.laeuft
    assert stand.sicherungsauftrag is not None
    assert _versionen(instanz) == [2, 2]
    with instanz.sitzung() as session:
        dokumente = session.scalars(select(Dokument).order_by(Dokument.dateiname)).all()
        inhalte = [
            lies_dokument(
                session, ablage, haushalt_id=instanz.haushalt_id, dek=neuer, dokument_id=d.id
            )[1]
            for d in dokumente
        ]
        assert inhalte == [JPEG, PDF]
        with pytest.raises(DokumentBeschaedigtError):
            lies_dokument(
                session,
                ablage,
                haushalt_id=instanz.haushalt_id,
                dek=instanz.dek,
                dokument_id=dokumente[0].id,
            )
