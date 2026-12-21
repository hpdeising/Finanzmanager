# SPDX-License-Identifier: AGPL-3.0-or-later
"""Modelle der Abschnitte des Moduls im Übernahmepaket (Fachkonzept Kap. 8, E-63).

Die Modelle erben von den Eingaben der Schnittstelle; so gelten dieselben Felder, Grenzen und
Aufzählungen wie in der Oberfläche, und aus ihnen entsteht ``docs/import/schema.json``. Anders
als in der Schnittstelle:

- Verweise stehen als Herkunftsschlüssel (Gläubiger, Vertreter) oder als Schlüssel innerhalb
  der Akte (Titel, Dokument), nie als ID.
- Beträge stehen als Text mit höchstens zwei Nachkommastellen, Zinssätze als Text in Prozent,
  Daten als ``JJJJ-MM-TT`` (``PAKETKONFIG``). Unbekannte Felder brechen ab.
- Längen, Zeichenvorrat und Pflicht eines Texts, die sonst erst beim Schreiben geprüft werden,
  stehen schon im Modell und damit im Schema. Ein Paket, das das Schema besteht, scheitert
  nicht mehr an ihnen.

Ereignisse prüft schon das Modell je Typ mit derselben Umwandlung wie die Route
(``api.umwandlung``); Vertreter und Titel stehen dabei für die Prüfung als Platzhalter, ob es
sie gibt, prüft die Einheit beim Schreiben. Zahlungen stehen nur unter ``zahlungen``,
Schriftverkehr nur unter ``schriftverkehr``.
"""

import uuid
from datetime import date
from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints, model_validator

from app.kern.stammdaten.feiertage import LAENDER
from app.kern.uebernahme import PAKETKONFIG, Archivdatei, Betrag, Herkunftsschluessel, Prozent
from app.module.verbindlichkeiten.akten.texte import LAENGE
from app.module.verbindlichkeiten.api import umwandlung
from app.module.verbindlichkeiten.api.dokumente import SchriftstueckEingabe
from app.module.verbindlichkeiten.api.schemas import (
    AktentexteEingabe,
    AktenzeichenAngaben,
    BestandteilEingabe,
    EreignisAngaben,
    GlaeubigerAenderung,
    Kontaktzeile,
    Parameter,
    SchriftverkehrEingabe,
    TitelEingabe,
    VertreterAenderung,
    WiedervorlageEingabe,
    ZahlungEingabe,
    ZinsregelSchema,
)
from app.module.verbindlichkeiten.db import ZEILE
from app.module.verbindlichkeiten.domain import TEXT_SCHRIFTVERKEHR, Ereignistyp, Schriftstueck

BEGRUENDUNG: Final = 2_000
"""Höchstzahl der Zeichen einer Begründung zur Gegenprobe (Entwurf des Schemas, E-63)."""
NOTIZ_AKTE: Final = LAENGE["notiz"] - BEGRUENDUNG - len("\n\n")
"""Höchstzahl der Zeichen der Notiz einer Akte im Paket. Die Begründung zur Gegenprobe kommt
nach einer Leerzeile in die Notiz, und beide zusammen haben höchstens ``LAENGE["notiz"]``
Zeichen; so passt jede Begründung dazu."""
_PLATZHALTER: Final = uuid.UUID(int=0)
_NICHT_IM_EREIGNIS: Final = {
    Ereignistyp.ZAHLUNG: "Zahlungen stehen unter zahlungen, nicht unter ereignisse.",
    Ereignistyp.SCHRIFTVERKEHR: "Schriftverkehr steht unter schriftverkehr.",
    Ereignistyp.AKTE_IRRTUEMLICH: "Eine irrtümlich angelegte Akte wird nicht übernommen.",
    Ereignistyp.STAND_UEBERNOMMEN: "Das Zeichen „Stand übernommen“ setzt mit_stand.",
    Ereignistyp.ERLEDIGT_UEBERNOMMEN: "Eine erledigte Forderung kommt mit erledigt_am.",
    Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT: (
        "Als vollständig markiert wird eine Akte erst nach der Übernahme."
    ),
    Ereignistyp.NEBENFORDERUNG_AUFGETEILT: (
        "Aufgeteilt wird eine Nebenforderung erst nach der Übernahme; liegen die Teile vor, "
        "stehen sie als Bestandteile im Paket."
    ),
}

