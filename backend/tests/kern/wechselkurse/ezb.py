# SPDX-License-Identifier: AGPL-3.0-or-later
"""Nachgestellte Datei der EZB mit erfundenen Referenzkursen (Fachkonzept Kap. 12; E-75)."""

from collections.abc import Mapping

from tests.kern.sprachmodell.anbieter import Antwort

KOPF = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"'
    ' xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
    "<gesmes:subject>Reference rates</gesmes:subject><Cube>"
)
FUSS = "</Cube></gesmes:Envelope>"


def datei(tage: Mapping[str, Mapping[str, str]]) -> str:
    """Wie bei der EZB: der neueste Tag zuerst, je Währung die Einheiten je Euro."""
    eintraege = [
        f'<Cube time="{tag}">'
        + "".join(f'<Cube currency="{w}" rate="{k}"/>' for w, k in kurse.items())
        + "</Cube>"
        for tag, kurse in sorted(tage.items(), reverse=True)
    ]
    return KOPF + "".join(eintraege) + FUSS


def antwort(tage: Mapping[str, Mapping[str, str]], status: int = 200) -> Antwort:
    return Antwort([datei(tage)], status, {"Content-Type": "text/xml"})
