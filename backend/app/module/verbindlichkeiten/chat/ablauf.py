# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine Antwort des Modells im Chat, mit ihren Werkzeugrunden (Fachkonzept 11.1, E-66).

Der Lauf ist eine eigene Aufgabe neben der Anfrage des Browsers. Er schreibt Ereignisse in eine
Warteschlange, aus der die Route den Datenstrom macht. Bricht die Person ab oder verliert der
Browser die Verbindung, bricht die Route die Aufgabe ab: Die Verbindung zum Anbieter endet
sofort, und der bis dahin empfangene Text bleibt als ``abgebrochen`` im Verlauf.

Vor jeder Anfrage an den Anbieter und vor jedem Werkzeugaufruf prüft ``Zugriff`` in der
Datenbank, ob Sitzung, Einrichtung, Schlüsselversion und das Recht an der Akte noch bestehen;
beim Werkzeug in derselben Transaktion, in der es läuft (S2). Datenbankarbeit läuft in einem
eigenen Thread, damit sie andere Anfragen nicht aufhält.

Das Protokoll nennt nur Anbieterart, Dauer und Ergebnis.
"""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, Final

from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.mcp import (
    REGISTER,
    Aufruf,
    EingabeAbgelehntError,
    NichtGefundenError,
    Werkzeugregister,
)
from app.kern.mcp.ausfuehrung import (
    FEHLGESCHLAGEN,
    NICHT_GEFUNDEN,
    UNBEKANNT,
    UNGUELTIG,
    UngueltigeEingabeError,
    fuehre_aus,
)
from app.kern.sicherheit import (
    Person,
    Schluesselbund,
    dek_der_sitzung,
    jetzt,
    pruefe_sitzung,
    schluesselbund_des_benutzers,
    sprachmodell_der_person,
)
from app.kern.sprachmodell import (
    ADAPTER,
    AnbieterError,
    Ausgang,
    Ergebnisse,
    Fehlerart,
    Grund,
    Leitung,
    ModellText,
    PersonText,
    Schluss,
    TextStueck,
    Werkzeugangabe,
    Werkzeugaufruf,
    Werkzeugergebnis,
    Ziel,
)
from app.kern.sprachmodell.einrichtung import SchluesselNichtLesbarError, ziel_der_person
from app.kern.sprachmodell.gespraech import Beitrag
from app.kern.web import Stammdaten
from app.module.verbindlichkeiten.akten import stufe
from app.module.verbindlichkeiten.chat import verlauf, werkzeuge
from app.module.verbindlichkeiten.chat.verlauf import HOECHSTLAENGE_ANTWORT, Inhalt, Stand
from app.module.verbindlichkeiten.db import Akte

_logger = logging.getLogger(__name__)

# Produkteinstellungen aus Kap. 11.1, keine Rechtsregeln.
HOECHSTENS_RUNDEN: Final = 10
HOECHSTENS_JE_RUNDE: Final = 20

SITZUNG_BEENDET: Final = "Deine Sitzung ist beendet. Melde dich neu an."
EINRICHTUNG_GEAENDERT: Final = "Der Chat wurde inzwischen ausgeschaltet oder geändert."
KEIN_RECHT: Final = "Diese Akte darfst du nicht mehr mit einem Sprachmodell besprechen."
ZU_VIELE_RUNDEN: Final = (
    "Das Modell hat zu viele Abfragen gestellt, ohne zu antworten. Stelle die Frage enger."
)
ABGESCHNITTEN: Final = (
    "Die Antwort ist nicht vollständig: Das Modell hat seine Höchstlänge erreicht."
)
VERWEIGERT: Final = "Das Modell hat die Antwort verweigert."
LEER: Final = "Das Modell hat nichts geantwortet. Versuche es noch einmal."
UNERWARTET: Final = "Die Antwort ist wegen eines Fehlers abgebrochen."
# Für das Modell, nicht für die Person.
RUNDEN_AUFGEBRAUCHT: Final = (
    "Höchstzahl der Abfragen für diese Nachricht erreicht. Antworte jetzt mit dem, was du hast,"
    " und benenne, was fehlt."
)


class BeendetError(Exception):
    """Der Zugriff gilt nicht mehr; die Meldung ist für die Person."""


class _AufgebenError(Exception):
    """Die Antwort endet ohne Schluss des Modells; Stand und Meldung für die Person."""

    def __init__(self, stand: Stand, meldung: str) -> None:
        super().__init__(meldung)
        self.stand: Stand = stand


@dataclass(frozen=True, slots=True)
class Zugriff:
    """Womit ein Lauf arbeitet: Sitzung der Person, ihre Einrichtung und eine Akte."""

    fabrik: sessionmaker[Session]
    stammdaten: Stammdaten
    benutzer_id: uuid.UUID
    akte_id: uuid.UUID
    ziel: Ziel
    token: str = field(repr=False)
    register: Werkzeugregister = REGISTER

    def _bund(self, session: Session) -> Schluesselbund:
        """Schlüsselbund der noch gültigen Sitzung. ``pruefe_sitzung`` lässt nur die aktuelle
        Schlüsselversion zu und hält das Entfernen einer Person bis zum Ende der Transaktion
        auf (E-52)."""
        sitzung = pruefe_sitzung(session, token=self.token, zeitpunkt=jetzt())
        if sitzung is None or sitzung.benutzer_id != self.benutzer_id:
            session.commit()  # eine veraltete Sitzung bleibt gelöscht
            raise BeendetError(SITZUNG_BEENDET)
        handle_als(session, self.benutzer_id)
        return schluesselbund_des_benutzers(
            session, self.benutzer_id, dek_der_sitzung(sitzung, self.token)
        )

    def _oeffne(self, session: Session) -> tuple[Person, Schluesselbund]:
        """Sitzung, Einrichtung, Schlüsselversion und Recht an der Akte prüfen (S2).

        Raises:
            BeendetError: wenn eines davon nicht mehr gilt.
        """
        bund = self._bund(session)
        try:
            ziel = ziel_der_person(session, self.benutzer_id, bund)
        except SchluesselNichtLesbarError:
            ziel = None
        if ziel != self.ziel:
            raise BeendetError(EINRICHTUNG_GEAENDERT)
        person = sprachmodell_der_person(session, self.benutzer_id)
        if stufe(session, person, self.akte_id) is None:
            raise BeendetError(KEIN_RECHT)
        return person, bund

    def pruefe(self) -> None:
        """Vor einer Anfrage an den Anbieter."""
        with self.fabrik() as session:
            self._oeffne(session)
            session.commit()

    def rufe_auf(self, name: str, argumente: dict[str, Any]) -> tuple[str, tuple[uuid.UUID, ...]]:
        """Ein Werkzeug für die Akte des Gesprächs; gibt die Antwort als JSON und die IDs
        angelegter Vorschläge. Prüfung, Ausführung und Audit-Log sind eine Transaktion."""
        with self.fabrik() as session:
            person, bund = self._oeffne(session)
            werkzeug = self.register.werkzeug(name)
            if werkzeug is None:
                raise NichtGefundenError
            akte = session.get_one(Akte, self.akte_id)
            gebunden = werkzeuge.binde(
                werkzeug, argumente, akte_id=akte.id, glaeubiger_id=akte.glaeubiger_id
            )
            aufruf = Aufruf(person=person, schluesselbund=bund, stammdaten=self.stammdaten)
            ausgefuehrt = fuehre_aus(session, self.register, aufruf, name, gebunden)
            session.commit()
        return (
            json.dumps(ausgefuehrt.antwort, ensure_ascii=False),
            tuple(a.entitaet_id for a in ausgefuehrt.angelegt),
        )

    def speichere_antwort(
        self,
        gespraech_id: uuid.UUID,
        inhalt: Inhalt,
        stand: Stand,
        eingabe_token: int | None,
        ausgabe_token: int | None,
    ) -> uuid.UUID | None:
        """Antwort in den Verlauf; ``None``, wenn es das Gespräch oder die Sitzung nicht mehr
        gibt. Ohne gültige Sitzung fehlt der Schlüssel des Haushalts."""
        with self.fabrik() as session:
            try:
                bund = self._bund(session)
                person = sprachmodell_der_person(session, self.benutzer_id)
                verlauf.pruefe_gespraech(session, person, self.akte_id, gespraech_id)
            except (BeendetError, verlauf.GespraechUnbekanntError):
                return None
            nachricht_id = verlauf.speichere(
                session,
                gespraech_id,
                bund,
                rolle="modell",
                inhalt=inhalt,
                stand=stand,
                eingabe_token=eingabe_token,
                ausgabe_token=ausgabe_token,
            )
            session.commit()
            return nachricht_id


async def _im_thread[T](arbeit: Callable[[], T]) -> T:
    """Datenbankarbeit in einem Thread. Ein Abbruch wartet auf ihr Ende: Eine Transaktion lässt
    sich nicht mittendrin verlassen, und ein angelegter Vorschlag gehört in den Verlauf."""
    aufgabe = asyncio.ensure_future(asyncio.to_thread(arbeit))
    try:
        return await asyncio.shield(aufgabe)
    except asyncio.CancelledError:
        await asyncio.wait([aufgabe])
        raise


@dataclass(slots=True)
class Lauf:
    """Eine Antwort des Modells auf die letzte Nachricht im Gespräch."""

    zugriff: Zugriff
    ausgang: Ausgang
    gespraech_id: uuid.UUID
    beitraege: Sequence[PersonText | ModellText] = field(repr=False)
    anweisung: str = field(repr=False)
    ereignisse: asyncio.Queue[dict[str, Any] | None] = field(
        default_factory=asyncio.Queue[dict[str, Any] | None], repr=False
    )
    """Was die Oberfläche fortlaufend sieht; ``None`` ist das Ende."""
    _text: list[str] = field(default_factory=list[str], repr=False)
    _zeichen: int = 0
    _werkzeuge: dict[str, None] = field(default_factory=dict[str, None])
    _vorschlaege: list[uuid.UUID] = field(default_factory=list[uuid.UUID])
    _eingabe_token: int | None = None
    _ausgabe_token: int | None = None

    async def laufe(self) -> None:
        """Bis zum Ende antworten, die Antwort speichern und das Ende melden."""
        beginn = time.monotonic_ns()
        stand: Stand = "vollstaendig"
        meldung: str | None = None
        ergebnis = "ok"
        try:
            async with self.ausgang.verbinde() as leitung:
                await self._antworte(leitung)
        except AnbieterError as fehler:
            stand, meldung, ergebnis = "fehlgeschlagen", str(fehler), fehler.art.value
        except _AufgebenError as fehler:
            stand, meldung, ergebnis = fehler.stand, str(fehler), "unvollstaendig"
        except BeendetError as fehler:
            stand, meldung, ergebnis = "abgebrochen", str(fehler), "beendet"
        except asyncio.CancelledError:
            stand, ergebnis = "abgebrochen", "abgebrochen"
        except Exception as fehler:
            stand, meldung, ergebnis = "fehlgeschlagen", UNERWARTET, type(fehler).__name__
        _logger.info(
            "Chat: Anbieter %s, Dauer %d ms, Ergebnis %s",
            self.zugriff.ziel.anbieter,
            (time.monotonic_ns() - beginn) // 1_000_000,
            ergebnis,
        )
        nachricht_id = None
        try:
            nachricht_id = await _im_thread(lambda: self._speichere(stand))
        except Exception as fehler:
            _logger.error("Chat: Antwort nicht gespeichert, %s", type(fehler).__name__)
        finally:
            self.ereignisse.put_nowait(
                {
                    "art": "ende",
                    "stand": stand,
                    "nachricht_id": None if nachricht_id is None else str(nachricht_id),
                    "eingabe_token": self._eingabe_token,
                    "ausgabe_token": self._ausgabe_token,
                    "meldung": meldung,
                }
            )
            self.ereignisse.put_nowait(None)

    def _speichere(self, stand: Stand) -> uuid.UUID | None:
        return self.zugriff.speichere_antwort(
            self.gespraech_id,
            Inhalt("".join(self._text), tuple(self._werkzeuge), tuple(self._vorschlaege)),
            stand,
            self._eingabe_token,
            self._ausgabe_token,
        )

    async def _antworte(self, leitung: Leitung) -> None:
        angaben = werkzeuge.angaben(self.zugriff.register)
        beitraege: list[Beitrag] = list(self.beitraege)
        # Nach der letzten Runde darf das Modell noch einmal antworten, aber nichts abfragen.
        for runde in range(1, HOECHSTENS_RUNDEN + 3):
            await _im_thread(self.zugriff.pruefe)
            schluss = await self._schritt(leitung, beitraege, angaben)
            if schluss.grund is not Grund.WERKZEUGE:
                self._pruefe_ende(schluss.grund)
                return
            erlaubt = runde <= HOECHSTENS_RUNDEN
            ergebnisse = [
                await self._rufe_auf(aufruf, erlaubt=erlaubt and nummer < HOECHSTENS_JE_RUNDE)
                for nummer, aufruf in enumerate(schluss.aufrufe)
            ]
            beitraege += [schluss.schritt, Ergebnisse(tuple(ergebnisse))]
        raise _AufgebenError("fehlgeschlagen", ZU_VIELE_RUNDEN)

    def _pruefe_ende(self, grund: Grund) -> None:
        if grund is Grund.VERWEIGERT:
            raise _AufgebenError("fehlgeschlagen", VERWEIGERT)
        if grund is Grund.LAENGE:
            raise _AufgebenError("abgebrochen", ABGESCHNITTEN)
        if not "".join(self._text).strip():
            raise _AufgebenError("fehlgeschlagen", LEER)

    async def _schritt(
        self, leitung: Leitung, beitraege: Sequence[Beitrag], angaben: Sequence[Werkzeugangabe]
    ) -> Schluss:
        ziel = self.zugriff.ziel
        antwort = ADAPTER[ziel.anbieter].antworte(
            leitung, ziel, anweisung=self.anweisung, beitraege=beitraege, werkzeuge=angaben
        )
        neuer_schritt = bool(self._text)
        async with aclosing(antwort) as strom:
            async for ereignis in strom:
                if isinstance(ereignis, Schluss):
                    self._zaehle(ereignis)
                    return ereignis
                self._nimm(ereignis, absatz=neuer_schritt)
                neuer_schritt = False
        raise AnbieterError(Fehlerart.ANTWORT)

    def _nimm(self, stueck: TextStueck, *, absatz: bool) -> None:
        text = f"\n\n{stueck.text}" if absatz else stueck.text
        self._zeichen += len(text)
        if self._zeichen > HOECHSTLAENGE_ANTWORT:
            raise AnbieterError(Fehlerart.GROESSE)
        self._text.append(text)
        self.ereignisse.put_nowait({"art": "text", "text": text})

    def _zaehle(self, schluss: Schluss) -> None:
        """Token aller Schritte zusammen, soweit der Anbieter sie meldet."""
        if schluss.eingabe_token is not None:
            self._eingabe_token = (self._eingabe_token or 0) + schluss.eingabe_token
        if schluss.ausgabe_token is not None:
            self._ausgabe_token = (self._ausgabe_token or 0) + schluss.ausgabe_token

    async def _rufe_auf(self, aufruf: Werkzeugaufruf, *, erlaubt: bool) -> Werkzeugergebnis:
        """Ein Werkzeugaufruf; ein Fehlschlag geht als Meldung ans Modell, wie über MCP."""

        def ergebnis(text: str, *, fehler: bool = True) -> Werkzeugergebnis:
            return Werkzeugergebnis(aufruf.kennung, aufruf.name, text, fehler)

        if not erlaubt:
            return ergebnis(RUNDEN_AUFGEBRAUCHT)
        if aufruf.name not in werkzeuge.ANGEBOTEN:
            return ergebnis(UNBEKANNT)
        argumente = aufruf.argumente
        if argumente is None:
            return ergebnis(UNGUELTIG)
        self._werkzeuge[aufruf.name] = None
        self.ereignisse.put_nowait({"art": "werkzeug", "name": aufruf.name})

        def arbeit() -> str:
            text, vorschlaege = self.zugriff.rufe_auf(aufruf.name, argumente)
            self._vorschlaege.extend(vorschlaege)
            return text

        bisher = len(self._vorschlaege)
        try:
            text = await _im_thread(arbeit)
        except (BeendetError, asyncio.CancelledError):
            raise
        except NichtGefundenError:
            return ergebnis(NICHT_GEFUNDEN)
        except UngueltigeEingabeError:
            return ergebnis(UNGUELTIG)
        except EingabeAbgelehntError as fehler:
            return ergebnis(str(fehler))
        except Exception:
            return ergebnis(FEHLGESCHLAGEN)
        for vorschlag_id in self._vorschlaege[bisher:]:
            self.ereignisse.put_nowait({"art": "vorschlag", "vorschlag_id": str(vorschlag_id)})
        return ergebnis(text, fehler=False)
