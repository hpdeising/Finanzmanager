# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rahmen von ``paket.json``: Prüfung, Modell und Schema (Fachkonzept Kap. 8, E-63).

Der Rahmen besteht aus ``format`` und ``fassung`` und den Feldern, die Module als Abschnitte
angemeldet haben. Unbekannte Felder, unbekannte Werte und Werte ohne Ziel brechen mit einem
Bericht ab; nichts wird stillschweigend verworfen. Doppelte Namen in einem Objekt brechen
ebenso ab, weil ein JSON-Leser sonst einen der Werte verwürfe.

Das Schema des Pakets setzt der Kern aus dem Rahmen und den Modellen der angemeldeten
Abschnitte zusammen (``schema``). Die Datei ``docs/import/schema.json`` bleibt bis zum Pull
Request mit den Abschnitten der Module der Entwurf; erst dann ersetzt das erzeugte Schema sie.

Befunde nennen Stellen als JSON-Pointer und die Regel, nie den Wert an der Stelle.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, create_model

from app.kern.uebernahme.archiv import Datei
from app.kern.uebernahme.bericht import Befund, PaketAbgelehntError
from app.kern.uebernahme.modelle import Archivdatei
from app.kern.uebernahme.register import Abschnitt, zeiger

FORMAT: Final = "finanzmanager-uebernahme"
FASSUNG: Final = 1
SCHEMA_ID: Final = f"urn:finanzmanager:uebernahme:{FASSUNG}"
JSON_SCHEMA: Final = "https://json-schema.org/draft/2020-12/schema"
PAKET: Final = "paket.json"


class _DoppelterNameError(ValueError):
    pass


def _ohne_doppelte(paare: list[tuple[str, Any]]) -> dict[str, Any]:
    objekt: dict[str, Any] = {}
    for name, wert in paare:
        if name in objekt:
            raise _DoppelterNameError(name)
        objekt[name] = wert
    return objekt


def _keine_konstante(name: str) -> Any:
    raise ValueError(name)


def paketmodell(abschnitte: Sequence[Abschnitt[Any]]) -> type[BaseModel]:
    """Pydantic-Modell des ganzen Pakets: Rahmen und angemeldete Abschnitte."""
    felder: dict[str, Any] = {
        "format": (Literal["finanzmanager-uebernahme"], ...),
        "fassung": (Literal[1], ...),
    }
    for abschnitt in abschnitte:
        felder[abschnitt.feld] = (
            (abschnitt.modell, ...) if abschnitt.pflicht else (abschnitt.modell, Field(None))
        )
    return create_model(
        "Uebernahmepaket",
        __config__=ConfigDict(extra="forbid", title="Übernahmepaket des Finanzmanagers"),
        **felder,
    )


def schema(abschnitte: Sequence[Abschnitt[Any]]) -> dict[str, Any]:
    """JSON Schema (Draft 2020-12) von ``paket.json`` aus Rahmen und Abschnitten."""
    return {
        "$schema": JSON_SCHEMA,
        "$id": SCHEMA_ID,
        **paketmodell(abschnitte).model_json_schema(),
    }


@dataclass(frozen=True, slots=True)
class Paket:
    """Geprüftes Paket: der geprüfte Wert je Abschnitt, der im Paket steht."""

    werte: Mapping[str, BaseModel]


def _lies_json(roh: bytes) -> object:
    try:
        text = roh.decode("utf-8")
    except UnicodeDecodeError:
        raise PaketAbgelehntError([Befund(PAKET, "Die Datei ist kein UTF-8.")]) from None
    if text.startswith("\ufeff"):
        raise PaketAbgelehntError([Befund(PAKET, "Die Datei beginnt mit einer BOM.")])
    try:
        return json.loads(text, object_pairs_hook=_ohne_doppelte, parse_constant=_keine_konstante)
    except _DoppelterNameError as fehler:
        grund = f"Ein Objekt nennt das Feld {json.dumps(str(fehler))} doppelt."
        raise PaketAbgelehntError([Befund(PAKET, grund)]) from None
    except ValueError as fehler:
        if isinstance(fehler, json.JSONDecodeError):
            grund = f"Kein gültiges JSON (Zeile {fehler.lineno}, Spalte {fehler.colno})."
        else:
            grund = "NaN und Infinity sind in JSON nicht erlaubt."
        raise PaketAbgelehntError([Befund(PAKET, grund)]) from None


