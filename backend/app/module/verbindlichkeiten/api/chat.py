# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat in der Akte (Fachkonzept 11.1, E-66; M9d): Verlauf, Nachricht senden, abbrechen.

Den Verlauf sieht und löscht eine Person, solange sie die Akte sieht, auch wenn ihr die Erlaubnis
des Eigentümers fehlt; senden kann sie dann nicht. Eine Antwort läuft als Datenstrom ein
(``text/event-stream``). Abbrechen heißt: Der Browser schließt die Verbindung; dann endet auch
die Anfrage beim Anbieter.

nginx reicht den Datenstrom wegen ``X-Accel-Buffering: no`` ohne Zwischenspeicher weiter, Caddy
wegen des Medientyps. Solange das Modell nichts sagt, hält ein Lebenszeichen die Verbindung offen
(nginx schließt sie sonst nach 120 Sekunden).
"""

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Final, Literal, Protocol, override

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import Receive, Scope, Send

from app.kern.mcp.ausfuehrung import ABGRENZUNG
from app.kern.sicherheit import (
    ChatEinrichtung,
    Person,
    schluesselbund_des_benutzers,
    sprachmodell_der_person,
)
from app.kern.web import AngemeldetAbh, PersonAbh, Sitzung, StammdatenAbh
from app.kern.web.abhaengigkeiten import Angemeldet
from app.kern.web.chat import KEIN_MODELL, AusgangAbh, ZielAbh
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import AkteUnbekanntError, pruefe_recht, stufe
from app.module.verbindlichkeiten.chat import anweisung, verlauf
from app.module.verbindlichkeiten.chat.ablauf import Lauf, Zugriff
from app.module.verbindlichkeiten.chat.verlauf import (
    HOECHSTLAENGE_FRAGE,
    GespraechUnbekanntError,
    Inhalt,
    Nachricht,
    Rolle,
    Stand,
)

router = APIRouter(
    prefix="/api/verbindlichkeiten/akten/{akte_id}/chat", tags=["verbindlichkeiten", "chat"]
)

NICHT_ERLAUBT: Final = (
    "Wem die Akte gehört, hat nicht erlaubt, dass andere sie mit einem Sprachmodell besprechen."
)
LAEUFT_NOCH: Final = "Es läuft noch eine Antwort. Warte, bis sie fertig ist, oder brich sie ab."
LEBENSZEICHEN_NACH: Final = 15
# So lange wartet eine neue Nachricht auf das Ende einer gerade abgebrochenen Antwort.
WARTEN_AUF_ABBRUCH: Final = 3


class GespraechAusgabe(BaseModel):
    id: uuid.UUID
    begonnen_am: datetime
    titel: str | None = Field(
        description="Anfang der ersten Nachricht; null, wenn sie sich nicht lesen lässt."
    )


class ChatStand(BaseModel):
    """Was die Oberfläche braucht, bevor jemand etwas schreibt."""

    eingerichtet: bool = Field(description="Der eigene Chat ist an und hat ein Modell.")
    modell: str | None
    erlaubt: bool = Field(
        description="Die Person darf die Akte mit einem Sprachmodell besprechen (E-66)."
    )
    abgrenzung: str = Field(description="Hinweis zur Abgrenzung, wie beim MCP-Server (P-09).")
    gespraeche: list[GespraechAusgabe]


class NachrichtAusgabe(BaseModel):
    id: uuid.UUID
    rolle: Rolle
    stand: Stand
    angelegt_am: datetime
    text: str | None = Field(description="Null, wenn sich die Nachricht nicht lesen lässt.")
    werkzeuge: list[str] = Field(description="Namen der Werkzeuge, die das Modell aufrief.")
    vorschlaege: list[uuid.UUID]
    eingabe_token: int | None
    ausgabe_token: int | None


class NachrichtEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=HOECHSTLAENGE_FRAGE)
    ] = Field(repr=False)
    gespraech_id: uuid.UUID | None = Field(
        default=None, description="Ohne Angabe beginnt ein neues Gespräch."
    )


class ChatBeginn(BaseModel):
    """Erstes Ereignis: Die Nachricht ist gespeichert."""

    art: Literal["beginn"]
    gespraech_id: uuid.UUID
    nachricht_id: uuid.UUID


class ChatText(BaseModel):
    """Nächstes Stück der Antwort."""

    art: Literal["text"]
    text: str


class ChatWerkzeug(BaseModel):
    """Das Modell fragt Daten der Akte ab."""

    art: Literal["werkzeug"]
    name: str


class ChatVorschlag(BaseModel):
    """Das Modell hat einen Vorschlag angelegt; er wirkt erst, wenn die Person ihn übernimmt."""

    art: Literal["vorschlag"]
    vorschlag_id: uuid.UUID


class ChatEnde(BaseModel):
    """Letztes Ereignis. ``nachricht_id`` ist null, wenn die Antwort nicht gespeichert ist."""

    art: Literal["ende"]
    stand: Stand
    nachricht_id: uuid.UUID | None
    eingabe_token: int | None
    ausgabe_token: int | None
    meldung: str | None = Field(description="Warum die Antwort nicht vollständig ist.")


class ChatEreignis(
    RootModel[
        Annotated[
            ChatBeginn | ChatText | ChatWerkzeug | ChatVorschlag | ChatEnde,
            Field(discriminator="art"),
        ]
    ]
):
    """Ein Ereignis des Datenstroms, je eine Zeile ``data:``."""


class Laufende:
    """Höchstens eine laufende Antwort je Person. Das Backend läuft in einem Prozess, deshalb
    genügt der Speicher."""

    def __init__(self) -> None:
        self._ende: dict[uuid.UUID, asyncio.Event] = {}

    async def beginne(self, benutzer_id: uuid.UUID) -> None:
        """Platz belegen; auf eine gerade abgebrochene Antwort kurz warten.

        Raises:
            TimeoutError: wenn die andere Antwort weiterläuft.
        """
        async with asyncio.timeout(WARTEN_AUF_ABBRUCH):
            while (ende := self._ende.get(benutzer_id)) is not None:
                await ende.wait()
        self._ende[benutzer_id] = asyncio.Event()

    def belegt(self) -> bool:
        """Ob irgendeine Antwort läuft; für Tests."""
        return bool(self._ende)

    def beende(self, benutzer_id: uuid.UUID) -> None:
        self._ende.pop(benutzer_id).set()


LAUFENDE: Final = Laufende()


class Laeufer(Protocol):
    """Was hinter einem Datenstrom läuft: eine Antwort im Chat oder das Auslesen eines Schreibens
    (E-67)."""

    @property
    def ereignisse(self) -> asyncio.Queue[dict[str, Any] | None]: ...

    async def laufe(self) -> None: ...


class Datenstrom(StreamingResponse):
    """Antwort als Datenstrom; endet die Verbindung zum Browser, endet auch der Lauf.

    Der Lauf beginnt erst mit dem Senden der Antwort und gehört ihr: Wie auch immer das Senden
    endet, danach ist er abgebrochen oder fertig, und der Platz der Person ist frei.
    """

    media_type = "text/event-stream"

    def __init__(self, lauf: Laeufer, beginn: dict[str, Any], danach: Callable[[], None]) -> None:
        super().__init__(
            self._zeilen(lauf, beginn),
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
        self._lauf = lauf
        self._danach = danach

    @staticmethod
    async def _zeilen(lauf: Laeufer, beginn: dict[str, Any]) -> AsyncGenerator[str]:
        ereignis: dict[str, Any] | None = beginn
        while ereignis is not None:
            yield f"data: {json.dumps(ereignis, ensure_ascii=False)}\n\n"
            while True:
                try:
                    async with asyncio.timeout(LEBENSZEICHEN_NACH):
                        ereignis = await lauf.ereignisse.get()
                    break
                except TimeoutError:
                    yield ": wartet\n\n"

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        aufgabe = asyncio.create_task(self._lauf.laufe())
        aufgabe.add_done_callback(lambda _: self._danach())
        _AUFGABEN.add(aufgabe)
        aufgabe.add_done_callback(_AUFGABEN.discard)
        try:
            await super().__call__(scope, receive, send)
        finally:
            aufgabe.cancel()


# Die Ereignisschleife hält Aufgaben nur schwach; ein abgebrochener Lauf speichert noch.
_AUFGABEN: Final[set[asyncio.Task[None]]] = set()


@contextmanager
def _nicht_gefunden() -> Generator[None]:
    try:
        yield
    except (AkteUnbekanntError, GespraechUnbekanntError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.") from None


def sprachmodell_erlaubt(session: Session, person: Person, akte_id: uuid.UUID) -> bool:
    fuer_modell = sprachmodell_der_person(session, person.benutzer_id)
    return stufe(session, fuer_modell, akte_id) is not None


def _ausgabe(nachricht: Nachricht) -> NachrichtAusgabe:
    inhalt = nachricht.inhalt
    return NachrichtAusgabe(
        id=nachricht.id,
        rolle=nachricht.rolle,
        stand=nachricht.stand,
        angelegt_am=nachricht.angelegt_am,
        text=None if inhalt is None else inhalt.text,
        werkzeuge=[] if inhalt is None else list(inhalt.werkzeuge),
        vorschlaege=[] if inhalt is None else list(inhalt.vorschlaege),
        eingabe_token=nachricht.eingabe_token,
        ausgabe_token=nachricht.ausgabe_token,
    )


@router.get("")
def stand(
    akte_id: uuid.UUID, session: Sitzung, anmeldung: AngemeldetAbh, person: PersonAbh
) -> ChatStand:
    """Einrichtung, Erlaubnis und eigene Gespräche zur Akte; ohne Verbindung nach außen."""
    with _nicht_gefunden():
        pruefe_recht(session, person, akte_id, "lesen")
    einrichtung = session.get(ChatEinrichtung, person.benutzer_id)
    modell = None if einrichtung is None else einrichtung.modell
    bund = schluesselbund_des_benutzers(session, person.benutzer_id, anmeldung.dek)
    return ChatStand(
        eingerichtet=modell is not None,
        modell=modell,
        erlaubt=sprachmodell_erlaubt(session, person, akte_id),
        abgrenzung=ABGRENZUNG,
        gespraeche=[
            GespraechAusgabe(id=g.id, begonnen_am=g.begonnen_am, titel=g.titel)
            for g in verlauf.gespraeche(session, person, akte_id, bund)
        ],
    )


@router.get("/{gespraech_id}")
def lies_gespraech(
    akte_id: uuid.UUID,
    gespraech_id: uuid.UUID,
    session: Sitzung,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
) -> list[NachrichtAusgabe]:
    """Nachrichten eines eigenen Gesprächs."""
    with _nicht_gefunden():
        pruefe_recht(session, person, akte_id, "lesen")
        gespraech = verlauf.pruefe_gespraech(session, person, akte_id, gespraech_id)
    bund = schluesselbund_des_benutzers(session, person.benutzer_id, anmeldung.dek)
    return [_ausgabe(n) for n in verlauf.nachrichten(session, gespraech, bund)]


@router.delete("/{gespraech_id}", status_code=status.HTTP_204_NO_CONTENT)
def loesche_gespraech(
    akte_id: uuid.UUID, gespraech_id: uuid.UUID, session: Sitzung, person: PersonAbh
) -> None:
    """Eigenes Gespräch endgültig löschen."""
    with _nicht_gefunden():
        pruefe_recht(session, person, akte_id, "lesen")
        verlauf.loesche(session, verlauf.pruefe_gespraech(session, person, akte_id, gespraech_id))


def _nimm_an(
    fabrik: sessionmaker[Session],
    person: Person,
    anmeldung: Angemeldet,
    akte_id: uuid.UUID,
    eingabe: NachrichtEingabe,
) -> tuple[uuid.UUID, uuid.UUID, list[Nachricht]]:
    """Rechte prüfen und die Nachricht speichern; gibt Gespräch, Nachricht und alles bisher."""
    with fabrik() as session, session.begin(), _nicht_gefunden():
        pruefe_recht(session, person, akte_id, "lesen")
        if not sprachmodell_erlaubt(session, person, akte_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, NICHT_ERLAUBT)
        bund = schluesselbund_des_benutzers(session, person.benutzer_id, anmeldung.dek)
        if eingabe.gespraech_id is None:
            gespraech = verlauf.beginne(session, person, akte_id)
        else:
            gespraech = verlauf.pruefe_gespraech(session, person, akte_id, eingabe.gespraech_id)
        nachricht_id = verlauf.speichere(
            session, gespraech.id, bund, rolle="person", inhalt=Inhalt(eingabe.text)
        )
        return gespraech.id, nachricht_id, verlauf.nachrichten(session, gespraech, bund)


@router.post(
    "/nachrichten",
    status_code=status.HTTP_200_OK,
    response_class=Datenstrom,
    responses={status.HTTP_200_OK: {"model": ChatEreignis}},
)
async def sende(
    akte_id: uuid.UUID,
    eingabe: NachrichtEingabe,
    request: Request,
    anmeldung: AngemeldetAbh,
    person: PersonAbh,
    ziel: ZielAbh,
    ausgang: AusgangAbh,
    stammdaten: StammdatenAbh,
) -> Datenstrom:
    """Nachricht senden; die Antwort des Modells läuft als Datenstrom ein.

    ``ZielAbh`` hat die Datenbankverbindung der Anfrage schon zurückgegeben; alles Weitere läuft
    in eigenen, kurzen Transaktionen.
    """
    if not ziel.modell:
        raise HTTPException(status.HTTP_409_CONFLICT, KEIN_MODELL)
    fabrik: sessionmaker[Session] = request.app.state.sitzungen
    benutzer_id = person.benutzer_id
    try:
        await LAUFENDE.beginne(benutzer_id)
    except TimeoutError:
        raise HTTPException(status.HTTP_409_CONFLICT, LAEUFT_NOCH) from None
    try:
        gespraech_id, nachricht_id, bisher = await asyncio.to_thread(
            _nimm_an, fabrik, person, anmeldung, akte_id, eingabe
        )
        lauf = Lauf(
            zugriff=Zugriff(
                fabrik=fabrik,
                stammdaten=stammdaten,
                benutzer_id=benutzer_id,
                akte_id=akte_id,
                ziel=ziel,
                token=anmeldung.token,
            ),
            ausgang=ausgang,
            gespraech_id=gespraech_id,
            beitraege=verlauf.als_beitraege(bisher),
            anweisung=anweisung(heute()),
        )
    except BaseException:
        LAUFENDE.beende(benutzer_id)
        raise
    return Datenstrom(
        lauf,
        {"art": "beginn", "gespraech_id": str(gespraech_id), "nachricht_id": str(nachricht_id)},
        lambda: LAUFENDE.beende(benutzer_id),
    )
