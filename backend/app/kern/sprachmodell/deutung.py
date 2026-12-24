# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fehlerantworten der Anbieter deuten (Fachkonzept 11.1, E-66).

Grundlage ist die Dokumentation der Anbieter (abgerufen am 24.12.2026):

- Anthropic: ``{"type": "error", "error": {"type", "message"}}``; 401 ``authentication_error``,
  402 ``billing_error``, 429 ``rate_limit_error``, 529 ``overloaded_error``; ein selbst gesetztes
  Ausgabenlimit kommt als 400.
- OpenAI: ``{"error": {"code", "type", "param", "message"}}``; 404 ``model_not_found``, 429 auch
  für aufgebrauchtes Guthaben, 400 ``unsupported_value`` mit ``param`` ``reasoning.effort``.
- Google: ``INVALID_ARGUMENT`` (400), ``PERMISSION_DENIED`` (403), ``RESOURCE_EXHAUSTED`` (429).
- Mistral: ``{"code", "type", "message"}`` oder ``{"detail"}``; unbekanntes Modell 400 mit Code
  1500, Denkaufwand 3051, Kontext 3059, keine Kapazität 429 mit 3505 oder 3801.

Nicht jeder Fehler ist dort eindeutig beschrieben. Dann entscheiden Stichwörter im Text der
Antwort; bleibt es unklar, ist es ``ABGELEHNT``. Der Text selbst geht nirgends hin.
"""

import json
from typing import Final

from app.kern.sprachmodell.fehler import AnbieterError, Fehlerart

_KAPAZITAET: Final = ("3505", "3801")


def _enthaelt(text: str, *stichwoerter: str) -> bool:
    return any(s in text for s in stichwoerter)


def deute(status: int, inhalt: bytes | str) -> AnbieterError:
    """Fehlerart zu Status und Inhalt einer Fehlerantwort."""
    text = (inhalt.decode(errors="replace") if isinstance(inhalt, bytes) else inhalt).lower()
    return AnbieterError(_art(status, text))


def deute_im_strom(fehler: object, status: int = 400) -> AnbieterError:
    """Fehler, den der Anbieter erst im laufenden Datenstrom meldet."""
    return deute(status, json.dumps(fehler, default=str))


def _art(status: int, text: str) -> Fehlerart:
    if status == 401 or _enthaelt(text, "authentication_error", "invalid_api_key"):
        return Fehlerart.SCHLUESSEL
    if status == 402 or _enthaelt(
        text, "billing_error", "insufficient_quota", "credit_balance", "credit balance",
        "spend_limit", "spend limit", "usage_limit", "usage limit",
    ):  # fmt: skip
        return Fehlerart.GUTHABEN
    if _enthaelt(text, "overloaded", "slow_down") or (
        status == 429 and _enthaelt(text, *_KAPAZITAET)
    ):
        return Fehlerart.UEBERLASTET
    if status == 429 or _enthaelt(text, "rate_limit", "resource_exhausted"):
        return Fehlerart.GUTHABEN
    if status == 413 or _enthaelt(text, "context_length", "context window", "prompt is too long"):
        return Fehlerart.ZU_LANG
    if status in {400, 403, 422} and _enthaelt(text, "api key", "api_key"):
        return Fehlerart.SCHLUESSEL
    if _enthaelt(text, "model_not_found", "invalid model") or (status == 404 and "model" in text):
        return Fehlerart.MODELL
    if status in {400, 422} and _enthaelt(text, "effort", "thinking level", "thinking_level"):
        return Fehlerart.DENKAUFWAND
    if status in {400, 422} and "tool" in text and _enthaelt(text, "not support", "unsupported"):
        return Fehlerart.WERKZEUGE
    if status in {400, 415, 422} and _enthaelt(
        text, "image", "vision", "multimodal", "document_url", "pdf", "media_type"
    ):
        return Fehlerart.BILD
    if status in {404, 405}:
        return Fehlerart.KEIN_DIENST
    if status == 408 or status >= 500:
        return Fehlerart.UEBERLASTET
    return Fehlerart.ABGELEHNT
