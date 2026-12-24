# SPDX-License-Identifier: AGPL-3.0-or-later
"""Der Vertreter einer Akte an einem Tag (Fachkonzept Kap. 4.5, E-59)."""

import uuid
from collections.abc import Sequence
from datetime import date

from app.rechenwerk import Ereignis, Ereignistyp


def vertreter_am(ereignisse: Sequence[Ereignis], tag: date) -> uuid.UUID | None:
    """Der Vertreter der Akte am ``tag``; ``None``: kein Vertreter, der Gläubiger schreibt selbst.

    Es gilt das letzte Ereignis ``vertreterwechsel`` bis einschließlich ``tag`` (Kap. 4.5,
    E-59). ``ereignisse`` steht in der Reihenfolge der Akte: nach Datum, an einem Tag nach
    Erfassung; so gilt von zwei Wechseln am selben Tag der später erfasste.
    """
    vertreter: uuid.UUID | None = None
    for ereignis in ereignisse:
        if (
            ereignis.typ is Ereignistyp.VERTRETERWECHSEL
            and ereignis.datum is not None
            and ereignis.datum <= tag
        ):
            vertreter = ereignis.vertreter_id
    return vertreter
