# SPDX-License-Identifier: AGPL-3.0-or-later
"""Word-Vorlagen mit Platzhaltern füllen (Fachkonzept Kap. 9).

Vorlagen pflegen Menschen in Word, ohne Programmierkenntnisse. Deshalb gilt beim Füllen:

- **Sandbox:** Jinja läuft in der unveränderlichen Sandbox; eine Vorlage erreicht weder
  Python-Interna noch verändert sie die übergebenen Daten.
- **Escaping:** Werte werden für XML maskiert. Eingaben mit ``&``, ``<`` oder ``>``
  erscheinen als Text und zerstören das Dokument nicht.
- **Strenge Platzhalter:** Ein Platzhalter ohne Wert ist ein Fehler. Ein Schreiben mit einer
  leeren Stelle, wo das Aktenzeichen stehen sollte, entsteht nicht.

Meldungen nennen nie Werte aus dem Kontext, nur Namen von Platzhaltern (CLAUDE.md,
Sicherheit und Datenschutz).
"""

import io
import zipfile
from collections.abc import Mapping
from pathlib import Path

from docx import Document
from docxtpl import DocxTemplate  # pyright: ignore[reportMissingTypeStubs]
from jinja2 import StrictUndefined, TemplateError, UndefinedError
from jinja2.exceptions import SecurityError
from jinja2.sandbox import ImmutableSandboxedEnvironment


class VorlagenError(Exception):
    """Die Vorlage fehlt, ist kein Word-Dokument oder lässt sich nicht füllen."""


def _umgebung() -> ImmutableSandboxedEnvironment:
    return ImmutableSandboxedEnvironment(autoescape=True, undefined=StrictUndefined)


def fuelle_vorlage(vorlage: Path, kontext: Mapping[str, object]) -> bytes:
    """Füllt die Word-Vorlage ``vorlage`` mit ``kontext`` und liefert das Dokument als Bytes.

    Wirft ``VorlagenError``, wenn die Datei fehlt oder kaputt ist, ein Platzhalter keinen
    Wert hat oder die Vorlage die Sandbox verlassen will.
    """
    if not vorlage.is_file():
        msg = f"Vorlage {vorlage.name} nicht gefunden."
        raise VorlagenError(msg)
    try:
        dokument = DocxTemplate(vorlage)
        dokument.render(dict(kontext), jinja_env=_umgebung(), autoescape=True)  # pyright: ignore[reportUnknownMemberType]
        ausgabe = io.BytesIO()
        dokument.save(ausgabe)  # pyright: ignore[reportUnknownMemberType]
    except UndefinedError as fehler:
        msg = f"Vorlage {vorlage.name}: Platzhalter ohne Wert ({fehler.message})."
        raise VorlagenError(msg) from None
    except SecurityError:
        msg = f"Vorlage {vorlage.name}: unzulässiger Zugriff in einem Platzhalter."
        raise VorlagenError(msg) from None
    except TemplateError:
        msg = f"Vorlage {vorlage.name}: Platzhalter fehlerhaft geschrieben."
        raise VorlagenError(msg) from None
    except (zipfile.BadZipFile, KeyError, ValueError):
        msg = f"Vorlage {vorlage.name} ist kein lesbares Word-Dokument."
        raise VorlagenError(msg) from None
    return ausgabe.getvalue()


def text_aus_word(dokument: bytes) -> str:
    """Text eines Word-Dokuments, je Absatz eine Zeile; etwa für den Entwurf eines Schreibens
    als Text (Kap. 9, E-64).

    Wirft ``VorlagenError``, wenn die Bytes kein lesbares Word-Dokument sind.
    """
    try:
        absaetze = Document(io.BytesIO(dokument)).paragraphs
    except (zipfile.BadZipFile, KeyError, ValueError):
        msg = "Kein lesbares Word-Dokument."
        raise VorlagenError(msg) from None
    return "\n".join(absatz.text for absatz in absaetze)
