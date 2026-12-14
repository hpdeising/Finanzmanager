# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüsselbund und alter DEK während eines Schlüsselwechsels (Fachkonzept 11.1, E-52)."""

import uuid

from app.kern.sicherheit import Schluesselbund
from app.kern.sicherheit.schluessel import neuer_dek
from app.kern.sicherheit.schluesselbund import oeffne_alten_dek, umschliesse_alten_dek

HAUSHALT = uuid.UUID(int=1)


def test_dek_je_version() -> None:
    alt, neu = neuer_dek(), neuer_dek()
    bund = Schluesselbund(version=3, dek=neu, alte_version=2, alter_dek=alt)
    assert (bund.dek_fuer(3), bund.dek_fuer(2), bund.dek_fuer(1)) == (neu, alt, None)
    assert Schluesselbund(version=1, dek=neu).dek_fuer(2) is None
    assert neu.hex() not in repr(bund)
    assert alt.hex() not in repr(bund)


def test_alter_dek_nur_mit_dem_neuen() -> None:
    alt, neu = neuer_dek(), neuer_dek()
    umschlag = umschliesse_alten_dek(
        haushalt_id=HAUSHALT, neuer_dek=neu, alter_dek=alt, alte_version=1
    )
    assert len(umschlag) == 60

    def oeffne(dek: bytes, haushalt_id: uuid.UUID = HAUSHALT, alte: int = 1) -> bytes | None:
        return oeffne_alten_dek(
            haushalt_id=haushalt_id,
            dek=dek,
            alte_version=alte,
            neue_version=alte + 1,
            alter_dek=umschlag,
        )

    assert oeffne(neu) == alt
    assert oeffne(alt) is None
    assert oeffne(neu, haushalt_id=uuid.UUID(int=2)) is None
    assert oeffne(neu, alte=2) is None
    assert (
        oeffne_alten_dek(
            haushalt_id=HAUSHALT, dek=neu, alte_version=1, neue_version=2, alter_dek=None
        )
        is None
    )
