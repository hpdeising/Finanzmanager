# SPDX-License-Identifier: AGPL-3.0-or-later
"""Nachgestellter Anbieter für die Tests der Adapter."""

from collections.abc import Iterator

import pytest

from tests.kern.sprachmodell.anbieter import Server, nachgestellter_anbieter


@pytest.fixture
def server() -> Iterator[Server]:
    with nachgestellter_anbieter() as server:
        yield server
