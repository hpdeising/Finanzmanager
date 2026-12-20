# SPDX-License-Identifier: AGPL-3.0-or-later
"""Register der Werkzeuge des MCP-Servers (Fachkonzept 11.1, E-64; M9c).

Kern und Module melden ihre Werkzeuge hier an, so wie Router, Texte und Widgets; der Kern
importiert dafür kein Modul. Ein Werkzeug liest nur (S4); ändern darf es nur, indem es einen
Vorschlag anlegt (S5), und dann trägt es ``legt_vorschlag_an``. Es bekommt die Person des
Zugangs und den Schlüsselbund und liefert:

- ``daten``: das Ergebnis. Beträge als Text, Daten nach ISO 8601, wie in der API.
- ``inhalte_dritter``: Texte, die nicht vom Programm stammen (Schriftverkehr, Notizen,
  Einschätzung, Rechtsgrund, Bezeichnungen von Dokumenten). Der Server stellt sie in ein eigenes
  Feld mit der Kennzeichnung als nicht vertrauenswürdige Daten.
- ``gelesen``: die gelesenen Entitäten. Für jede schreibt der Server einen Eintrag ``lesen`` mit
  Zugang ``sprachmodell`` ins Audit-Log, in derselben Transaktion.
- ``angelegt``: die angelegten Vorschläge. Für jeden schreibt der Server einen Eintrag
  ``anlegen`` mit Zugang ``sprachmodell``. Ein Ergebnis nennt mindestens eine Entität.

``beispiele`` liefert Eingaben, mit denen der Test „nur lesend“ (S4) jedes angemeldete Werkzeug
aufruft. Ohne Beispiel nimmt das Register ein Werkzeug nicht an.

Findet ein Werkzeug die verlangte Entität nicht, oder sieht die Person sie nicht, wirft es
``NichtGefundenError``; der Server antwortet dann in beiden Fällen gleich, wie die API mit 404.
Passt eine Eingabe fachlich nicht, wirft es ``EingabeAbgelehntError`` mit einer Meldung für die
App, wie die API mit 422.
"""

import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.kern.sicherheit.person import Person
from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.web.abhaengigkeiten import Stammdaten

_NAME: Final = re.compile(r"[a-z][a-z0-9_]{0,63}")


@dataclass(frozen=True, slots=True)
class Gelesen:
    """Eine gelesene Entität, wie im Audit-Log: Tabelle und ID."""

    entitaet_typ: str
    entitaet_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class Ergebnis:
    """Antwort eines Werkzeugs, bevor der Server Kennzeichnung und Abgrenzung dazusetzt."""

    daten: Mapping[str, Any]
    gelesen: Sequence[Gelesen]
    inhalte_dritter: Mapping[str, Any] = field(default_factory=dict[str, Any])
    angelegt: Sequence[Gelesen] = ()


@dataclass(frozen=True, slots=True)
class Aufruf:
    """Was ein Werkzeug über den Zugang weiß: Person (höchstens Stufe „lesen“) und Schlüssel,
    dazu die beim Start geladenen Stammdaten (Kap. 7)."""

    person: Person
    schluesselbund: Schluesselbund
    stammdaten: Stammdaten


class NichtGefundenError(Exception):
    """Die verlangte Entität gibt es nicht, oder die Person sieht sie nicht; ohne Unterschied."""


class EingabeAbgelehntError(Exception):
    """Die Eingabe passt zum Schema, aber nicht fachlich, etwa ein fehlendes Pflichtfeld.

    Die Meldung geht an die App, damit das Modell die Eingabe berichtigen kann; ins Protokoll
    kommt sie nicht. Sie nennt nur Namen von Feldern, keine Werte aus der Datenbank.
    """


@dataclass(frozen=True, slots=True)
class Werkzeug:
    """Ein lesendes Werkzeug, oder eines, das einen Vorschlag anlegt (``legt_vorschlag_an``).

    ``eingabe`` ist ein Pydantic-Modell mit ``extra="forbid"``; aus ihm entsteht das Schema, das
    die MCP-App sieht, und mit ihm prüft der Server die Argumente.
    """

    name: str
    beschreibung: str
    eingabe: type[BaseModel]
    ausfuehren: Callable[[Session, Aufruf, Any], Ergebnis]
    beispiele: Callable[[Session, Person], Sequence[Mapping[str, Any]]]
    legt_vorschlag_an: bool = False

    def __post_init__(self) -> None:
        if _NAME.fullmatch(self.name) is None:
            msg = f"Ungültiger Name eines Werkzeugs: {self.name!r}."
            raise ValueError(msg)
        if self.eingabe.model_config.get("extra") != "forbid":
            msg = f"Die Eingabe des Werkzeugs {self.name} muss unbekannte Felder abweisen."
            raise ValueError(msg)


class Werkzeugregister:
    """Angemeldete Werkzeuge; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._werkzeuge: dict[str, Werkzeug] = {}

    def melde_an(self, werkzeug: Werkzeug) -> None:
        vorhanden = self._werkzeuge.get(werkzeug.name)
        if vorhanden is not None and vorhanden != werkzeug:
            msg = f"Das Werkzeug {werkzeug.name} ist schon anders angemeldet."
            raise ValueError(msg)
        self._werkzeuge[werkzeug.name] = werkzeug

    def werkzeug(self, name: str) -> Werkzeug | None:
        return self._werkzeuge.get(name)

    def werkzeuge(self) -> tuple[Werkzeug, ...]:
        return tuple(sorted(self._werkzeuge.values(), key=lambda w: w.name))


# Das Register des laufenden Prozesses; Kern und Module melden sich beim Import an.
REGISTER: Final = Werkzeugregister()
