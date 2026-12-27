# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zugang eines Sprachmodells: freischalten, widerrufen, öffnen (Fachkonzept 4.5, 11.1; M9c).

Technische Festlegungen im Rahmen von E-64 (Review vom 19.12.2026):

- Der Zugang ist standardmäßig aus. Jede Person schaltet ihn für sich frei, mit ihrem Passwort;
  ein Verwalter kann das nicht für andere.
- Das Freischalten erzeugt ein Zugangstoken (256 Bit, Base32). Es wird genau einmal angezeigt;
  gespeichert wird nur sein SHA-256.
- Ein eigener Umschlag (Art ``sprachmodell``) umschließt den privaten Schlüssel der Person mit
  einem Schlüssel, den HKDF-SHA256 mit eigenem Salz aus dem Token ableitet. Den DEK hält die
  Person weiter als HPKE-Umschlag an ihren öffentlichen Schlüssel; ein Schlüsselwechsel (E-52)
  erreicht den Zugang so ohne weiteres Zutun.
- Je Person höchstens ein Zugang; ein neues Freischalten ersetzt den alten, das alte Token gilt
  sofort nicht mehr. Widerrufen löscht Umschlag und Hash.
- Der Zugang endet auch beim Entfernen der Person (E-52), mit „Passwort vergessen“ und mit einer
  Wiederherstellung; nicht bei einem Passwortwechsel mit dem bisherigen Passwort.

Der MCP-Server, der das Token benutzt, folgt in einem eigenen Schritt (M9c, PR 3). Keine Funktion
hier schreibt Tokens, Schlüssel oder Passwörter in Logs oder Meldungen. Alle Funktionen
committen nicht; das tut der Aufrufer.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, delete, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.modelle import (
    Benutzer,
    ChatEinrichtung,
    SchluesselUmschlag,
    SprachmodellZugang,
)
from app.kern.sicherheit.schluessel import (
    leite_aus_zugangstoken_ab,
    neues_salz,
    neues_zugangstoken,
    normalisiere_zugangstoken,
    oeffne,
    umschliesse,
    zugangstoken_hash,
    zusatzdaten,
)
from app.kern.sicherheit.zugang import (
    beende_sprachmodell_zugang,
    dek_mit_privatem_schluessel,
    privater_schluessel_mit_passwort,
)
from app.kern.sicherheit.zugangsdaten import REGISTER as ZUGANGSDATEN


@dataclass(frozen=True, slots=True)
class Freigeschaltet:
    """Ergebnis des Freischaltens. ``zugangstoken`` gibt der Server nur dieses eine Mal heraus."""

    zugangstoken: str
    seit: datetime


@dataclass(frozen=True, slots=True)
class ZugangDesSprachmodells:
    """Geöffneter Zugang: für wen er handelt und mit welchem DEK (nur im Speicher)."""

    benutzer_id: uuid.UUID
    haushalt_id: uuid.UUID
    dek: bytes
    schluesselversion: int


def schalte_frei(
    session: Session, *, benutzer: Benutzer, passwort: str, zeitpunkt: datetime
) -> Freigeschaltet:
    """Zugang eines Sprachmodells freischalten; ein bestehender wird ersetzt.

    ``passwort`` ist das geltende Passwort; der Aufrufer prüft es vorher (``pruefe_passwort``).
    Es öffnet den privaten Schlüssel, den das neue Token zusätzlich umschließt.

    Raises:
        RuntimeError: wenn der Umschlag zum geprüften Passwort nicht passt (Datenfehler).
    """
    privat = privater_schluessel_mit_passwort(session, benutzer.id, passwort)
    beende_sprachmodell_zugang(session, benutzer.id)
    token = neues_zugangstoken()
    kanonisch = normalisiere_zugangstoken(token)
    assert kanonisch is not None  # noqa: S101 - selbst erzeugt, immer im richtigen Format
    salz = neues_salz()
    session.add(
        SchluesselUmschlag(
            benutzer_id=benutzer.id,
            art="sprachmodell",
            inhalt="privat",
            salz=salz,
            kdf_speicher=None,
            kdf_durchlaeufe=None,
            kdf_parallel=None,
            umschlag=umschliesse(
                leite_aus_zugangstoken_ab(kanonisch, salz),
                privat,
                zusatzdaten("sprachmodell", benutzer.id, "privat"),
            ),
            umschlossen_am=zeitpunkt,
        )
    )
    session.flush()
    session.add(
        SprachmodellZugang(
            benutzer_id=benutzer.id, token_hash=zugangstoken_hash(kanonisch), angelegt_am=zeitpunkt
        )
    )
    session.flush()
    return Freigeschaltet(zugangstoken=token, seit=zeitpunkt)


def widerrufe(session: Session, benutzer_id: uuid.UUID) -> bool:
    """Zugang widerrufen: Umschlag und Hash des Tokens löschen. ``True``, wenn es ihn gab."""
    return beende_sprachmodell_zugang(session, benutzer_id)


def freigeschaltet_seit(session: Session, benutzer_id: uuid.UUID) -> datetime | None:
    """Seit wann der Zugang besteht; ``None``, wenn er aus ist."""
    zugang = session.get(SprachmodellZugang, benutzer_id)
    return None if zugang is None else zugang.angelegt_am


def oeffne_zugang(session: Session, zugangstoken: str) -> ZugangDesSprachmodells | None:
    """Zugang zum Token öffnen; ``None`` bei jedem Fehlschlag, ohne Grund.

    Ein Token ohne Zugang, ein widerrufenes oder eines einer entfernten Person öffnet nichts.
    Gesucht wird über den SHA-256 des Tokens; das Token selbst steht nirgends.
    """
    kanonisch = normalisiere_zugangstoken(zugangstoken)
    if kanonisch is None:
        return None
    zeile = session.execute(
        select(SprachmodellZugang, SchluesselUmschlag, Benutzer)
        .join(
            SchluesselUmschlag,
            (SchluesselUmschlag.benutzer_id == SprachmodellZugang.benutzer_id)
            & (SchluesselUmschlag.art == SprachmodellZugang.art),
        )
        .join(Benutzer, Benutzer.id == SprachmodellZugang.benutzer_id)
        .where(SprachmodellZugang.token_hash == zugangstoken_hash(kanonisch))
    ).one_or_none()
    if zeile is None:
        return None
    _, umschlag, benutzer = zeile
    if benutzer.deaktiviert_am is not None:
        return None
    privat = oeffne(
        leite_aus_zugangstoken_ab(kanonisch, umschlag.salz),
        umschlag.umschlag,
        zusatzdaten("sprachmodell", benutzer.id, "privat"),
    )
    if privat is None:
        return None
    dek, version = dek_mit_privatem_schluessel(session, benutzer, privat)
    return ZugangDesSprachmodells(
        benutzer_id=benutzer.id,
        haushalt_id=benutzer.haushalt_id,
        dek=dek,
        schluesselversion=version,
    )


def schalte_alle_ab(verbindung: Connection) -> None:
    """Alle Zugänge von Sprachmodellen, Einrichtungen des Chats und Zugangsdaten der Module
    beenden, etwa nach einer Wiederherstellung: Eine ältere Sicherung bringt so weder einen
    widerrufenen Zugang noch einen entfernten API-Schlüssel zurück (Fachkonzept 11.1; E-64, E-66,
    E-73)."""
    verbindung.execute(delete(ChatEinrichtung))
    ZUGANGSDATEN.loesche_alle(verbindung)
    verbindung.execute(delete(SchluesselUmschlag).where(SchluesselUmschlag.art == "sprachmodell"))
