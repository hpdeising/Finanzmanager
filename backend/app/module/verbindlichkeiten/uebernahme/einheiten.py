# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einheiten der Abschnitte des Moduls: übernehmen wie über die Oberfläche (Kap. 8, E-63).

Jede Einheit schreibt mit denselben Funktionen wie die Routen, ohne Commit; die Transaktion
führt der Kern. Eigentümer wird der übernehmende Benutzer; Sichtbarkeit und Rechte sind die
der Oberfläche in jeder Betriebsart (Kap. 11.1). Verschlüsselt wird, was das Programm auch
sonst verschlüsselt (E-62); Dokumente legt der Kern ab wie beim Hochladen (E-43).

Herkunftsschlüssel (Kap. 4.5, Tabelle ``herkunft``):

- Ein schon übernommener Gläubiger oder Vertreter wird wiederverwendet, nicht geändert; eine
  schon übernommene Akte übersprungen. Ist das Ziel inzwischen gelöscht, gilt der Schlüssel
  trotzdem als übernommen.
- Ein Schlüssel gilt je Haushalt. Gehört er zu etwas, das die übernehmende Person nicht sieht,
  scheitert die Einheit, statt es zu verwenden.
- Gläubiger ohne Herkunftsschlüssel werden nie über ihren Namen zugeordnet.

