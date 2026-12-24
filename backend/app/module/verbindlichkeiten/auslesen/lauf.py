# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ein Dokument nach der Freigabe der Person auslesen lassen (Fachkonzept 11.1, E-67).

Der Lauf nutzt Adapter, Adressprüfung und Grenzen des Chats (E-66), ohne Werkzeuge und ohne Daten
der Akte. Eine Freigabe gilt für genau einen Aufruf. Unmittelbar vor dem Senden prüft er Sitzung,
Einrichtung und Recht erneut und schreibt das Senden ins Audit-Log; weicht etwas ab, geht nichts
hinaus. Gespeichert wird erst eine geprüfte Antwort, nie das Dokument oder die rohe Antwort.

Das Protokoll nennt nur Anbieterart, Dauer und Ergebnis.
"""

import asyncio
import logging
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, Final

from sqlalchemy.orm import Session

from app.kern.audit import LESEN, SPRACHMODELL, AuditEintrag
from app.kern.dokumente import Ablage, DokumentBeschaedigtError, DokumentUnbekanntError
from app.kern.dokumente.pdftext import PdfNichtLesbarError
from app.kern.sicherheit import Person, Schluesselbund, person
from app.kern.sprachmodell import (
    ADAPTER,
    AnbieterError,
    Ausgang,
    Fehlerart,
    Grund,
    Schluss,
    TextStueck,
)
from app.module.verbindlichkeiten.akten import (
    AkteUnbekanntError,
    KeinRechtError,
    lies_aktendokument,
    pruefe_recht,
)
from app.module.verbindlichkeiten.auslesen import ablage as ergebnisse
from app.module.verbindlichkeiten.auslesen import anweisung
from app.module.verbindlichkeiten.auslesen.antwort import (
    AntwortUngueltigError,
    belege,
    lies_antwort,
)
from app.module.verbindlichkeiten.auslesen.eingang import (
    Eingang,
    Weise,
    bereite_vor,
    pruefe_anbieter,
)
from app.module.verbindlichkeiten.chat.ablauf import (
    KEIN_RECHT,
    VERWEIGERT,
    BeendetError,
    Zugriff,
    im_thread,
)

_logger = logging.getLogger(__name__)

HOECHSTLAENGE_ANTWORT: Final = 400_000

NICHT_LESBAR: Final = (
    "Die Antwort des Modells hat nicht die verlangte Form. Es wurde nichts übernommen. Versuche es"
    " noch einmal oder wähle ein anderes Modell."
)
ABGESCHNITTEN: Final = (
    "Die Antwort ist nicht vollständig: Das Modell hat seine Höchstlänge erreicht. Es wurde nichts"
    " übernommen."
)
DOKUMENT_FEHLT: Final = "Das Dokument gibt es nicht mehr oder es lässt sich nicht öffnen."
ANDERE_WEISE: Final = (
    "Das Dokument lässt sich nicht so senden, wie du es freigegeben hast. Es wurde nichts gesendet."
    " Lade die Seite neu und gib es noch einmal frei."
)
UNERWARTET: Final = "Das Auslesen ist wegen eines Fehlers abgebrochen."


class _AufgebenError(Exception):
    """Der Lauf endet ohne Ergebnis; die Meldung ist für die Person."""


@dataclass(slots=True)
class Auslesungslauf:
    """Ein Aufruf des Modells für ein freigegebenes Dokument."""

    zugriff: Zugriff
    ausgang: Ausgang
    dateien: Ablage = field(repr=False)
    dokument_id: uuid.UUID
    weise: Weise
    """Was die Person freigegeben hat: der Text, die ganze Datei oder das Bild."""
    ereignisse: asyncio.Queue[dict[str, Any] | None] = field(
        default_factory=asyncio.Queue[dict[str, Any] | None], repr=False
    )

    async def laufe(self) -> None:
        """Dokument lesen, senden, Antwort prüfen, speichern und das Ende melden."""
        beginn = time.monotonic_ns()
        auslesung_id: uuid.UUID | None = None
        meldung: str | None = None
        ergebnis = "ok"
        try:
            auslesung_id = await self._lies_aus()
        except AnbieterError as fehler:
            meldung, ergebnis = str(fehler), fehler.art.value
        except PdfNichtLesbarError as fehler:
            meldung, ergebnis = str(fehler), f"pdf_{fehler.art.value}"
        except (BeendetError, _AufgebenError) as fehler:
            meldung, ergebnis = str(fehler), "beendet"
        except (DokumentUnbekanntError, DokumentBeschaedigtError):
            meldung, ergebnis = DOKUMENT_FEHLT, "dokument"
        except asyncio.CancelledError:
            ergebnis = "abgebrochen"
        except Exception as fehler:
            meldung, ergebnis = UNERWARTET, type(fehler).__name__
        _logger.info(
            "Auslesen: Anbieter %s, Dauer %d ms, Ergebnis %s",
            self.zugriff.ziel.anbieter,
            (time.monotonic_ns() - beginn) // 1_000_000,
            ergebnis,
        )
        self.ereignisse.put_nowait(
            {
                "art": "ende",
                "auslesung_id": None if auslesung_id is None else str(auslesung_id),
                "meldung": meldung,
            }
        )
        self.ereignisse.put_nowait(None)

    async def _lies_aus(self) -> uuid.UUID:
        eingang = await im_thread(self._bereite_vor)
        pruefe_anbieter(eingang, self.zugriff.ziel.anbieter)
        await im_thread(self._gib_frei)
        self.ereignisse.put_nowait({"art": "gesendet"})
        text = await self._frage(eingang)
        return await im_thread(lambda: self._speichere(eingang, text))

    def _oeffne(self, session: Session) -> tuple[Person, Schluesselbund]:
        """Alles aus dem Chat (S2), dazu das Recht zum Bearbeiten."""
        _, bund = self.zugriff.oeffne(session)
        angemeldet = person(session, self.zugriff.benutzer_id)
        try:
            pruefe_recht(session, angemeldet, self.zugriff.akte_id, "bearbeiten")
        except (AkteUnbekanntError, KeinRechtError):
            raise BeendetError(KEIN_RECHT) from None
        return angemeldet, bund

    def _bereite_vor(self) -> Eingang:
        with self.zugriff.fabrik() as session:
            angemeldet, bund = self._oeffne(session)
            dokument, daten = lies_aktendokument(
                session,
                self.dateien,
                haushalt_id=angemeldet.haushalt_id,
                akte_id=self.zugriff.akte_id,
                dek=bund.dek,
                dokument_id=self.dokument_id,
            )
            session.expunge(dokument)
            session.commit()
        eingang = bereite_vor(dokument, daten, ganze_datei=self.weise == "pdf")
        if eingang.weise != self.weise:
            raise _AufgebenError(ANDERE_WEISE)
        return eingang

    def _gib_frei(self) -> None:
        """Letzte Prüfung vor dem Senden, in einer Transaktion mit dem Audit-Log (S3)."""
        with self.zugriff.fabrik() as session:
            angemeldet, _ = self._oeffne(session)
            session.add(
                AuditEintrag(
                    haushalt_id=angemeldet.haushalt_id,
                    benutzer_id=angemeldet.benutzer_id,
                    zugang=SPRACHMODELL,
                    entitaet_typ="dokument",
                    entitaet_id=self.dokument_id,
                    aktion=LESEN,
                )
            )
            session.commit()

    async def _frage(self, eingang: Eingang) -> str:
        ziel = self.zugriff.ziel
        stuecke: list[str] = []
        zeichen = 0
        async with self.ausgang.verbinde() as leitung:
            antwort = ADAPTER[ziel.anbieter].antworte(
                leitung, ziel, anweisung=anweisung(), beitraege=[eingang.beitrag()]
            )
            async with aclosing(antwort) as strom:
                async for ereignis in strom:
                    match ereignis:
                        case TextStueck(text=text):
                            zeichen += len(text)
                            if zeichen > HOECHSTLAENGE_ANTWORT:
                                raise AnbieterError(Fehlerart.GROESSE)
                            stuecke.append(text)
                        case Schluss(grund=grund):
                            self._pruefe_ende(grund)
                            return "".join(stuecke)
        raise AnbieterError(Fehlerart.ANTWORT)

    @staticmethod
    def _pruefe_ende(grund: Grund) -> None:
        if grund is Grund.VERWEIGERT:
            raise _AufgebenError(VERWEIGERT)
        if grund is Grund.LAENGE:
            raise _AufgebenError(ABGESCHNITTEN)
        if grund is not Grund.FERTIG:
            raise _AufgebenError(NICHT_LESBAR)

    def _speichere(self, eingang: Eingang, text: str) -> uuid.UUID:
        try:
            auslesung = lies_antwort(text, eingang.seiten)
        except AntwortUngueltigError:
            raise _AufgebenError(NICHT_LESBAR) from None
        with self.zugriff.fabrik() as session:
            angemeldet, bund = self._oeffne(session)
            # Das Dokument kann inzwischen gelöscht sein; dann gibt es nichts zu prüfen.
            lies_aktendokument(
                session,
                self.dateien,
                haushalt_id=angemeldet.haushalt_id,
                akte_id=self.zugriff.akte_id,
                dek=bund.dek,
                dokument_id=self.dokument_id,
            )
            try:
                auslesung_id = ergebnisse.speichere(
                    session,
                    angemeldet,
                    bund,
                    akte_id=self.zugriff.akte_id,
                    dokument_id=self.dokument_id,
                    ergebnis=ergebnisse.Ergebnis(
                        auslesung=auslesung, belege=belege(auslesung, eingang.texte)
                    ),
                )
            except ergebnisse.ErgebnisZuGrossError:
                raise _AufgebenError(NICHT_LESBAR) from None
            session.commit()
            return auslesung_id
