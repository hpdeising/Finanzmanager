# SPDX-License-Identifier: AGPL-3.0-or-later
"""Betriebsart eines Haushalts wechseln (Fachkonzept 11.1, Rechte; E-53, P-22).

Die Betriebsart wählt der Verwalter beim Einladen der zweiten Person. Danach wechselt er sie
nur von ``haushalt_gemeinsam`` nach ``haushalt_getrennt``. Den Weg zurück lässt P-22 offen;
bis zur Klärung gibt es ihn nicht. Nach ``einzel`` wechselt der Haushalt nur von selbst,
wenn nur noch ein Benutzer aktiv ist (E-52).

Was der Wechsel für Akten, Gläubiger und Importe bedeutet, entscheiden die Rechte, nicht
diese Funktion: Sie ändert nur die Spalte. Bestehende Freigaben wirken ab dem Wechsel.
"""

from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart, Haushalt
from app.kern.sicherheit.einladung import GewaehlteBetriebsart
from app.kern.sicherheit.modelle import Benutzer

ERLAUBTE_WECHSEL: Final[frozenset[tuple[Betriebsart, GewaehlteBetriebsart]]] = frozenset(
    {("haushalt_gemeinsam", "haushalt_getrennt")}
)
"""Wechsel, die ein Verwalter auslösen darf (E-53); P-22 hält den Rückweg zu."""


class BetriebsartWechselNichtErlaubtError(Exception):
    """Die Betriebsart wechselt nur ein aktiver Verwalter (E-53)."""


class BetriebsartWechselUnzulaessigError(Exception):
    """Diesen Wechsel gibt es nicht (E-53, P-22)."""


def wechsle_betriebsart(
    session: Session, *, handelnder: Benutzer, ziel: GewaehlteBetriebsart
) -> Haushalt:
    """Betriebsart des Haushalts auf ``ziel`` setzen (ohne Commit; E-53, P-22).

    Ist sie schon ``ziel``, ändert sich nichts. Das Audit-Log hält den Wechsel über den
    Trigger an ``haushalt`` fest (E-55).

    Raises:
        BetriebsartWechselNichtErlaubtError: wenn der Handelnde kein aktiver Verwalter ist.
        BetriebsartWechselUnzulaessigError: wenn der Wechsel nicht erlaubt ist, etwa von
            ``haushalt_getrennt`` nach ``haushalt_gemeinsam`` (P-22) oder aus ``einzel``.
    """
    if not handelnder.verwalter or handelnder.deaktiviert_am is not None:
        msg = "Die Betriebsart wechselt nur ein Verwalter."
        raise BetriebsartWechselNichtErlaubtError(msg)
    haushalt = session.scalars(
        select(Haushalt).where(Haushalt.id == handelnder.haushalt_id).with_for_update()
    ).one()
    if haushalt.betriebsart == ziel:
        return haushalt
    if (haushalt.betriebsart, ziel) not in ERLAUBTE_WECHSEL:
        raise BetriebsartWechselUnzulaessigError(_MELDUNG[haushalt.betriebsart])
    haushalt.betriebsart = ziel
    session.flush()
    return haushalt


_MELDUNG: Final[dict[Betriebsart, str]] = {
    "einzel": (
        "Mit nur einer Person gibt es keine Betriebsart zu wechseln; sie wird beim Einladen "
        "der zweiten Person gewählt."
    ),
    "haushalt_getrennt": (
        "Ein getrennter Haushalt lässt sich nicht wieder für alle öffnen (offener Prüfpunkt P-22)."
    ),
    "haushalt_gemeinsam": "Diesen Wechsel gibt es nicht.",
}
