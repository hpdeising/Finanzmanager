# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fixtures der Übernahme mit den echten Modulen: eine eigene Testdatenbank je Testdatei.

Der echte Lauf committet je Einheit; deshalb laufen diese Tests nicht in der zurückgerollten
Sitzungsdatenbank, sondern in einer eigenen, die am Ende der Datei gelöscht wird. Die Module
melden ihre Abschnitte beim Kern an wie in jedem Prozess, der sie braucht.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import URL, Engine

from app.kern.db import erzeuge_engine
from app.kern.dokumente import Ablage
from app.kern.module import lade_module
from tests.datenbank import Sitzungsdatenbank, neue_testdatenbank
from tests.kern.uebernahme.testmodul import Person, neue_person

lade_module()


@pytest.fixture(scope="module")
def datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


@pytest.fixture(scope="module")
def app(datenbank: Sitzungsdatenbank) -> Iterator[Engine]:
    engine = erzeuge_engine(datenbank.app_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def owner(datenbank: Sitzungsdatenbank) -> Iterator[Engine]:
    engine = erzeuge_engine(datenbank.owner_url)
    yield engine
    engine.dispose()


@pytest.fixture
def person(app: Engine) -> Person:
    return neue_person(app)


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    verzeichnis = tmp_path / "dokumente"
    verzeichnis.mkdir(mode=0o700)
    return Ablage(verzeichnis)
