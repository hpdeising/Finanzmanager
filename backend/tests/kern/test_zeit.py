# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests der Datumsangaben im Fließtext (deutsches Format, API-Felder bleiben ISO)."""

from datetime import date

import pytest

from app.kern.zeit import datum_text


@pytest.mark.parametrize(
    ("tag", "erwartet"),
    [
        (date(2025, 3, 14), "14.03.2025"),
        (date(2024, 12, 31), "31.12.2024"),
        (date(1999, 1, 1), "01.01.1999"),
    ],
)
def test_datum_text_ist_deutsch(tag: date, erwartet: str) -> None:
    assert datum_text(tag) == erwartet