def _pruefe_rahmen(daten: object, abschnitte: Sequence[Abschnitt[Any]]) -> list[Befund]:
    if not isinstance(daten, dict):
        return [Befund(PAKET, "Die oberste Ebene muss ein Objekt sein.")]
    objekt: dict[str, Any] = daten  # pyright: ignore[reportUnknownVariableType] - json.loads
    befunde: list[Befund] = []
    bekannt = {abschnitt.feld for abschnitt in abschnitte}
    for feld in objekt:
        if feld not in bekannt and feld not in {"format", "fassung"}:
            befunde.append(
                Befund(
                    zeiger(feld), "Unbekanntes Feld: Kein Modul hat diesen Abschnitt angemeldet."
                )
            )
    if objekt.get("format") != FORMAT:
        befunde.append(Befund(zeiger("format"), f"Erwartet wird {json.dumps(FORMAT)}."))
    fassung = objekt.get("fassung")
    if type(fassung) is not int or fassung != FASSUNG:
        befunde.append(Befund(zeiger("fassung"), f"Erwartet wird die Fassung {FASSUNG}."))
    for abschnitt in abschnitte:
        if abschnitt.pflicht and abschnitt.feld not in objekt:
            befunde.append(Befund(zeiger(abschnitt.feld), "Das Feld fehlt."))
    return befunde


def _zeiger_aus(ort: tuple[int | str, ...], daten: object) -> str:
    """JSON-Pointer zu einem Ort von Pydantic; Kennungen von Varianten zählen nicht mit."""
    teile: list[str | int] = []
    knoten: object = daten
    for position, teil in enumerate(ort):
        kinder = _kinder(knoten)
        objekt = kinder is not None and _ist_objekt(knoten)
        if kinder is not None and teil in kinder:
            knoten = kinder[teil]
        elif not (objekt and position == len(ort) - 1):
            # Kennung einer Variante oder eines Validators, keine Stelle im Paket.
            continue
        # Sonst ein fehlendes Feld: Es gehört an diese Stelle.
        teile.append(teil)
    return zeiger(*teile)


def _ist_objekt(wert: object) -> bool:
    return isinstance(wert, dict)


def _kinder(wert: object) -> dict[str | int, object] | None:
    """Felder eines JSON-Objekts oder Elemente einer Liste, nach Name oder Position."""
    if isinstance(wert, dict):
        return dict[str | int, object](cast("dict[str, object]", wert).items())
    if isinstance(wert, list | tuple):
        return dict[str | int, object](enumerate(cast("list[object]", wert)))
    return None


def _verweise(wert: object, stelle: str) -> Iterator[tuple[str, Archivdatei]]:
    """Alle Verweise auf Dateien im geprüften Wert, mit ihrer Stelle im Paket."""
    if isinstance(wert, Archivdatei):
        yield stelle, wert
    if isinstance(wert, RootModel):
        yield from _verweise(cast("RootModel[object]", wert).root, stelle)
    elif isinstance(wert, BaseModel):
        for name, info in type(wert).model_fields.items():
            yield from _verweise(getattr(wert, name), stelle + zeiger(info.alias or name))
    else:
        for name, element in (_kinder(wert) or {}).items():
            yield from _verweise(element, stelle + zeiger(name))


def _pruefe_verweise(werte: Mapping[str, BaseModel], dateien: Mapping[str, Datei]) -> list[Befund]:
    befunde: list[Befund] = []
    verwiesen: set[str] = set()
    for feld, wert in werte.items():
        for stelle, verweis in _verweise(wert, zeiger(feld)):
            datei = dateien.get(verweis.datei)
            if datei is None:
                befunde.append(Befund(stelle + "/datei", "Die Datei fehlt im Archiv."))
                continue
            verwiesen.add(verweis.datei)
            if datei.sha256 != verweis.sha256:
                befunde.append(Befund(stelle + "/sha256", "SHA-256 passt nicht zur Datei."))
    for name, datei in sorted(dateien.items(), key=lambda paar: paar[1].nummer):
        if name not in verwiesen:
            befunde.append(
                Befund(
                    f"Archiv, Eintrag {datei.nummer}", "Kein Verweis in paket.json nennt die Datei."
                )
            )
    return befunde


def pruefe_paket(
    roh: bytes, abschnitte: Sequence[Abschnitt[Any]], dateien: Mapping[str, Datei]
) -> Paket:
    """``paket.json`` gegen Rahmen und Abschnitte prüfen, dann die Verweise auf Dateien.

    Raises:
        PaketAbgelehntError: mit allen Befunden der ersten Stufe, die etwas findet.
    """
    daten = _lies_json(roh)
    befunde = _pruefe_rahmen(daten, abschnitte)
    if befunde:
        raise PaketAbgelehntError(befunde)
    modell = paketmodell(abschnitte)
    try:
        geprueft = modell.model_validate_json(roh)
    except ValidationError as fehler:
        raise PaketAbgelehntError(
            Befund(_zeiger_aus(e["loc"], daten), e["msg"]) for e in fehler.errors()
        ) from None
    werte: dict[str, BaseModel] = {}
    for abschnitt in abschnitte:
        wert = getattr(geprueft, abschnitt.feld)
        if wert is not None:
            werte[abschnitt.feld] = wert
    befunde = _pruefe_verweise(werte, dateien)
    if befunde:
        raise PaketAbgelehntError(befunde)
    return Paket(werte)