EINE_ZEILE: Final = r"^[^\x00-\x1f]*$"
"""Eine Zeile ohne Steuerzeichen."""
EINE_ZEILE_NICHT_LEER: Final = r"^[^\x00-\x1f]*[^\s\x00-\x1f\x85][^\x00-\x1f]*$"
r"""Eine Zeile ohne Steuerzeichen mit mindestens einem Zeichen, das kein Leerraum ist.

``\x85`` steht eigens da: Python schneidet es als Leerraum ab, ``\s`` in JavaScript kennt es
nicht."""
NICHT_LEER: Final = r"[^\s\x1c-\x1f\x85]"
r"""Mindestens ein Zeichen, das kein Leerraum ist; Zeilenumbrüche sind erlaubt. ``\x1c`` bis
``\x1f`` und ``\x85`` aus demselben Grund wie oben."""

Zeile = Annotated[str, StringConstraints(max_length=ZEILE, pattern=EINE_ZEILE)]
"""Eine Zeile bis ``ZEILE`` Zeichen ohne Steuerzeichen; leer heißt „fehlt“."""
Pflichtzeile = Annotated[str, StringConstraints(max_length=ZEILE, pattern=EINE_ZEILE_NICHT_LEER)]
"""Eine Zeile bis ``ZEILE`` Zeichen ohne Steuerzeichen, nicht leer."""
Kennung = Annotated[str, StringConstraints(min_length=1, max_length=ZEILE)]
"""Kennung eines Bestandteils; die Grenze hält den Index der Datenbank ein."""
Land = Annotated[str, StringConstraints(pattern=f"^(?:{'|'.join(sorted(LAENDER))})$")]
"""Kürzel eines Landes, wie es die Feiertage kennen."""

Schluessel = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]*$")
]
"""Schlüssel eines Titels oder Dokuments, eindeutig innerhalb der Akte oder des Eintrags."""

Belege = Annotated[
    list[Schluessel],
    Field(description="Schlüssel von Dokumenten derselben Akte oder desselben Eintrags."),
]


class GlaeubigerPaket(GlaeubigerAenderung):
    """Ein Gläubiger; ein schon übernommener wird wiederverwendet, nicht geändert."""

    model_config = PAKETKONFIG

    herkunft: Herkunftsschluessel
    name: Annotated[str, StringConstraints(pattern=NICHT_LEER)]


class VertreterPaket(VertreterAenderung):
    """Ein Vertreter; ein schon übernommener wird wiederverwendet, nicht geändert."""

    model_config = PAKETKONFIG

    herkunft: Herkunftsschluessel
    name: Pflichtzeile


class ParameterPaket(Parameter):
    model_config = PAKETKONFIG


class AktenzeichenPaket(AktenzeichenAngaben):
    """Aktenzeichen; ``vertreter`` nennt den Vertreter nur und immer bei der Stelle
    ``vertreter``."""

    model_config = PAKETKONFIG

    vertreter: Herkunftsschluessel | None = None
    aktenzeichen: Pflichtzeile


class TitelPaket(TitelEingabe):
    """Titel der Akte; Ereignisse verweisen über ``schluessel`` auf ihn."""

    model_config = PAKETKONFIG

    schluessel: Schluessel
    stelle: Zeile | None = Field(
        default=None, description=TitelEingabe.model_fields["stelle"].description
    )
    aktenzeichen: Zeile | None = Field(
        default=None, description=TitelEingabe.model_fields["aktenzeichen"].description
    )
    land: Land | None = Field(
        default=None, description=TitelEingabe.model_fields["land"].description
    )


