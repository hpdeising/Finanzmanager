# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schema des Übernahmepakets als JSON, aus Rahmen und angemeldeten Abschnitten (Kap. 8, E-63).

Aufruf aus ``backend/``::

    uv run python -m app.kern.uebernahme.schemadatei > ../docs/import/schema.json

Ein Test prüft, dass ``docs/import/schema.json`` dem Stand der Module entspricht.
"""

import json
import sys

from app.kern.module import lade_module
from app.kern.uebernahme.paket import schema
from app.kern.uebernahme.register import REGISTER


def schema_json() -> str:
    """Schema aller installierten Module; Schlüssel sortiert, mit Zeilenende."""
    lade_module()
    return (
        json.dumps(schema(REGISTER.abschnitte()), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    )


if __name__ == "__main__":
    sys.stdout.write(schema_json())
