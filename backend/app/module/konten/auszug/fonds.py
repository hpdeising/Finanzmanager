# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Programm von einem Geldmarktfonds schon weiß, und was ein neuer Auszug daran ändert
(Fachkonzept Kap. 5.11, 8; E-84)."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import Texttabelle, lies_texte, setze_texte
from app.module.konten.auszug.fondsereignis import (
    Ereignis,
    Fondsart,
    Fondsauszug,
    anfang_fehlt,
    wiederangelegt,
)
from app.module.konten.auszug.geldmarkt import Bekannte, ereignisse_von, fonds_von, merkmal_von
from app.module.konten.db import (
    FONDSZEILE,
    UMSATZ,
    Auszugsformat,
    Bankkonto,
    Fondszeile,
    Kontotyp,
    Umsatzimport,
    Umsatzstand,
    UmsatzZeile,
)


@dataclass(frozen=True, slots=True)
class Fondslage:
    """Was außer den Umsätzen der Datei zu tun ist."""

    bekannte: Bekannte = field(repr=False)
    zu_merken: tuple[Ereignis, ...] = field(default=(), repr=False)
    zu_vergessen: tuple[uuid.UUID, ...] = ()
    """Gemerkte Käufe, die sich als Zugang herausstellen; sie stehen jetzt in der Datei."""
    zu_stornieren: tuple[uuid.UUID, ...] = ()
    """Gebuchte Käufe, die sich als Wiederanlage herausstellen."""
    wieder_da: frozenset[str] = field(default=frozenset(), repr=False)
    """Merkmale der Käufe unter ``zu_vergessen``. Ihren früheren Umsatz hat das Programm storniert,
    nicht die Person."""
    anfang_fehlt: bool = False


def _merkmal(bund: Schluesselbund, tabelle: Texttabelle, zeile: object) -> str | None:
    text = lies_texte(bund, tabelle, zeile)["merkmal"]
    return text if isinstance(text, str) else None


def lies_lage(
    session: Session, person: Person, bund: Schluesselbund, fonds: Fondsauszug
) -> Fondslage:
    """Vergleicht den Auszug mit allem, was von diesem Fonds schon gespeichert ist."""
    eigene = select(Bankkonto.id).where(Bankkonto.eigentuemer_id == person.benutzer_id)
    gesucht = (fonds.isin, fonds.waehrung)
    umsaetze: dict[Ereignis, str] = {}
    ids: dict[Ereignis, list[uuid.UUID]] = {}
    geltende: set[Ereignis] = set()
    for zeile in session.scalars(
        select(UmsatzZeile)
        .where(
            UmsatzZeile.merkmal.is_not(None),
            UmsatzZeile.bankkonto_id.in_(
                eigene.where(
                    or_(
                        Bankkonto.art == Kontotyp.GELDMARKTFONDS.value,
                        Bankkonto.id.in_(
                            select(Umsatzimport.bankkonto_id).where(
                                Umsatzimport.format == Auszugsformat.REVOLUT_GELDMARKT.value
                            )
                        ),
                    )
                )
            ),
        )
        .order_by(UmsatzZeile.angelegt_am, UmsatzZeile.id)
    ):
        merkmal = _merkmal(bund, UMSATZ, zeile)
        if merkmal is None or fonds_von(merkmal) != gesucht:
            continue
        for e in ereignisse_von(merkmal):
            umsaetze.setdefault(e, merkmal)
            if zeile.stand != Umsatzstand.STORNIERT.value:
                geltende.add(e)
                ids.setdefault(e, []).append(zeile.id)
    gemerkte: dict[Ereignis, list[uuid.UUID]] = {}
    for eintrag in session.scalars(select(Fondszeile).where(Fondszeile.bankkonto_id.in_(eigene))):
        merkmal = _merkmal(bund, FONDSZEILE, eintrag)
        if merkmal is not None and fonds_von(merkmal) == gesucht:
            for e in ereignisse_von(merkmal):
                gemerkte.setdefault(e, []).append(eintrag.id)
    return _vergleiche(fonds, umsaetze, ids, geltende, gemerkte)


def _vergleiche(
    fonds: Fondsauszug,
    umsaetze: Mapping[Ereignis, str],
    ids: Mapping[Ereignis, Sequence[uuid.UUID]],
    geltende: Collection[Ereignis],
    gemerkte: Mapping[Ereignis, Sequence[uuid.UUID]],
) -> Fondslage:
    wieder = wiederangelegt({*fonds.ereignisse, *umsaetze, *gemerkte})
    kein_zugang = [
        e for e in gemerkte if e.art is Fondsart.KAUF and e not in wieder and e not in geltende
    ]
    return Fondslage(
        bekannte=Bekannte(umsaetze, tuple(gemerkte)),
        zu_merken=tuple(
            sorted(
                (
                    e
                    for e in {*fonds.ereignisse, *geltende}
                    if (e.art is Fondsart.WIEDERANLAGE or e in wieder) and e not in gemerkte
                ),
                key=lambda e: e.folge,
            )
        ),
        zu_vergessen=tuple(i for e in kein_zugang for i in gemerkte[e]),
        zu_stornieren=tuple(i for e in wieder if e in ids for i in ids[e]),
        wieder_da=frozenset(merkmal_von(fonds, [e]) for e in kein_zugang),
        anfang_fehlt=anfang_fehlt({*fonds.ereignisse, *geltende, *gemerkte}),
    )


def merke(
    session: Session,
    bund: Schluesselbund,
    *,
    konto: Bankkonto,
    datei_id: uuid.UUID,
    fonds: Fondsauszug,
    lage: Fondslage,
) -> None:
    """Wiederanlagen für den nächsten Auszug speichern; aus ihnen wird kein Umsatz."""
    for eintrag in session.scalars(select(Fondszeile).where(Fondszeile.id.in_(lage.zu_vergessen))):
        session.delete(eintrag)
    for ereignis in lage.zu_merken:
        eintrag = Fondszeile(
            id=uuid.uuid4(),  # steht in den Zusatzdaten des Texts
            haushalt_id=konto.haushalt_id,
            bankkonto_id=konto.id,
            datei_id=datei_id,
        )
        setze_texte(bund, FONDSZEILE, eintrag, {"merkmal": merkmal_von(fonds, [ereignis])})
        session.add(eintrag)
    session.flush()