class ZinsregelPaket(ZinsregelSchema):
    model_config = PAKETKONFIG

    aufschlag: Prozent | None = None
    satz: Prozent | None = None


class BestandteilPaket(BestandteilEingabe):
    model_config = PAKETKONFIG

    kennung: Kennung
    betrag: Betrag
    # Pydantic engt das Feld ein; jede ZinsregelPaket ist ein ZinsregelSchema.
    zinsregeln: list[ZinsregelPaket] = Field(  # pyright: ignore[reportIncompatibleVariableOverride]
        default_factory=list[ZinsregelPaket]
    )

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        umwandlung.bestandteil(self)
        return self


class ZahlungPaket(ZahlungEingabe):
    """Zahlung; sie wird gebucht wie in der Oberfläche und ist kein Ereignis im Paket."""

    model_config = PAKETKONFIG

    betrag: Betrag
    belege: Belege = Field(default_factory=list[str])


class EreignisPaket(EreignisAngaben):
    """Ereignis ohne Buchung, geprüft je Typ wie in der Schnittstelle (Kap. 4.5)."""

    model_config = PAKETKONFIG

    rate: Betrag | None = None
    bestritten_betrag: Betrag | None = Field(
        default=None, description=EreignisAngaben.model_fields["bestritten_betrag"].description
    )
    betrag: Betrag | None = Field(
        default=None, description=EreignisAngaben.model_fields["betrag"].description
    )
    vertreter: Herkunftsschluessel | None = Field(
        default=None,
        description="Nur bei vertreterwechsel: der Vertreter ab diesem Tag; ohne Angabe heißt "
        "„kein Vertreter“ (E-59).",
    )
    titel: Schluessel | None = Field(
        default=None,
        description="Nur bei Zustellung, Rechtskraft oder Errichtung eines Titels, optional: "
        "der Schlüssel des Titels der Akte (E-59).",
    )
    belege: Belege = Field(default_factory=list[str])
    gericht_land: Land | None = Field(
        default=None, description=EreignisAngaben.model_fields["gericht_land"].description
    )
    dr_aktenzeichen: Kontaktzeile = Field(
        default=None, description=EreignisAngaben.model_fields["dr_aktenzeichen"].description
    )
    gerichtsvollzieher: Kontaktzeile = Field(
        default=None, description=EreignisAngaben.model_fields["gerichtsvollzieher"].description
    )
    bestandteile: list[Kennung] = Field(
        default_factory=list[str],
        description=EreignisAngaben.model_fields["bestandteile"].description,
    )

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        grund = _NICHT_IM_EREIGNIS.get(self.typ)
        if grund is not None:
            raise ValueError(grund)
        umwandlung.ereignis(
            self,
            vertreter_id=None if self.vertreter is None else _PLATZHALTER,
            titel_id=None if self.titel is None else _PLATZHALTER,
        )
        return self


class SchriftverkehrPaket(SchriftverkehrEingabe):
    model_config = PAKETKONFIG

    belege: Belege = Field(default_factory=list[str])
    art: Kontaktzeile = Field(
        default=None, description=SchriftverkehrEingabe.model_fields["art"].description
    )
    text: str = Field(max_length=TEXT_SCHRIFTVERKEHR, pattern=NICHT_LEER)

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        umwandlung.schriftverkehr(self)
        return self


class WiedervorlagePaket(WiedervorlageEingabe):
    model_config = PAKETKONFIG

    betreff: Pflichtzeile = Field(
        description=WiedervorlageEingabe.model_fields["betreff"].description
    )

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        umwandlung.wiedervorlage(self)
        return self


