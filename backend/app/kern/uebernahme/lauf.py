# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ablauf einer Übernahme: Probelauf oder echter Lauf (Fachkonzept Kap. 8, E-63).

1. Archiv öffnen und prüfen (``archiv.py``), dann ``paket.json`` gegen Rahmen und Abschnitte
   und die Verweise auf Dateien (``paket.py``). Verletzt das Paket eine Regel, bricht der Lauf
   ab, bevor irgendetwas geschrieben ist.
2. Die Abschnitte in der Reihenfolge ihres Registers, je Abschnitt die Einheiten in der
   Reihenfolge des Pakets. Je Einheit eine Transaktion: Scheitert eine Einheit, bleiben die
   übrigen. Zu Beginn jeder Transaktion handelt der übernehmende Benutzer (Audit-Log, E-55).
3. Der Probelauf macht dieselben Prüfungen und schreibt nichts: Alle Einheiten laufen in einer
   Transaktion, jede in einem eigenen Sicherungspunkt, damit spätere Abschnitte frühere sehen,
   etwa Akten ihre Gläubiger. Zurückgestellte Prüfungen und die Trigger des Audit-Logs feuern
   am Ende jeder Einheit wie bei einem Commit; am Ende rollt der Kern alles zurück. Dokumente
   werden verschlüsselt, aber nicht in die Ablage geschrieben.

