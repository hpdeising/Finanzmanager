# SPDX-License-Identifier: AGPL-3.0-or-later
"""CAMT.053 (ISO 20022, Kontoauszug), Fachkonzept Kap. 8.

Gelesen werden gebuchte Einträge (``Sts`` ``BOOK``) in jeder Währung (E-77), unabhängig von der
Version (``camt.053.001.02`` bis ``.08``) über die lokalen Namen der Elemente. Eine Sammelbuchung
mit mehreren ``TxDtls`` mit eigenem Betrag in der Währung des Eintrags ergibt je Teil einen
Umsatz. Der Leser liefert Buchungstag und Valuta; welches die Wertstellung wird, entscheidet die
Einstellung nach E-39.

Die Datei wird mit ``defusedxml`` gelesen: keine Entitäten, keine externen Verweise.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from app.kern.geld import betrag as kanonischer_betrag
from app.kern.geld import ist_waehrung
from app.kern.import_.konto import Kontokennung
from app.kern.import_.umsatz import ImportUngueltigError, Richtung, Umsatz, iban_normiert


@dataclass(frozen=True, slots=True)
class Schlusssaldo:
    """Stand des Kontos am Ende des Tages laut Auszug; ein Soll ist negativ."""

    tag: date
    betrag: Decimal
    waehrung: str | None = None
    """``None``, wenn die Datei keine Währung nennt."""
    konto: Kontokennung = field(default_factory=Kontokennung)
    """Konto, dessen Stand es ist (E-78)."""


def lies_camt053(daten: bytes) -> list[Umsatz]:
    """Umsätze eines CAMT.053-Auszugs.

    Raises:
        ImportUngueltigError: wenn die Datei kein lesbarer Auszug ist, Entitäten enthält oder
            einem Betrag eine bekannte Währung fehlt.
    """
    umsaetze: list[Umsatz] = []
    eintraege = ((_konto(a), e) for a in _auszuege(daten) for e in _kinder(a, "Ntry"))
    for nummer, (konto, eintrag) in enumerate(eintraege, start=1):
        if _status(eintrag) != "BOOK":
            continue
        umsaetze.extend(_umsaetze(eintrag, nummer, konto))
    return umsaetze


def lies_schlusssalden(daten: bytes) -> list[Schlusssaldo]:
    """Schlusssalden (``CLBD``) eines CAMT.053-Auszugs, je Konto höchstens einer (E-78).

    Bei mehreren Auszügen desselben Kontos zählt der mit dem jüngsten Tag, bei gleichem Tag der
    letzte.

    Raises:
        ImportUngueltigError: wie ``lies_camt053``, auch bei einem Saldo ohne Tag oder Richtung.
    """
    gefunden: dict[Kontokennung, Schlusssaldo] = {}
    for auszug in _auszuege(daten):
        for nummer, stand in enumerate(_kinder(auszug, "Bal"), start=1):
            if _text(_pfad(stand, "Tp", "CdOrPrtry", "Cd")) != "CLBD":
                continue
            tag = _datum(_kind(stand, "Dt"), nummer, "Schlusssaldo")
            richtung = _text(_kind(stand, "CdtDbtInd"))
            if tag is None or richtung not in {"CRDT", "DBIT"}:
                msg = "Dem Schlusssaldo fehlt der Tag oder die Angabe Soll oder Haben."
                raise ImportUngueltigError(msg)
            betrag, waehrung = _betrag(_kind(stand, "Amt"), nummer, saldo=True)
            konto = replace(_konto(auszug), waehrung=waehrung)
            if konto not in gefunden or tag >= gefunden[konto].tag:
                gefunden[konto] = Schlusssaldo(
                    tag, betrag if richtung == "CRDT" else -betrag, waehrung, konto
                )
    return list(gefunden.values())


def lies_inhaber(daten: bytes) -> tuple[str, ...]:
    """Namen der Kontoinhaber (``Acct/Ownr/Nm``), jeder einmal, in der Reihenfolge der Datei.

    Raises:
        ImportUngueltigError: wie ``lies_camt053``.
    """
    namen = (_text(_pfad(a, "Acct", "Ownr", "Nm")) for a in _auszuege(daten))
    return tuple(dict.fromkeys(" ".join(n.split()) for n in namen if n))


def _konto(auszug: Element) -> Kontokennung:
    """Konto des Auszugs, noch ohne Währung: Die steht an jedem Betrag."""
    kennung = _pfad(auszug, "Acct", "Id")
    iban = iban_normiert(_text(_pfad(kennung, "IBAN")))
    nummer = " ".join(_text(_pfad(kennung, "Othr", "Id")).split()) or None
    bank = _text(_pfad(auszug, "Acct", "Svcr", "FinInstnId", "Nm")).strip() or None
    return Kontokennung(iban=iban, nummer=None if iban else nummer, bank=bank)


def _auszuege(daten: bytes) -> list[Element]:
    try:
        wurzel = fromstring(daten)
    except (ParseError, DefusedXmlException) as fehler:
        msg = "Die Datei ist kein lesbares XML oder enthält verbotene Entitäten."
        raise ImportUngueltigError(msg) from fehler
    auszuege = list(_alle(wurzel, "Stmt"))
    if _name(wurzel) != "Document" or not auszuege:
        msg = "Die Datei ist kein CAMT.053-Kontoauszug."
        raise ImportUngueltigError(msg)
    return auszuege


def _umsaetze(eintrag: Element, nummer: int, konto: Kontokennung) -> list[Umsatz]:
    richtung = {"DBIT": Richtung.BELASTUNG, "CRDT": Richtung.GUTSCHRIFT}.get(
        _text(_kind(eintrag, "CdtDbtInd"))
    )
    if richtung is None:
        msg = f"Eintrag {nummer}: CdtDbtInd fehlt oder ist unbekannt."
        raise ImportUngueltigError(msg)
    buchungstag = _datum(_kind(eintrag, "BookgDt"), nummer, "BookgDt")
    if buchungstag is None:
        msg = f"Eintrag {nummer}: BookgDt fehlt."
        raise ImportUngueltigError(msg)
    valuta = _datum(_kind(eintrag, "ValDt"), nummer, "ValDt")
    rueckbuchung = _text(_kind(eintrag, "RvslInd")).lower() == "true"
    details = [tx for d in _kinder(eintrag, "NtryDtls") for tx in _kinder(d, "TxDtls")]
    gesamt, waehrung = _betrag(_kind(eintrag, "Amt"), nummer)
    details_mit_betrag: list[tuple[Element | None, Decimal]] = [
        (details[0] if details else None, gesamt)
    ]
    if len(details) > 1 and all(_kind(tx, "Amt") is not None for tx in details):
        teile = [(tx, *_betrag(_kind(tx, "Amt"), nummer)) for tx in details]
        # Teile in einer anderen Währung als der Eintrag bucht die Bank nicht einzeln.
        if all(w == waehrung for _, _, w in teile):
            details_mit_betrag = [(tx, betrag) for tx, betrag, _ in teile]
    seite = "Cdtr" if richtung is Richtung.BELASTUNG else "Dbtr"
    return [
        Umsatz(
            buchungstag=buchungstag,
            valuta=valuta,
            betrag=betrag,
            richtung=richtung,
            gegen_name=_gegen_name(tx, seite),
            gegen_iban=_gegen_iban(tx, seite),
            verwendungszweck=_zweck(tx),
            rueckbuchung=rueckbuchung,
            waehrung=waehrung,
            konto=replace(konto, waehrung=waehrung),
        )
        for tx, betrag in details_mit_betrag
    ]


def _status(eintrag: Element) -> str:
    status = _kind(eintrag, "Sts")
    if status is None:
        return "BOOK"
    code = _kind(status, "Cd")
    return _text(code if code is not None else status)


def _betrag(element: Element | None, nummer: int, *, saldo: bool = False) -> tuple[Decimal, str]:
    """Betrag und Währung."""
    if element is None:
        msg = f"Eintrag {nummer}: Amt fehlt."
        raise ImportUngueltigError(msg)
    waehrung = element.get("Ccy", "")
    if not ist_waehrung(waehrung):
        msg = f"Eintrag {nummer}: Die Währung fehlt oder ist unbekannt."
        raise ImportUngueltigError(msg)
    try:
        ergebnis = kanonischer_betrag(_text(element))
    except (TypeError, ValueError) as fehler:
        msg = f"Eintrag {nummer}: Amt ungültig."
        raise ImportUngueltigError(msg) from fehler
    if ergebnis < 0 or (ergebnis == 0 and not saldo):
        msg = f"Eintrag {nummer}: Amt muss positiv sein."
        raise ImportUngueltigError(msg)
    return ergebnis, waehrung


def _datum(element: Element | None, nummer: int, feld: str) -> date | None:
    if element is None:
        return None
    tag = _kind(element, "Dt")
    zeit = _kind(element, "DtTm")
    text = _text(tag) if tag is not None else _text(zeit)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError as fehler:
        msg = f"Eintrag {nummer}: {feld} ungültig."
        raise ImportUngueltigError(msg) from fehler


def _gegen_name(tx: Element | None, seite: str) -> str | None:
    partei = _pfad(tx, "RltdPties", seite)
    if partei is None:
        return None
    name = next((n for n in _alle(partei, "Nm")), None)
    return _text(name) or None


def _gegen_iban(tx: Element | None, seite: str) -> str | None:
    konto = _pfad(tx, "RltdPties", f"{seite}Acct")
    iban = next(_alle(konto, "IBAN"), None) if konto is not None else None
    return iban_normiert(_text(iban))


def _zweck(tx: Element | None) -> str:
    rmt = _pfad(tx, "RmtInf")
    if rmt is None:
        return ""
    return " ".join(_text(u) for u in _kinder(rmt, "Ustrd") if _text(u))


# --- XML ohne Namensraum ------------------------------------------------------------------------


def _name(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _kinder(element: Element, name: str) -> Iterator[Element]:
    return (k for k in element if _name(k) == name)


def _kind(element: Element, name: str) -> Element | None:
    return next(_kinder(element, name), None)


def _alle(element: Element, name: str) -> Iterator[Element]:
    return (e for e in element.iter() if _name(e) == name)


def _pfad(element: Element | None, *namen: str) -> Element | None:
    for name in namen:
        if element is None:
            return None
        element = _kind(element, name)
    return element


def _text(element: Element | None) -> str:
    return (element.text or "").strip() if element is not None else ""