Die Gründe im Bericht nennen Felder und Regeln, nie Werte; einzige Ausnahme ist die Differenz
der Gegenprobe, die nur in der Ausgabe des Skripts steht, nie im Protokoll.
"""

import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Final

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.kern.geld import als_text, ohne_nullen
from app.kern.ledger import EingabeUngueltigError as LedgerEingabeError
from app.kern.sicherheit import Person, person
from app.kern.stammdaten import StammdatenError, lade_basiszinsreihe
from app.kern.uebernahme import Ausgang, EinheitGescheitertError, Kontext, zeiger
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    AkteGesperrtError,
    Aktentexte,
    AktenzeichenUnbekanntError,
    AkteUnbekanntError,
    EreignisUnbekanntError,
    Glaeubigerangaben,
    GlaeubigerUnbekanntError,
    TitelUnbekanntError,
    TitelVerwendetError,
    Vertreterangaben,
    VertreterUnbekanntError,
    aendere_glaeubiger,
    aendere_schriftstueck_am_glaeubiger,
    aendere_schriftstueck_der_akte,
    erfasse_ereignis,
    erfasse_schriftverkehr,
    erfasse_schriftverkehr_am_glaeubiger,
    erfasse_zahlung,
    fuege_beleg_hinzu,
    fuege_glaeubigerbeleg_hinzu,
    glaeubiger_sichtbar,
    lade_akte,
    lege_akte_an,
    lege_aktenzeichen_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
    lege_titel_an,
    lege_vertreter_an,
    lege_wiedervorlage_am_glaeubiger_an,
    lege_wiedervorlage_an_der_akte_an,
    markiere_stand_uebernommen,
    ordne_dem_glaeubiger_zu,
    ordne_der_akte_zu,
    pruefe_glaeubiger,
    pruefe_vertreter,
    schliesse_erledigt_uebernommen,
    schreibe_aktentexte,
    sichtbar,
    vertreter_sichtbar,
)
from app.module.verbindlichkeiten.api import umwandlung
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import (
    Akte,
    EreignisZeile,
    Glaeubiger,
    GlaeubigerDokument,
    Herkunft,
    Vertreter,
    WiedervorlageZeile,
)
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Zahlung
from app.module.verbindlichkeiten.uebernahme.modelle import (
    AktePaket,
    DokumentPaket,
    EintragAmGlaeubigerPaket,
    GlaeubigerPaket,
    VertreterPaket,
    schriftstueck,
)

VERGEBEN: Final = (
    "Der Herkunftsschlüssel ist im Haushalt schon vergeben, an etwas, das diese Person nicht sieht."
)
NICHT_GEFUNDEN: Final = "Nicht gefunden."
STAMMDATEN_FEHLEN: Final = (
    "Für die Gegenprobe fehlt ein Stammdatensatz zum Stichtag; die Akte wurde nicht übernommen."
)


@contextmanager
def _an(stelle: str) -> Generator[None]:
    """Fachliche Fehler einer Stelle als Grund im Bericht; die Meldungen nennen keine Werte."""
    try:
        yield
    except (
        AkteUnbekanntError,
        AktenzeichenUnbekanntError,
        EreignisUnbekanntError,
        GlaeubigerUnbekanntError,
        TitelUnbekanntError,
        VertreterUnbekanntError,
    ):
        raise EinheitGescheitertError(NICHT_GEFUNDEN, stelle=stelle) from None
    except (
        EingabeUngueltigError,
        LedgerEingabeError,
        AkteGesperrtError,
        TitelVerwendetError,
    ) as fehler:
        raise EinheitGescheitertError(str(fehler), stelle=stelle) from None


# --- Herkunftsschlüssel -------------------------------------------------------------------------


def _ziel(session: Session, haushalt_id: uuid.UUID, art: str, schluessel: str) -> uuid.UUID | None:
    return session.scalar(
        select(Herkunft.ziel).where(
            Herkunft.haushalt_id == haushalt_id,
            Herkunft.art == art,
            Herkunft.schluessel == schluessel,
        )
    )


def _trage_ein(
    session: Session, haushalt_id: uuid.UUID, art: str, schluessel: str, ziel: uuid.UUID
) -> None:
    session.add(Herkunft(haushalt_id=haushalt_id, art=art, schluessel=schluessel, ziel=ziel))
    session.flush()


_SICHTBAR: Final[
    dict[str, tuple[InstrumentedAttribute[uuid.UUID], Callable[[Person], ColumnElement[bool]]]]
] = {
    "glaeubiger": (Glaeubiger.id, glaeubiger_sichtbar),
    "vertreter": (Vertreter.id, vertreter_sichtbar),
    "akte": (Akte.id, sichtbar),
}


def _schon_uebernommen(k: Kontext, wer: Person, art: str, schluessel: str) -> bool:
    """Ob der Schlüssel schon übernommen ist und die Person sein Ziel sieht oder es gelöscht ist.

    Raises:
        EinheitGescheitertError: wenn das Ziel besteht, die Person es aber nicht sieht.
    """
    ziel = _ziel(k.session, k.haushalt_id, art, schluessel)
    if ziel is None:
        return False
    spalte, bedingung = _SICHTBAR[art]
    besteht = k.session.scalar(select(exists().where(spalte == ziel)))
    if besteht and not k.session.scalar(select(exists().where(spalte == ziel, bedingung(wer)))):
        raise EinheitGescheitertError(VERGEBEN)
    return True


def _verweis(k: Kontext, wer: Person, art: str, schluessel: str, stelle: str) -> uuid.UUID:
    """ID des übernommenen Gläubigers oder Vertreters, den die Person sieht.

    Raises:
        EinheitGescheitertError: wenn der Schlüssel nicht übernommen ist oder die Person das Ziel
            nicht sieht.
    """
    ziel = _ziel(k.session, k.haushalt_id, art, schluessel)
    name = "Gläubiger" if art == "glaeubiger" else "Vertreter"
    if ziel is None:
        raise EinheitGescheitertError(f"Der {name} ist nicht übernommen.", stelle=stelle)
    try:
        if art == "glaeubiger":
            pruefe_glaeubiger(k.session, wer, ziel)
        else:
            pruefe_vertreter(k.session, wer, ziel)
    except (GlaeubigerUnbekanntError, VertreterUnbekanntError):
        raise EinheitGescheitertError(
            f"Der {name} ist gelöscht oder für diese Person nicht sichtbar.", stelle=stelle
        ) from None
    return ziel


# --- Gläubiger und Vertreter -------------------------------------------------------------------


def glaeubiger_einheit(eingabe: GlaeubigerPaket, stelle: str) -> Callable[[Kontext], Ausgang]:
    """Einen Gläubiger anlegen (Kap. 4.5, E-57); die Notiz verschlüsselt (E-62)."""

    def uebernimm(k: Kontext) -> Ausgang:
        wer = person(k.session, k.benutzer_id)
        if _schon_uebernommen(k, wer, "glaeubiger", eingabe.herkunft):
            return Ausgang.UEBERSPRUNGEN
        with _an(stelle):
            glaeubiger_id = lege_glaeubiger_an(
                k.session,
                haushalt_id=k.haushalt_id,
                angelegt_von=k.benutzer_id,
                name=eingabe.name,
                art=eingabe.art,
                anschrift=eingabe.anschrift,
                iban=eingabe.iban,
                ansprechpartner=eingabe.ansprechpartner,
                telefon=eingabe.telefon,
                email=eingabe.email,
            )
            if eingabe.notiz is not None:
                aendere_glaeubiger(
                    k.session,
                    haushalt_id=k.haushalt_id,
                    glaeubiger_id=glaeubiger_id,
                    bund=k.schluesselbund,
                    angaben=Glaeubigerangaben(
                        **eingabe.model_dump(exclude={"herkunft"}),
                    ),
                )
        _trage_ein(k.session, k.haushalt_id, "glaeubiger", eingabe.herkunft, glaeubiger_id)
        return Ausgang.UEBERNOMMEN

    return uebernimm


def vertreter_einheit(eingabe: VertreterPaket, stelle: str) -> Callable[[Kontext], Ausgang]:
    """Einen Vertreter anlegen (Kap. 4.5, E-59); die Notiz verschlüsselt (E-62)."""

    def uebernimm(k: Kontext) -> Ausgang:
        wer = person(k.session, k.benutzer_id)
        if _schon_uebernommen(k, wer, "vertreter", eingabe.herkunft):
            return Ausgang.UEBERSPRUNGEN
        with _an(stelle):
            vertreter_id = lege_vertreter_an(
                k.session,
                haushalt_id=k.haushalt_id,
                angelegt_von=k.benutzer_id,
                bund=k.schluesselbund,
                angaben=Vertreterangaben(**eingabe.model_dump(exclude={"herkunft"})),
            )
        _trage_ein(k.session, k.haushalt_id, "vertreter", eingabe.herkunft, vertreter_id)
        return Ausgang.UEBERNOMMEN

    return uebernimm


# --- Akte ----------------------------------------------------------------------------------------


def _dokumente(
    k: Kontext,
    dokumente: list[DokumentPaket],
    stelle: str,
    zuordnen: Callable[[uuid.UUID], object],
    stand: Callable[[uuid.UUID, DokumentPaket], object],
) -> dict[str, uuid.UUID]:
    """Dokumente ablegen, zuordnen und ihren Stand setzen (E-43, E-60); Schlüssel → ID."""
    ids: dict[str, uuid.UUID] = {}
    for nummer, dokument in enumerate(dokumente):
        ort = stelle + zeiger("dokumente", nummer)
        try:
            neu = k.lege_dokument_an(dokument)
        except EinheitGescheitertError as fehler:
            raise EinheitGescheitertError(fehler.grund, stelle=ort) from None
        with _an(ort):
            zuordnen(neu.id)
            if dokument.model_fields_set & _STAND:
                stand(neu.id, dokument)
        ids[dokument.schluessel] = neu.id
    return ids


_STAND: Final = frozenset({"bezeichnung", "datum_schreiben", "versendet_am", "gegenstandslos"})


def _gegenprobe(k: Kontext, eingabe: AktePaket, akte_id: uuid.UUID, stelle: str) -> None:
    """Restschuld zum Stichtag mit derselben Rechnung wie überall (Kap. 5.2, E-63).

    Eine fehlende Basiszinsreihe oder ein fehlender Satz lässt die Akte scheitern; geschätzt
    wird nie (CLAUDE.md, Stammdaten).

    Raises:
        EinheitGescheitertError: bei einer Abweichung ohne Bestätigung oder ohne Stammdaten.
    """
    wert = eingabe.vergleichswert
    if wert is None:
        return
    ort = stelle + zeiger("vergleichswert")
    try:
        reihe = lade_basiszinsreihe()
        inhalt = lade_akte(k.session, haushalt_id=k.haushalt_id, akte_id=akte_id)
        ergebnis = berechne(
            inhalt.parameter,
            inhalt.bestandteile,
            inhalt.zahlungen,
            wert.stichtag,
            reihe,
            inhalt.erlasse,
        )
    except StammdatenError:
        raise EinheitGescheitertError(STAMMDATEN_FEHLEN, stelle=ort + "/stichtag") from None
    except EingabeUngueltigError as fehler:
        raise EinheitGescheitertError(str(fehler), stelle=ort + "/stichtag") from None
    differenz = ergebnis.gesamt - wert.restschuld
    if not differenz:
        return
    # Die Differenz steht nur hier, in der Ausgabe des Skripts; das Protokoll enthält nur
    # Zahlen der Abschnitte (bericht.protokoll).
    betrag = als_text(ohne_nullen(differenz))
    abweichung = f"Gegenprobe: Die berechnete Restschuld weicht um {betrag} Euro ab."
    if not wert.abweichung_bestaetigt:
        raise EinheitGescheitertError(
            abweichung + " Übernommen wird die Akte nur mit abweichung_bestaetigt und begruendung.",
            stelle=ort + "/restschuld",
        )
    # Entscheidung vom 18.12.2026: Die bestätigte Abweichung nennt die Ausgabe in einer Zeile.
    k.melde_hinweis(
        abweichung + " Übernommen mit abweichung_bestaetigt.", stelle=ort + "/restschuld"
    )


def akte_einheit(eingabe: AktePaket, stelle: str) -> Callable[[Kontext], Ausgang]:
    """Eine Akte mit allem, was zu ihr gehört (Kap. 4.5, 8; E-57 bis E-60, E-63)."""

    def uebernimm(k: Kontext) -> Ausgang:
        s = k.session
        wer = person(s, k.benutzer_id)
        if _schon_uebernommen(k, wer, "akte", eingabe.herkunft):
            return Ausgang.UEBERSPRUNGEN
        glaeubiger_id = _verweis(
            k, wer, "glaeubiger", eingabe.glaeubiger, stelle + zeiger("glaeubiger")
        )
        with _an(stelle):
            akte_id = lege_akte_an(
                s,
                haushalt_id=k.haushalt_id,
                eigentuemer_id=k.benutzer_id,
                glaeubiger_id=glaeubiger_id,
                parameter=umwandlung.aktenparameter(eingabe.parameter),
                verbraucherdarlehen=eingabe.verbraucherdarlehen,
                oeffentlich_rechtlich=eingabe.oeffentlich_rechtlich,
                eroeffnet_am=eingabe.eroeffnet_am,
            )
            if eingabe.mit_stand:
                markiere_stand_uebernommen(s, akte_id=akte_id, tag=heute())
            notiz = eingabe.notiz_mit_begruendung()
            if eingabe.rechtsgrund or notiz or eingabe.einschaetzung:
                schreibe_aktentexte(
                    s,
                    haushalt_id=k.haushalt_id,
                    akte_id=akte_id,
                    bund=k.schluesselbund,
                    texte=Aktentexte(
                        rechtsgrund=eingabe.rechtsgrund,
                        notiz=notiz,
                        einschaetzung=eingabe.einschaetzung,
                    ),
                )
        for nummer, zeichen in enumerate(eingabe.aktenzeichen):
            ort = stelle + zeiger("aktenzeichen", nummer)
            vertreter_id = (
                None
                if zeichen.vertreter is None
                else _verweis(k, wer, "vertreter", zeichen.vertreter, ort + "/vertreter")
            )
            with _an(ort):
                lege_aktenzeichen_an(
                    s,
                    haushalt_id=k.haushalt_id,
                    akte_id=akte_id,
                    stelle=zeichen.stelle,
                    aktenzeichen=zeichen.aktenzeichen,
                    vertreter_id=vertreter_id,
                )
        titel: dict[str, uuid.UUID] = {}
        for nummer, angaben in enumerate(eingabe.titel):
            with _an(stelle + zeiger("titel", nummer)):
                titel[angaben.schluessel] = lege_titel_an(
                    s,
                    haushalt_id=k.haushalt_id,
                    akte_id=akte_id,
                    angaben=umwandlung.titelangaben(angaben),
                )
        for nummer, bestandteil in enumerate(eingabe.bestandteile):
            with _an(stelle + zeiger("bestandteile", nummer)):
                lege_bestandteil_an(
                    s, akte_id=akte_id, bestandteil=umwandlung.bestandteil(bestandteil)
                )
        dokumente = _dokumente(
            k,
            eingabe.dokumente,
            stelle,
            lambda dokument_id: ordne_der_akte_zu(
                s, haushalt_id=k.haushalt_id, akte_id=akte_id, dokument_id=dokument_id
            ),
            lambda dokument_id, dokument: aendere_schriftstueck_der_akte(
                s,
                haushalt_id=k.haushalt_id,
                akte_id=akte_id,
                dokument_id=dokument_id,
                bund=k.schluesselbund,
                angaben=schriftstueck(dokument),
            ),
        )

        def belege(ereignis_id: uuid.UUID, schluessel: list[str]) -> None:
            for name in schluessel:
                fuege_beleg_hinzu(
                    s,
                    haushalt_id=k.haushalt_id,
                    akte_id=akte_id,
                    ereignis_id=ereignis_id,
                    dokument_id=dokumente[name],
                )

        for nummer, zahlung in enumerate(eingabe.zahlungen):
            with _an(stelle + zeiger("zahlungen", nummer)):
                ereignis_id = erfasse_zahlung(
                    s, akte_id=akte_id, zahlung=Zahlung(zahlung.datum, zahlung.betrag)
                )
                belege(ereignis_id, zahlung.belege)
        for nummer, ereignis in enumerate(eingabe.ereignisse):
            ort = stelle + zeiger("ereignisse", nummer)
            vertreter_id = (
                None
                if ereignis.vertreter is None
                else _verweis(k, wer, "vertreter", ereignis.vertreter, ort + "/vertreter")
            )
            with _an(ort):
                ereignis_id = erfasse_ereignis(
                    s,
                    akte_id=akte_id,
                    ereignis=umwandlung.ereignis(
                        ereignis,
                        vertreter_id=vertreter_id,
                        titel_id=None if ereignis.titel is None else titel[ereignis.titel],
                    ),
                )
                belege(ereignis_id, ereignis.belege)
        for nummer, eintrag in enumerate(eingabe.schriftverkehr):
            with _an(stelle + zeiger("schriftverkehr", nummer)):
                ereignis_id = erfasse_schriftverkehr(
                    s,
                    haushalt_id=k.haushalt_id,
                    akte_id=akte_id,
                    bund=k.schluesselbund,
                    eintrag=umwandlung.schriftverkehr(eintrag),
                )
                belege(ereignis_id, eintrag.belege)
        for nummer, wiedervorlage in enumerate(eingabe.wiedervorlagen):
            with _an(stelle + zeiger("wiedervorlagen", nummer)):
                lege_wiedervorlage_an_der_akte_an(
                    s,
                    person=wer,
                    akte_id=akte_id,
                    bund=k.schluesselbund,
                    angaben=umwandlung.wiedervorlage(wiedervorlage),
                )
        if eingabe.erledigt_am is not None:
            with _an(stelle + zeiger("erledigt_am")):
                schliesse_erledigt_uebernommen(s, akte_id=akte_id, tag=eingabe.erledigt_am)
        _gegenprobe(k, eingabe, akte_id, stelle)
        _trage_ein(s, k.haushalt_id, "akte", eingabe.herkunft, akte_id)
        return Ausgang.UEBERNOMMEN

    return uebernimm


# --- Einträge am Gläubiger -----------------------------------------------------------------------


def _hat_eigene_eintraege(session: Session, wer: Person, glaeubiger_id: uuid.UUID) -> bool:
    """Ob die Person am Gläubiger schon Schriftverkehr, Dokumente oder Wiedervorlagen hat."""
    return bool(
        session.scalar(
            select(
                exists().where(
                    EreignisZeile.glaeubiger_id == glaeubiger_id,
                    EreignisZeile.eigentuemer_id == wer.benutzer_id,
                )
                | exists().where(
                    GlaeubigerDokument.glaeubiger_id == glaeubiger_id,
                    GlaeubigerDokument.eigentuemer_id == wer.benutzer_id,
                )
                | exists().where(
                    WiedervorlageZeile.glaeubiger_id == glaeubiger_id,
                    WiedervorlageZeile.eigentuemer_id == wer.benutzer_id,
                )
            )
        )
    )


def eintrag_einheit(eingabe: EintragAmGlaeubigerPaket, stelle: str) -> Callable[[Kontext], Ausgang]:
    """Schriftverkehr, Dokumente und Wiedervorlagen an einem Gläubiger (E-57, E-60).

    Hat die Person dort schon eigene Einträge, wird der Eintrag übersprungen (Annahme: So legt
    ein zweiter Lauf desselben Pakets nichts doppelt an).
    """

    def uebernimm(k: Kontext) -> Ausgang:
        s = k.session
        wer = person(s, k.benutzer_id)
        glaeubiger_id = _verweis(
            k, wer, "glaeubiger", eingabe.glaeubiger, stelle + zeiger("glaeubiger")
        )
        if _hat_eigene_eintraege(s, wer, glaeubiger_id):
            return Ausgang.UEBERSPRUNGEN
        dokumente = _dokumente(
            k,
            eingabe.dokumente,
            stelle,
            lambda dokument_id: ordne_dem_glaeubiger_zu(
                s, person=wer, glaeubiger_id=glaeubiger_id, dokument_id=dokument_id
            ),
            lambda dokument_id, dokument: aendere_schriftstueck_am_glaeubiger(
                s,
                person=wer,
                glaeubiger_id=glaeubiger_id,
                dokument_id=dokument_id,
                bund=k.schluesselbund,
                angaben=schriftstueck(dokument),
            ),
        )
        for nummer, eintrag in enumerate(eingabe.schriftverkehr):
            with _an(stelle + zeiger("schriftverkehr", nummer)):
                ereignis_id = erfasse_schriftverkehr_am_glaeubiger(
                    s,
                    person=wer,
                    glaeubiger_id=glaeubiger_id,
                    bund=k.schluesselbund,
                    eintrag=umwandlung.schriftverkehr(eintrag),
                )
                for name in eintrag.belege:
                    fuege_glaeubigerbeleg_hinzu(
                        s,
                        person=wer,
                        glaeubiger_id=glaeubiger_id,
                        ereignis_id=ereignis_id,
                        dokument_id=dokumente[name],
                    )
        for nummer, wiedervorlage in enumerate(eingabe.wiedervorlagen):
            with _an(stelle + zeiger("wiedervorlagen", nummer)):
                lege_wiedervorlage_am_glaeubiger_an(
                    s,
                    person=wer,
                    glaeubiger_id=glaeubiger_id,
                    bund=k.schluesselbund,
                    angaben=umwandlung.wiedervorlage(wiedervorlage),
                )
        return Ausgang.UEBERNOMMEN

    return uebernimm
