# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verlauf des Chats (Fachkonzept 4.5, 11.1; E-66).

Ein Gespräch gehört zu einer Akte und einer Person; nur sie sieht es, und nur, solange sie die
Akte sieht. Eine Nachricht ist mit dem DEK verschlüsselt (E-62). Gespeichert werden der Text und
bei einer Antwort die Namen der aufgerufenen Werkzeuge und die IDs angelegter Vorschläge, nicht
die Ergebnisse der Werkzeuge und nichts, was der Anbieter für seinen nächsten Schritt mitgibt.
"""

import json
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final, Literal, cast

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.sicherheit.entfernen import REGISTER as ENTFERNREGISTER
from app.kern.sprachmodell import ModellText, PersonText
from app.kern.texte import NICHT_LESBAR, lies_text, verschluessele_text
from app.module.verbindlichkeiten.db import ChatGespraech, ChatNachricht
from app.module.verbindlichkeiten.db.texte import CHAT_NACHRICHT

Rolle = Literal["person", "modell"]
Stand = Literal["vollstaendig", "abgebrochen", "fehlgeschlagen"]

HOECHSTLAENGE_FRAGE: Final = 20_000
HOECHSTLAENGE_ANTWORT: Final = 200_000
_TITEL: Final = 80
_SPALTE: Final = "inhalt"


class GespraechUnbekanntError(LookupError):
    """Das Gespräch gibt es nicht, oder es gehört nicht zu dieser Akte und Person."""


@dataclass(frozen=True, slots=True)
class Inhalt:
    """Entschlüsselter Inhalt einer Nachricht."""

    text: str = field(repr=False)
    werkzeuge: tuple[str, ...] = ()
    vorschlaege: tuple[uuid.UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class Nachricht:
    """Eine Nachricht; ``inhalt`` ist ``None``, wenn sie sich nicht öffnen lässt."""

    id: uuid.UUID
    rolle: Rolle
    stand: Stand
    angelegt_am: datetime
    inhalt: Inhalt | None = field(repr=False)
    eingabe_token: int | None = None
    ausgabe_token: int | None = None


@dataclass(frozen=True, slots=True)
class Gespraech:
    """Ein Gespräch in der Liste; ``titel`` ist der Anfang der ersten Nachricht."""

    id: uuid.UUID
    begonnen_am: datetime
    titel: str | None = field(repr=False)


def _als_text(inhalt: Inhalt) -> str:
    daten: dict[str, Any] = {"text": inhalt.text}
    if inhalt.werkzeuge:
        daten["werkzeuge"] = list(inhalt.werkzeuge)
    if inhalt.vorschlaege:
        daten["vorschlaege"] = [str(v) for v in inhalt.vorschlaege]
    return json.dumps(daten, ensure_ascii=False)


def _oeffne(bund: Schluesselbund, zeile: ChatNachricht) -> Inhalt | None:
    text = lies_text(bund, CHAT_NACHRICHT, _SPALTE, zeile.id, zeile.schluesselversion, zeile.inhalt)
    if text is None or text is NICHT_LESBAR:
        return None
    daten = cast("dict[str, Any]", json.loads(text))
    return Inhalt(
        text=daten["text"],
        werkzeuge=tuple(daten.get("werkzeuge", ())),
        vorschlaege=tuple(uuid.UUID(v) for v in daten.get("vorschlaege", ())),
    )


def _titel(inhalt: Inhalt | None) -> str | None:
    if inhalt is None:
        return None
    text = " ".join(inhalt.text.split())
    return text if len(text) <= _TITEL else text[: _TITEL - 1].rstrip() + "…"


def gespraeche(
    session: Session, person: Person, akte_id: uuid.UUID, bund: Schluesselbund
) -> list[Gespraech]:
    """Gespräche der Person über die Akte, das jüngste zuerst. Das Recht an der Akte prüft der
    Aufrufer."""
    zeilen = session.execute(
        select(ChatGespraech, ChatNachricht)
        .outerjoin(
            ChatNachricht,
            (ChatNachricht.gespraech_id == ChatGespraech.id) & (ChatNachricht.laufnummer == 1),
        )
        .where(
            ChatGespraech.haushalt_id == person.haushalt_id,
            ChatGespraech.akte_id == akte_id,
            ChatGespraech.benutzer_id == person.benutzer_id,
        )
        .order_by(ChatGespraech.begonnen_am.desc(), ChatGespraech.id)
    )
    erste = cast("Iterable[tuple[ChatGespraech, ChatNachricht | None]]", zeilen)
    return [
        Gespraech(g.id, g.begonnen_am, None if n is None else _titel(_oeffne(bund, n)))
        for g, n in erste
    ]


def pruefe_gespraech(
    session: Session, person: Person, akte_id: uuid.UUID, gespraech_id: uuid.UUID
) -> ChatGespraech:
    """Eigenes Gespräch über diese Akte.

    Raises:
        GespraechUnbekanntError: sonst, ohne Unterschied.
    """
    zeile = session.scalars(
        select(ChatGespraech).where(
            ChatGespraech.id == gespraech_id,
            ChatGespraech.haushalt_id == person.haushalt_id,
            ChatGespraech.akte_id == akte_id,
            ChatGespraech.benutzer_id == person.benutzer_id,
        )
    ).one_or_none()
    if zeile is None:
        raise GespraechUnbekanntError(str(gespraech_id))
    return zeile


def nachrichten(
    session: Session, gespraech: ChatGespraech, bund: Schluesselbund
) -> list[Nachricht]:
    zeilen = session.scalars(
        select(ChatNachricht)
        .where(ChatNachricht.gespraech_id == gespraech.id)
        .order_by(ChatNachricht.laufnummer)
    )
    return [
        Nachricht(
            id=z.id,
            rolle=cast("Rolle", z.rolle),
            stand=cast("Stand", z.stand),
            angelegt_am=z.angelegt_am,
            inhalt=_oeffne(bund, z),
            eingabe_token=z.eingabe_token,
            ausgabe_token=z.ausgabe_token,
        )
        for z in zeilen
    ]


def beginne(session: Session, person: Person, akte_id: uuid.UUID) -> ChatGespraech:
    """Neues Gespräch der Person über die Akte."""
    zeile = ChatGespraech(
        haushalt_id=person.haushalt_id, akte_id=akte_id, benutzer_id=person.benutzer_id
    )
    session.add(zeile)
    session.flush()
    return zeile


def speichere(
    session: Session,
    gespraech_id: uuid.UUID,
    bund: Schluesselbund,
    *,
    rolle: Rolle,
    inhalt: Inhalt,
    stand: Stand = "vollstaendig",
    eingabe_token: int | None = None,
    ausgabe_token: int | None = None,
) -> uuid.UUID:
    """Nachricht ans Ende des Gesprächs setzen; gibt ihre ID."""
    letzte = session.scalar(
        select(func.max(ChatNachricht.laufnummer)).where(ChatNachricht.gespraech_id == gespraech_id)
    )
    nachricht_id = uuid.uuid4()
    session.add(
        ChatNachricht(
            id=nachricht_id,
            gespraech_id=gespraech_id,
            laufnummer=(letzte or 0) + 1,
            rolle=rolle,
            inhalt=verschluessele_text(
                bund.dek, CHAT_NACHRICHT, _SPALTE, nachricht_id, bund.version, _als_text(inhalt)
            ),
            schluesselversion=bund.version,
            stand=stand,
            eingabe_token=eingabe_token,
            ausgabe_token=ausgabe_token,
        )
    )
    session.flush()
    return nachricht_id


def loesche(session: Session, gespraech: ChatGespraech) -> None:
    """Gespräch mit allen Nachrichten endgültig löschen."""
    session.execute(delete(ChatGespraech).where(ChatGespraech.id == gespraech.id))


def loesche_alle_der_person(session: Session, benutzer_id: uuid.UUID) -> None:
    """Alle Gespräche einer Person löschen, wenn sie entfernt wird (E-52, E-66)."""
    session.execute(delete(ChatGespraech).where(ChatGespraech.benutzer_id == benutzer_id))


def als_beitraege(bisher: Sequence[Nachricht]) -> list[PersonText | ModellText]:
    """Bisheriges Gespräch für das Modell, nur Text; Zahlen fragt es neu ab (Kap. 11.1).

    Auf eine Nachricht kann eine Antwort fehlen, etwa nach einem Abbruch. Manche Schnittstellen
    verlangen den Wechsel von Person und Modell; aufeinanderfolgende Nachrichten derselben
    Seite werden deshalb zu einer.
    """
    ergebnis: list[PersonText | ModellText] = []
    for nachricht in bisher:
        text = "" if nachricht.inhalt is None else nachricht.inhalt.text.strip()
        if not text:
            continue
        art = PersonText if nachricht.rolle == "person" else ModellText
        letzter = ergebnis[-1] if ergebnis else None
        if letzter is not None and type(letzter) is art:
            ergebnis[-1] = art(f"{letzter.text}\n\n{text}")
        elif letzter is not None or art is PersonText:
            ergebnis.append(art(text))
    return ergebnis


ENTFERNREGISTER.melde_an("verbindlichkeiten.chat", loesche_alle_der_person)