Gründe im Bericht stammen aus ``EinheitGescheitertError`` der Module. Für jeden anderen Fehler
nennt der Bericht nur SQLSTATE und Regel der Datenbank oder die Art des Fehlers, nie dessen Text:
Das DETAIL von PostgreSQL kann ganze Zeilen enthalten (CLAUDE.md, Logs).
"""

import logging
import uuid
from collections.abc import Callable
from typing import IO, Any, Final

import psycopg
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.dokumente import Ablage
from app.kern.sicherheit.modelle import Benutzer
from app.kern.sicherheit.schluesselbund import schluesselbund
from app.kern.uebernahme.archiv import GRENZEN, Archiv, Grenzen
from app.kern.uebernahme.bericht import (
    Ausgang,
    Bericht,
    Meldung,
    PaketAbgelehntError,
    Zaehler,
)
from app.kern.uebernahme.kontext import PROBEABLAGE, EinheitGescheitertError, Kontext
from app.kern.uebernahme.paket import pruefe_paket
from app.kern.uebernahme.register import REGISTER, Abschnitt, Abschnittsregister, Einheit

_LOG: Final = logging.getLogger(__name__)


def _grund(fehler: Exception) -> str:
    """Grund eines Fehlers ohne Inhalte."""
    if isinstance(fehler, EinheitGescheitertError):
        return fehler.grund if fehler.stelle is None else f"{fehler.stelle}: {fehler.grund}"
    ursprung = fehler.orig if isinstance(fehler, DBAPIError) else fehler
    if isinstance(ursprung, psycopg.Error) and ursprung.sqlstate:
        regel = ursprung.diag.constraint_name
        return f"Die Datenbank lehnt ab (SQLSTATE {ursprung.sqlstate}" + (
            f", Regel {regel})." if regel else ")."
        )
    return f"Unerwarteter Fehler ({type(fehler).__name__})."


def _pruefe_aufgeschobene(session: Session) -> None:
    """Zurückgestellte Prüfungen jetzt auslösen wie ein Commit, danach wieder zurückstellen.

    ``SET CONSTRAINTS … IMMEDIATE`` prüft alle ausstehenden Ereignisse rückwirkend. Zurück auf
    DEFERRED stimmt, weil jede zurückstellbare Prüfung der Datenbank ``INITIALLY DEFERRED``
    ist; das sichert ein Test ab.
    """
    session.flush()
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    session.execute(text("SET CONSTRAINTS ALL DEFERRED"))


class _Lauf:
    def __init__(
        self,
        session: Session,
        archiv: Archiv,
        *,
        benutzer_id: uuid.UUID,
        dek: bytes,
        ablage: Ablage,
        echt: bool,
    ) -> None:
        self.session = session
        self.archiv = archiv
        self.benutzer_id = benutzer_id
        self.dek = dek
        self.ablage = ablage if echt else PROBEABLAGE
        self.echt = echt
        self.haushalt_id = session.get_one(Benutzer, benutzer_id).haushalt_id

    def kontext(self) -> Kontext:
        handle_als(self.session, self.benutzer_id)
        return Kontext(
            session=self.session,
            haushalt_id=self.haushalt_id,
            benutzer_id=self.benutzer_id,
            schluesselbund=schluesselbund(self.session, self.haushalt_id, self.dek),
            _archiv=self.archiv,
            _ablage=self.ablage,
        )

    def fuehre_aus(self, einheit: Einheit) -> tuple[Ausgang, list[str]]:
        """Eine Einheit in ihrer Transaktion (echt) oder ihrem Sicherungspunkt (Probelauf).

        Zurück kommen der Ausgang und die Gründe: beim Scheitern einer, nach dem Übernehmen die
        Hinweise der Einheit.
        """
        sicherungspunkt = None if self.echt else self.session.begin_nested()
        kontext: Kontext | None = None
        try:
            kontext = self.kontext()
            ausgang = einheit.uebernimm(kontext)
            if ausgang is Ausgang.GESCHEITERT:
                msg = "Eine Einheit meldet ein Scheitern mit EinheitGescheitertError."
                raise TypeError(msg)
            if sicherungspunkt is None:
                self.session.commit()
            else:
                _pruefe_aufgeschobene(self.session)
                sicherungspunkt.commit()
        except Exception as fehler:
            if sicherungspunkt is None:
                self.session.rollback()
            else:
                sicherungspunkt.rollback()
            if kontext is not None:
                kontext.raeume_auf()
            return Ausgang.GESCHEITERT, [_grund(fehler)]
        return ausgang, kontext.hinweise if ausgang is Ausgang.UEBERNOMMEN else []


def uebernimm(
    datei: IO[bytes],
    *,
    session: Session,
    benutzer_id: uuid.UUID,
    dek: bytes,
    ablage: Ablage,
    echt: bool,
    register: Abschnittsregister = REGISTER,
    grenzen: Grenzen = GRENZEN,
    melde: Callable[[str], object] | None = None,
) -> Bericht:
    """Übernahmepaket prüfen und, mit ``echt``, übernehmen; Eigentümer wird der Benutzer.

    ``session`` ist eine Sitzung der Laufzeitrolle ohne offene Transaktion. ``melde`` bekommt
    den Fortschritt je Abschnitt, ohne Inhalte.
    """
    bericht = Bericht(echt=echt)
    abschnitte = register.abschnitte()
    try:
        archiv = Archiv.oeffne(datei, grenzen)
    except PaketAbgelehntError as fehler:
        bericht.abgelehnt = fehler.befunde
        _LOG.info(bericht.protokoll())
        return bericht
    try:
        paket = pruefe_paket(archiv.paket, abschnitte, archiv.dokumente)
    except PaketAbgelehntError as fehler:
        archiv.schliesse()
        bericht.abgelehnt = fehler.befunde
        _LOG.info(bericht.protokoll())
        return bericht
    try:
        lauf = _Lauf(session, archiv, benutzer_id=benutzer_id, dek=dek, ablage=ablage, echt=echt)
        for abschnitt in abschnitte:
            wert = paket.werte.get(abschnitt.feld)
            if wert is None:
                continue
            _fuehre_abschnitt_aus(lauf, abschnitt, wert, bericht)
            if melde is not None:
                melde(f"{abschnitt.feld}: {bericht.abschnitte[abschnitt.feld]}")
    finally:
        session.rollback()
        archiv.schliesse()
    _LOG.info(bericht.protokoll())
    return bericht


def _fuehre_abschnitt_aus(
    lauf: _Lauf, abschnitt: Abschnitt[Any], wert: Any, bericht: Bericht
) -> None:
    zaehler = bericht.abschnitte.setdefault(abschnitt.feld, Zaehler())
    for einheit in abschnitt.einheiten(wert):
        ausgang, gruende = lauf.fuehre_aus(einheit)
        zaehler.zaehle(ausgang, hinweis=bool(gruende))
        if ausgang is Ausgang.UEBERSPRUNGEN:
            bericht.meldungen.append(Meldung(einheit.zeiger, einheit.schluessel, ausgang))
        else:
            bericht.meldungen.extend(
                Meldung(einheit.zeiger, einheit.schluessel, ausgang, grund) for grund in gruende
            )