class DokumentPaket(Archivdatei, SchriftstueckEingabe):
    """Dokument mit dem Stand des Schriftstücks (E-60); abgelegt und verschlüsselt wie beim
    Hochladen (E-43)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schluessel: Schluessel

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        schriftstueck(self)
        return self


def schriftstueck(dokument: DokumentPaket) -> Schriftstueck:
    """Stand des Schriftstücks (E-60), geprüft wie in der Schnittstelle."""
    return Schriftstueck(
        bezeichnung=dokument.bezeichnung,
        datum_schreiben=dokument.datum_schreiben,
        versendet_am=dokument.versendet_am,
        gegenstandslos=dokument.gegenstandslos,
    )


class Vergleichswert(BaseModel):
    """Restschuld zu einem Stichtag aus dem Programm, aus dem übernommen wird (Gegenprobe).

    Weicht die berechnete Restschuld ab, wird die Akte nicht übernommen, außer die Abweichung
    ist mit Begründung bestätigt; die Begründung steht dann verschlüsselt in der Notiz der Akte
    (E-62).
    """

    model_config = PAKETKONFIG

    stichtag: date
    restschuld: Betrag
    abweichung_bestaetigt: bool = False
    begruendung: str | None = Field(default=None, max_length=BEGRUENDUNG, pattern=NICHT_LEER)

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        if self.begruendung is not None and not self.begruendung.strip():
            self.begruendung = None
        if self.abweichung_bestaetigt and self.begruendung is None:
            msg = "Eine bestätigte Abweichung braucht eine Begründung."
            raise ValueError(msg)
        if self.begruendung is not None and not self.abweichung_bestaetigt:
            msg = "Eine Begründung gibt es nur zu einer bestätigten Abweichung."
            raise ValueError(msg)
        return self


def _doppelt(schluessel: list[str]) -> bool:
    return len(set(schluessel)) != len(schluessel)


def _pruefe_belege(belege: list[str], dokumente: set[str]) -> None:
    if not set(belege) <= dokumente:
        msg = "Ein Beleg nennt kein Dokument dieser Akte oder dieses Eintrags."
        raise ValueError(msg)


class AktePaket(AktentexteEingabe):
    """Eine Akte mit allem, was zu ihr gehört; die Einheit der Übernahme.

    Eine schon übernommene Akte wird übersprungen, nicht geändert. Ohne ``eroeffnet_am`` ist
    der Tag der Eröffnung der Tag der Übernahme (Kap. 4.3, 5.2). Festschreibungen gibt es im
    Paket nicht.

    Eine Akte mit Stand (``mit_stand``, E-65) wird 1:1 übernommen, auch wenn Angaben fehlen;
    sie trägt danach das Zeichen „Stand übernommen“, bis sie als vollständig markiert ist. Eine
    erledigte Forderung kommt mit ``erledigt_am`` als geschlossene Akte mit ihrem letzten Stand,
    ohne Aufgaben zur Nachwirkung.
    """

    model_config = PAKETKONFIG

    herkunft: Herkunftsschluessel
    glaeubiger: Herkunftsschluessel
    notiz: str | None = Field(default=None, max_length=NOTIZ_AKTE)
    eroeffnet_am: date | None = None
    verbraucherdarlehen: bool = False
    oeffentlich_rechtlich: bool = False
    parameter: ParameterPaket
    aktenzeichen: list[AktenzeichenPaket] = Field(default_factory=list[AktenzeichenPaket])
    titel: list[TitelPaket] = Field(default_factory=list[TitelPaket])
    bestandteile: list[BestandteilPaket] = Field(min_length=1)
    zahlungen: list[ZahlungPaket] = Field(default_factory=list[ZahlungPaket])
    ereignisse: list[EreignisPaket] = Field(default_factory=list[EreignisPaket])
    schriftverkehr: list[SchriftverkehrPaket] = Field(default_factory=list[SchriftverkehrPaket])
    wiedervorlagen: list[WiedervorlagePaket] = Field(default_factory=list[WiedervorlagePaket])
    dokumente: list[DokumentPaket] = Field(default_factory=list[DokumentPaket])
    vergleichswert: Vergleichswert | None = None
    mit_stand: bool = Field(
        default=False,
        description="Akte mit Stand: 1:1 übernommen, fehlende Angaben werden danach ergänzt; "
        "sie trägt das Zeichen „Stand übernommen“ (E-65).",
    )
    erledigt_am: date | None = Field(
        default=None,
        description="Nur mit mit_stand: Die Forderung ist erledigt; die Akte wird an diesem Tag "
        "mit ihrem Stand geschlossen, ohne Aufgaben zur Nachwirkung (E-65).",
    )

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        umwandlung.aktenparameter(self.parameter)
        if self.erledigt_am is not None and not self.mit_stand:
            msg = "erledigt_am gibt es nur bei einer Akte mit Stand (mit_stand)."
            raise ValueError(msg)
        if _doppelt([t.schluessel for t in self.titel]):
            msg = "Zwei Titel der Akte haben denselben Schlüssel."
            raise ValueError(msg)
        if _doppelt([d.schluessel for d in self.dokumente]):
            msg = "Zwei Dokumente der Akte haben denselben Schlüssel."
            raise ValueError(msg)
        if _doppelt([b.kennung for b in self.bestandteile]):
            msg = "Zwei Bestandteile der Akte haben dieselbe Kennung."
            raise ValueError(msg)
        titel = {t.schluessel for t in self.titel}
        if any(e.titel is not None and e.titel not in titel for e in self.ereignisse):
            msg = "Ein Ereignis nennt keinen Titel dieser Akte."
            raise ValueError(msg)
        dokumente = {d.schluessel for d in self.dokumente}
        for belege in (
            *(z.belege for z in self.zahlungen),
            *(e.belege for e in self.ereignisse),
            *(s.belege for s in self.schriftverkehr),
        ):
            _pruefe_belege(belege, dokumente)
        notiz = self.notiz_mit_begruendung()
        if notiz is not None and len(notiz) > LAENGE["notiz"]:
            msg = f"Notiz und Begründung zusammen haben höchstens {LAENGE['notiz']:_} Zeichen."
            raise ValueError(msg.replace("_", "."))
        return self

    def notiz_mit_begruendung(self) -> str | None:
        """Die Notiz der Akte; eine Begründung zur Gegenprobe steht nach einer Leerzeile."""
        teile = [
            t
            for t in (self.notiz, self.vergleichswert and self.vergleichswert.begruendung)
            if t is not None and t.strip()
        ]
        return "\n\n".join(teile) if teile else None


class EintragAmGlaeubigerPaket(BaseModel):
    """Schriftverkehr, Wiedervorlagen und Dokumente an einem Gläubiger, ohne Akte (E-57).

    Hat die übernehmende Person am Gläubiger schon eigene Einträge, wird der Eintrag
    übersprungen; so legt ein zweiter Lauf nichts doppelt an.
    """

    model_config = PAKETKONFIG

    glaeubiger: Herkunftsschluessel
    schriftverkehr: list[SchriftverkehrPaket] = Field(default_factory=list[SchriftverkehrPaket])
    wiedervorlagen: list[WiedervorlagePaket] = Field(default_factory=list[WiedervorlagePaket])
    dokumente: list[DokumentPaket] = Field(default_factory=list[DokumentPaket])

    @model_validator(mode="after")
    def _pruefe(self) -> Self:
        if _doppelt([d.schluessel for d in self.dokumente]):
            msg = "Zwei Dokumente des Eintrags haben denselben Schlüssel."
            raise ValueError(msg)
        dokumente = {d.schluessel for d in self.dokumente}
        for s in self.schriftverkehr:
            _pruefe_belege(s.belege, dokumente)
        return self


class GlaeubigerListe(RootModel[list[GlaeubigerPaket]]):
    pass


class VertreterListe(RootModel[list[VertreterPaket]]):
    pass


class AktenListe(RootModel[list[AktePaket]]):
    pass


class EintraegeAmGlaeubiger(RootModel[list[EintragAmGlaeubigerPaket]]):
    pass
