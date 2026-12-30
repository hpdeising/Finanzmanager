# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kontoauszug einlesen: den Plan schreiben (Fachkonzept Kap. 5.10, 8; E-68, E-78).

Anders als der Import für Verbindlichkeiten speichert dieser jede Zeile, auch Gutschriften und
Rückbuchungen. Mögliche Dubletten werden markiert, nie verworfen, und zählen erst nach der
Bestätigung. Alles geschieht in einer Transaktion und in wenigen Anweisungen, gleich wie lang die
Datei ist. Ohne Commit.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import setze_texte
from app.module.konten.auszug.datei import Einordnung, Neu, Ort
from app.module.konten.auszug.erkennung import Erkannt, Weg, lies_gemerkte
from app.module.konten.auszug.fonds import merke
from app.module.konten.auszug.plan import Auszug, Kontoplan, Plan, offene_frage, plane
from app.module.konten.auszug.rechnung import Art, Planzeile
from app.module.konten.auszug.umbuchung import Paar, Platz
from app.module.konten.auszug.vorlagen import VORLAGEN
from app.module.konten.buchung import Weise
from app.module.konten.db import (
    KONTOMERKMAL,
    Bankkonto,
    Gegenseite,
    Kontomerkmal,
    Kontotyp,
    Umbuchung,
    Umsatzimport,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.gegenseiten import (
    lade_antworten,
    lege_fest,
    merke_inhaber,
    ordne_ein,
    verbinde_mit_ziel,
)
from app.module.konten.kategorien import (
    gebuehrenkategorie,
    ohne_kategorie,
    richtung_von,
    schichte_um,
    sperre_eigene_konten,
    zinskategorie,
)
from app.module.konten.konten import Kontoangaben, gepruefte_iban, lege_bankkonto_an
from app.module.konten.stand import gruppe_von, setze_fixpunkt, ziehe_anfang_nach
from app.module.konten.toepfe import trage_staende_ein
from app.module.konten.umsaetze import frage_enthalten, neue_zeile
from app.module.konten.zeilen import (
    Auszugsangaben,
    Buchungsauftrag,
    Umzug,
    buche_zeilen,
    konten_von,
    storniere_zeilen,
    ziehe_um,
)

_NAMENSRAUM: Final = 1262442581
"""Für die Sperre je Person: Neue Konten gibt es noch nicht, sie lassen sich nicht sperren."""


@dataclass(frozen=True, slots=True)
class Eingelesen:
    datei_id: uuid.UUID | None
    """Fehlt, wenn die Datei keinen neuen Umsatz enthielt."""
    konten: Mapping[int, uuid.UUID]
    """Konto je Nummer in der Vorschau."""
    importe: Mapping[int, uuid.UUID]
    neu: int
    nachgetragen: int


def zeige_vorschau(
    session: Session, *, person: Person, bund: Schluesselbund, auszug: Auszug
) -> Plan:
    """Was ``lies_ein`` mit dieser Datei täte; gespeichert wird nichts.

    Raises:
        UnbekanntError, KeinRechtError, NichtMoeglichError, EingabeUngueltigError: siehe
            ``lies_ein``. Eine fehlende Antwort oder Bestätigung ist hier kein Fehler.
    """
    return plane(session, person, bund, auszug)


def lies_ein(
    session: Session, *, person: Person, bund: Schluesselbund, auszug: Auszug
) -> Eingelesen:
    """Die ganze Datei speichern und buchen, ganz oder gar nicht.

    Raises:
        UnbekanntError, KeinRechtError, NichtMoeglichError, EingabeUngueltigError: siehe ``plane``.
        EingabeUngueltigError: auch, wenn eine Antwort oder Bestätigung fehlt.
    """
    session.execute(
        select(func.pg_advisory_xact_lock(_NAMENSRAUM, func.hashtext(str(person.benutzer_id))))
    )
    sperre_eigene_konten(session, person)
    plan = plane(session, person, bund, auszug)
    _pruefe_antworten(auszug, plan)
    return _Schreiber(session, person, bund, auszug, plan).schreibe()


def _pruefe_antworten(auszug: Auszug, plan: Plan) -> None:
    if (plan.datei.luecken or plan.datei.fehler) and not auszug.trotz_luecken:
        msg = (
            "In der Datei fehlen Zeilen, oder einige sind nicht lesbar. Bestätige in der Vorschau,"
            " dass du sie trotzdem einlesen willst."
        )
        raise EingabeUngueltigError(msg)
    if any(k.weg is Weg.OFFEN for k in plan.erkennung.konten):
        msg = "Die Datei nennt kein Konto. Wähle, in welches Konto du sie einlesen willst."
        raise EingabeUngueltigError(msg)
    if any(k.ungeklaert for k in plan.erkennung.konten):
        msg = (
            "Du hast schon ein Konto bei dieser Bank. Beantworte in der Vorschau, ob es dasselbe"
            " ist."
        )
        raise EingabeUngueltigError(msg)
    tag = offene_frage(plan)
    if tag is not None:
        raise EingabeUngueltigError(frage_enthalten(tag))


@dataclass(slots=True)
class _Schreiber:
    session: Session
    person: Person
    bund: Schluesselbund
    auszug: Auszug
    plan: Plan
    neue: dict[Neu, Bankkonto] = field(default_factory=dict[Neu, Bankkonto])
    umsaetze: dict[Platz, UmsatzZeile] = field(default_factory=dict[Platz, UmsatzZeile])
    """Umsatz je Zeile der Datei."""
    gegenseiten: dict[str, uuid.UUID] = field(default_factory=dict[str, uuid.UUID])
    """Antwort je Kennung, nach der neue Umsätze eingeordnet werden (E-80)."""
    ungespeichert: list[UmsatzZeile] = field(default_factory=list[UmsatzZeile])
    """Neue Umsätze; sie kommen erst mit ihrer Buchung in die Datenbank."""

    def schreibe(self) -> Eingelesen:
        self._lege_konten_an()
        self._merke_konten()
        festgelegt = self._lege_gegenseiten_fest()
        gespeichert = self._lade()
        # Auch Konten, aus denen nur Umsätze wegziehen, bekommen danach einen neuen Anfang.
        betroffen = {z.bankkonto_id for z in gespeichert.values()}
        for plan in self.plan.konten:
            betroffen.add(self._konto(plan.ort).id)
            if plan.neuer_fixpunkt:
                setze_fixpunkt(self.session, self._konto(plan.ort), plan.fixpunkt)
        auftraege = self._uebernimm_fruehere(gespeichert)
        datei_id = uuid.uuid4()
        importe = {
            plan.erkannt.nummer: import_id
            for plan in self.plan.konten
            if (import_id := self._speichere_neue(plan, datei_id, auftraege)) is not None
        }
        self._buche(auftraege)
        self._ordne_gespeicherte_ein(festgelegt)
        betroffen |= self._schliesse_fonds_ab(datei_id)
        self._trage_topfstaende_ein()
        for konto in self._anzufassende(betroffen):
            ziehe_anfang_nach(self.session, konto)
        return Eingelesen(
            datei_id=datei_id if importe else None,
            konten={p.erkannt.nummer: self._konto(p.ort).id for p in self.plan.konten},
            importe=importe,
            neu=sum(p.anzahl(Art.NEU) for p in self.plan.konten),
            nachgetragen=sum(p.anzahl(Art.NACHTRAG, Art.UMZUG) for p in self.plan.konten),
        )

    # --- Konten ---------------------------------------------------------------------------------

    def _konto(self, ort: Ort) -> Bankkonto:
        return self.neue[ort] if isinstance(ort, Neu) else self.session.get_one(Bankkonto, ort)

    def _lege_konten_an(self) -> None:
        erkennung = self.plan.erkennung
        for konto in erkennung.konten:
            if konto.neu:
                self._lege_an(konto, konto.hauptkonto)
        for topf in erkennung.toepfe:
            uebergeordnet = next(k for k in erkennung.konten if k.nummer == topf.gehoert_zu).ort
            if topf.neu and uebergeordnet is not None:
                self._lege_an(topf, uebergeordnet, topf=True)

    def _lege_an(self, erkannt: Erkannt, unter: Ort | None, *, topf: bool = False) -> None:
        vorlage = next(
            (v for name, v in VORLAGEN.items() if name.value == erkannt.kennung.vorlage), None
        )
        konto_id = lege_bankkonto_an(
            self.session,
            person=self.person,
            bund=self.bund,
            angaben=Kontoangaben(
                art=erkannt.art,
                name=erkannt.name,
                bank=None if vorlage is None or topf else vorlage.bank,
                iban=None if topf else _gueltige_iban(erkannt.kennung.iban),
                waehrung=erkannt.waehrung,
                hauptkonto_id=None if unter is None else self._konto(unter).id,
                topf=topf,
            ),
        )
        self.neue[Neu(erkannt.nummer)] = self.session.get_one(Bankkonto, konto_id)

    def _merke_konten(self) -> None:
        """Jede Entscheidung gilt beim nächsten Auszug ohne Nachfrage (Kap. 8)."""
        merkmale = {
            e.kennung.als_text(): None if e.ort is None else self._konto(e.ort).id
            for e in (*self.plan.erkennung.konten, *self.plan.erkennung.toepfe)
            if e.kennung.nennt_konto and self._gibt_es(e)
        }
        vorhanden = {
            text: eintrag
            for text, eintrag in lies_gemerkte(self.session, self.person, self.bund)
            if text in merkmale
        }
        for text, konto_id in merkmale.items():
            if text in vorhanden:
                vorhanden[text].bankkonto_id = konto_id
                continue
            eintrag = Kontomerkmal(
                id=uuid.uuid4(),  # steht in den Zusatzdaten des Texts
                haushalt_id=self.person.haushalt_id,
                eigentuemer_id=self.person.benutzer_id,
                bankkonto_id=konto_id,
            )
            setze_texte(self.bund, KONTOMERKMAL, eintrag, {"merkmal": text})
            self.session.add(eintrag)
        self.session.flush()

    def _lege_gegenseiten_fest(self) -> dict[str, Gegenseite]:
        """Eigene Konten, die nur als Gegenseite vorkommen (Kap. 5.10, E-80)."""
        merke_inhaber(self.session, self.person, self.bund, self.auszug.datei.inhaber)
        festgelegt = lege_fest(
            self.session,
            person=self.person,
            bund=self.bund,
            antworten=self.plan.gegenseiten.wahlen,
            vorschlaege={v.hinweis.kennung: v for v in self.plan.gegenseiten.vorschlaege},
            konto_von=lambda ort: self._konto(ort).id,
        )
        antworten = lade_antworten(self.session, self.person, self.bund)
        self.gegenseiten = {kennung: a.id for kennung, a in antworten.items()}
        return festgelegt

    def _ordne_gespeicherte_ein(self, festgelegt: Mapping[str, Gegenseite]) -> None:
        """Eine Antwort gilt auch für frühere Umsätze (Kap. 8)."""
        if not festgelegt:
            return
        ordne_ein(
            self.session,
            festgelegt,
            self.plan.gegenseiten.gespeicherte,
            {w.kennung for w in self.plan.gegenseiten.wahlen if w.mitnehmen},
        )
        verbinde_mit_ziel(
            self.session,
            person=self.person,
            bund=self.bund,
            konto_ids={g.bankkonto_id for g in festgelegt.values() if g.bankkonto_id is not None},
        )

    def _auftrag(self, z: Planzeile, konto: Bankkonto, umsatz: UmsatzZeile) -> Buchungsauftrag:
        """Einnahme oder Ausgabe, oder Umschichtung, wenn die Gegenseite ein eigenes Konto ist."""
        if z.zeile.einordnung is Einordnung.UMSCHICHTUNG:
            return Buchungsauftrag(konto, umsatz, Weise.UMSCHICHTUNG)
        kennung = self.plan.gegenseiten.neue.get(z.zeile.nummer)
        if kennung is None:
            return Buchungsauftrag(konto, umsatz)
        return Buchungsauftrag(
            konto, umsatz, Weise.UMSCHICHTUNG, gegenseite_id=self.gegenseiten[kennung]
        )

    def _trage_topfstaende_ein(self) -> None:
        """Stände, die die Person in der Vorschau angegeben hat; sie gelten nach dem letzten
        Umsatz, also mit denen dieser Datei (Kap. 5.10, Nummer 9)."""
        for plan in self.plan.konten:
            staende = {
                self._konto(t.ort).id: t.stand for t in plan.toepfe if t.ohne_angabe is not None
            }
            if staende:
                self.session.flush()
                gruppe = gruppe_von(self.session, self._konto(plan.ort))
                trage_staende_ein(self.session, gruppe, staende)

    # --- Geldmarktfonds -------------------------------------------------------------------------

    def _schliesse_fonds_ab(self, datei_id: uuid.UUID) -> set[uuid.UUID]:
        """Was der Auszug eines Geldmarktfonds außer neuen Umsätzen ändert (Kap. 5.11, E-84).
        Liefert die Konten, aus denen Umsätze wegfallen."""
        lage, fonds = self.plan.fonds, self.plan.datei.fonds
        if lage is None or fonds is None or not self.plan.konten:
            return set()
        [plan] = self.plan.konten
        konto = self._konto(plan.ort)
        konto.art = Kontotyp.GELDMARKTFONDS.value
        zugaenge = [
            z
            for z in self.session.scalars(
                select(UmsatzZeile)
                .where(UmsatzZeile.id.in_(lage.zu_stornieren))
                .execution_options(populate_existing=True)
            )
            if z.stand != Umsatzstand.STORNIERT.value
        ]
        if zugaenge:
            storniere_zeilen(self.session, zugaenge)
        merke(self.session, self.bund, konto=konto, datei_id=datei_id, fonds=fonds, lage=lage)
        zeilen = [(z.zeile, self.umsaetze.get(z.zeile.nummer)) for z in plan.zeilen]
        gebucht = [(z, u) for z, u in zeilen if u is not None and u.buchung_id is not None]
        self._ordne_zinsen_zu([u for z, u in gebucht if z.einordnung is Einordnung.ZINS])
        # Umsätze aus einem früheren freien Import, die bisher Einnahme oder Ausgabe waren.
        umschichtungen = {u.id: u for z, u in gebucht if z.einordnung is Einordnung.UMSCHICHTUNG}
        frei = self.session.scalars(
            select(UmsatzZeile.id).where(UmsatzZeile.id.in_(umschichtungen), ohne_kategorie())
        ).all()
        if frei:
            schichte_um(self.session, [umschichtungen[i] for i in frei])
        return {z.bankkonto_id for z in zugaenge}

    def _ordne_zinsen_zu(self, umsaetze: Sequence[UmsatzZeile]) -> None:
        """Die Kategorie der Grundausstattung, wenn die Person sie so noch hat."""
        ohne = set(
            self.session.scalars(
                select(UmsatzZeile.id).where(
                    UmsatzZeile.id.in_([u.id for u in umsaetze]), ohne_kategorie()
                )
            )
        )
        kategorien = {
            richtung: zinskategorie(
                self.session, person=self.person, bund=self.bund, richtung=richtung
            )
            for richtung in {richtung_von(u.betrag) for u in umsaetze}
        }
        for umsatz in umsaetze:
            kategorie_id = kategorien[richtung_von(umsatz.betrag)]
            if umsatz.id in ohne and kategorie_id is not None:
                self.session.add(
                    UmsatzKategorie(
                        umsatz_id=umsatz.id, kategorie_id=kategorie_id, betrag=umsatz.betrag
                    )
                )
        self.session.flush()

    def _gibt_es(self, erkannt: Erkannt) -> bool:
        """Töpfe eines ausgelassenen Kontos legt niemand an."""
        return not isinstance(erkannt.ort, Neu) or erkannt.ort in self.neue

    def _anzufassende(self, konto_ids: set[uuid.UUID]) -> list[Bankkonto]:
        """Je Konto mit seinen Töpfen einmal."""
        ergebnis: dict[uuid.UUID, Bankkonto] = {}
        for konto_id in konto_ids:
            konto = self.session.get_one(Bankkonto, konto_id)
            if konto.topf and konto.hauptkonto_id is not None:
                konto = self.session.get_one(Bankkonto, konto.hauptkonto_id)
            ergebnis[konto.id] = konto
        return list(ergebnis.values())

    # --- Umsätze --------------------------------------------------------------------------------

    def _lade(self) -> dict[uuid.UUID, UmsatzZeile]:
        """Gespeicherte Umsätze, die der Plan ändert oder verknüpft."""
        ids = {
            z.bestand.id
            for plan in self.plan.konten
            for z in plan.zeilen
            if z.bestand is not None and z.art in (Art.NACHTRAG, Art.UMZUG)
        }
        plaetze = {s.platz for p in self.plan.paare for s in (p.abgang, p.zugang)}
        ids |= {p for p in plaetze if isinstance(p, uuid.UUID)}
        ids |= {
            z.bestand.id
            for plan in self.plan.konten
            for z in plan.zeilen
            if z.bestand is not None and z.zeile.nummer in plaetze
        }
        zeilen = self.session.scalars(
            select(UmsatzZeile)
            .where(UmsatzZeile.id.in_(ids))
            .execution_options(populate_existing=True)
        )
        gespeichert = {z.id: z for z in zeilen}
        self.umsaetze |= {p: gespeichert[p] for p in plaetze if isinstance(p, uuid.UUID)}
        return gespeichert

    def _uebernimm_fruehere(
        self, gespeichert: Mapping[uuid.UUID, UmsatzZeile]
    ) -> list[Buchungsauftrag]:
        """Merkmale nachtragen und umziehen. Liefert, was danach erst zu buchen ist."""
        umzuege: list[tuple[Planzeile, Umzug]] = []
        auftraege: list[Buchungsauftrag] = []
        for plan in self.plan.konten:
            for z in plan.zeilen:
                if z.bestand is None or z.bestand.id not in gespeichert:
                    continue
                umsatz = gespeichert[z.bestand.id]
                self.umsaetze[z.zeile.nummer] = umsatz
                if z.art is Art.UMZUG and umsatz.stand == Umsatzstand.GEBUCHT.value:
                    angaben = None if z.wie_gespeichert else _angaben(z)
                    umzuege.append((z, Umzug(umsatz, self._konto(z.ort), angaben)))
                elif z.art is Art.UMZUG or (
                    z.art is Art.NACHTRAG and z.bestand.stand is Umsatzstand.MOEGLICHE_DUBLETTE
                ):
                    # Noch ohne Buchung: Er war nur eine mögliche Dublette einer anderen Zeile.
                    auftraege.append(self._zaehle(z, umsatz))
                elif z.art is Art.NACHTRAG:
                    _angaben(z).trage_ein(self.bund, umsatz)
        neue = ziehe_um(self.session, self.bund, [u for _, u in umzuege])
        for z, umzug in umzuege:
            self.umsaetze[z.zeile.nummer] = neue[umzug.zeile.id]
        return auftraege

    def _zaehle(self, z: Planzeile, umsatz: UmsatzZeile) -> Buchungsauftrag:
        """Eine mögliche Dublette übernehmen, die sich als eigener Umsatz herausstellt. Steht sie
        woanders oder anders da als in der Datei, wird sie storniert und neu geschrieben."""
        angaben = _angaben(z)
        konto = self._konto(z.ort)
        if (umsatz.bankkonto_id, umsatz.buchungstag, umsatz.betrag) != (
            konto.id,
            angaben.buchungstag,
            angaben.betrag,
        ):
            umsatz.stand = Umsatzstand.STORNIERT.value
            umsatz = neue_zeile(
                konto=konto,
                bund=self.bund,
                angaben=z.zeile.angaben,
                import_id=umsatz.import_id,
                position=umsatz.position,
            )
            self.ungespeichert.append(umsatz)
            self.umsaetze[z.zeile.nummer] = umsatz
        else:
            angaben.trage_ein(self.bund, umsatz)
        umsatz.nach_stand = False
        return self._auftrag(z, konto, umsatz)

    def _speichere_neue(
        self, plan: Kontoplan, datei_id: uuid.UUID, auftraege: list[Buchungsauftrag]
    ) -> uuid.UUID | None:
        zeilen = [z for z in plan.zeilen if z.art is Art.NEU]
        if not zeilen:
            return None
        schluss = plan.salden.schlusssaldo
        tage = [z.tag for z in zeilen]
        lauf = Umsatzimport(
            id=uuid.uuid4(),
            haushalt_id=self.person.haushalt_id,
            bankkonto_id=self._konto(plan.ort).id,
            datei_id=datei_id,
            format=self.plan.datei.format.value,
            zeilen=len(zeilen),
            von=min(tage),
            bis=max(tage),
            schlusssaldo=None if schluss is None else schluss.betrag,
            schlusssaldo_am=None if schluss is None else schluss.tag,
        )
        self.session.add(lauf)
        self.session.flush()
        ids: dict[int, uuid.UUID] = {}
        for platz, z in enumerate(plan.zeilen):
            if z.art is not Art.NEU:
                continue
            konto = self._konto(z.ort)
            umsatz = neue_zeile(
                konto=konto,
                bund=self.bund,
                angaben=z.zeile.angaben,
                gleicht_id=ids[z.gleicht] if isinstance(z.gleicht, int) else z.gleicht,
                import_id=lauf.id,
                position=z.zeile.position,
                nach_stand=z.nach_stand,
            )
            ids[platz] = umsatz.id
            self.umsaetze[z.zeile.nummer] = umsatz
            self.ungespeichert.append(umsatz)
            if z.gleicht is None:
                auftraege.append(self._auftrag(z, konto, umsatz))
        return lauf.id

    def _buche(self, auftraege: Sequence[Buchungsauftrag]) -> None:
        """Alles auf einmal, Umbuchungen gleich als solche."""
        kategorie_id = gebuehrenkategorie(self.session, person=self.person, bund=self.bund)
        je_umsatz = {a.zeile.id: a for a in auftraege}
        seiten = [self.umsaetze[s.platz] for p in self.plan.paare for s in (p.abgang, p.zugang)]
        konten = konten_von(self.session, seiten)
        for paar in self.plan.paare:
            weise = Weise.UMTAUSCH if paar.umtausch else Weise.UMBUCHUNG
            for seite, gebuehr in ((paar.abgang, paar.gebuehr), (paar.zugang, None)):
                umsatz = self.umsaetze[seite.platz]
                bisher = je_umsatz.get(umsatz.id)
                je_umsatz[umsatz.id] = Buchungsauftrag(
                    konten[umsatz.bankkonto_id],
                    umsatz,
                    weise,
                    gebuehr,
                    gegenseite_id=None if bisher is None else bisher.gegenseite_id,
                )
        buche_zeilen(self.session, list(je_umsatz.values()))
        self.session.add_all(self.ungespeichert)
        self.session.flush()
        self.session.add_all(self._umbuchung(p, kategorie_id) for p in self.plan.paare)
        self.session.flush()

    def _umbuchung(self, paar: Paar, kategorie_id: uuid.UUID | None) -> Umbuchung:
        return Umbuchung(
            abgang_id=self.umsaetze[paar.abgang.platz].id,
            zugang_id=self.umsaetze[paar.zugang.platz].id,
            gebuehr=paar.gebuehr,
            gebuehr_kategorie_id=None if paar.gebuehr is None else kategorie_id,
        )


def _angaben(z: Planzeile) -> Auszugsangaben:
    angaben = z.zeile.angaben
    return Auszugsangaben(
        buchungstag=angaben.buchungstag,
        betrag=angaben.betrag,
        merkmal=angaben.merkmal or "",
        begonnen_am=angaben.begonnen_am,
        gebuehr=angaben.gebuehr,
    )


def _gueltige_iban(iban: str | None) -> str | None:
    """Die IBAN der Datei; stimmt sie nicht, bleibt das Feld leer und die Person trägt sie ein."""
    try:
        return gepruefte_iban(iban)
    except EingabeUngueltigError:
        return None
