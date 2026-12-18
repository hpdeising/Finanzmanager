# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was eine Einheit beim Übernehmen in die Hand bekommt (Fachkonzept Kap. 8, E-63).

Der Kontext gilt für genau eine Einheit und genau eine Transaktion. Er nennt die Sitzung der
Laufzeitrolle, den Haushalt, den übernehmenden Benutzer, der Eigentümer des Übernommenen wird,
und den Schlüsselbund zum Verschlüsseln. Dokumente legt die Einheit über ``lege_dokument_an``
ab: Der Kern liest die Datei aus dem Archiv, prüft sie erneut und verschlüsselt sie. Im
Probelauf entsteht dabei keine Datei in der Ablage; den Eintrag in der Datenbank rollt der Kern
am Ende zurück. Scheitert die Einheit im echten Lauf, entfernt der Kern ihre Dateien wieder.
Einen Hinweis zur übernommenen Einheit meldet sie über ``melde_hinweis``; der Bericht nennt ihn
nur, wenn die Einheit übernommen wird.
"""

import os
import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage, Dokument, DokumentUngueltigError, lege_dokument_an
from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.uebernahme.archiv import Archiv
from app.kern.uebernahme.bericht import PaketAbgelehntError
from app.kern.uebernahme.modelle import Archivdatei


class EinheitGescheitertError(Exception):
    """Eine Einheit lässt sich nicht übernehmen.

    ``grund`` steht im Bericht und darf keine personenbezogenen Daten enthalten: keine Namen,
    Aktenzeichen, Beträge mit Personenbezug. ``stelle`` ist ein JSON-Pointer im Paket, wenn der
    Grund an einer bestimmten Stelle innerhalb der Einheit liegt.
    """

    def __init__(self, grund: str, *, stelle: str | None = None) -> None:
        self.grund = grund
        self.stelle = stelle
        super().__init__(grund)


class _Probeablage(Ablage):
    """Ablage für den Probelauf: prüft und verschlüsselt wie die echte, schreibt aber nichts."""

    def __init__(self) -> None:
        pass

    def schreibe(self, dokument_id: uuid.UUID, inhalt: bytes) -> None:
        del dokument_id, inhalt


PROBEABLAGE: Ablage = _Probeablage()


def _gib_der_ablage(ablage: Ablage, dokument_id: uuid.UUID) -> None:
    """Als root (Dienst ``werkzeug``) bekommt die Datei den Eigentümer der Ablage.

    Sonst könnte das Backend, das nicht als root läuft, sie nicht lesen (wie beim
    Wiederherstellen, Kap. 11.1).
    """
    if os.geteuid() == 0:
        verzeichnis = ablage.verzeichnis.stat()
        os.chown(ablage.verzeichnis / str(dokument_id), verzeichnis.st_uid, verzeichnis.st_gid)


@dataclass(slots=True)
class Kontext:
    """Zugang einer Einheit zu Datenbank, Schlüssel und Dokumenten des Pakets."""

    session: Session
    haushalt_id: uuid.UUID
    benutzer_id: uuid.UUID
    """Der übernehmende Benutzer: Eigentümer des Übernommenen und Handelnder im Audit-Log."""
    schluesselbund: Schluesselbund
    _archiv: Archiv
    _ablage: Ablage
    _geschrieben: list[uuid.UUID] = field(default_factory=list[uuid.UUID])
    hinweise: list[str] = field(default_factory=list[str])
    """Hinweise zur Einheit für die Ausgabe des Skripts, je mit Stelle wie bei einem Grund."""

    def melde_hinweis(self, grund: str, *, stelle: str | None = None) -> None:
        """Hinweis zur Einheit, wenn sie übernommen wird; ohne personenbezogene Daten wie bei
        ``EinheitGescheitertError``. Ins Protokoll kommt nur ihre Anzahl."""
        self.hinweise.append(grund if stelle is None else f"{stelle}: {grund}")

    def lege_dokument_an(self, verweis: Archivdatei) -> Dokument:
        """Datei des Verweises verschlüsselt ablegen und das Dokument anlegen (ohne Commit).

        Der Dateiname ist der Name im Archiv ohne ``dokumente/``.

        Raises:
            EinheitGescheitertError: wenn die Datei sich geändert hat oder nicht passt.
        """
        try:
            dokument = lege_dokument_an(
                self.session,
                self._ablage,
                haushalt_id=self.haushalt_id,
                dek=self.schluesselbund.dek,
                dateiname=verweis.datei,
                daten=self._archiv.lies(verweis.datei),
            )
        except (PaketAbgelehntError, DokumentUngueltigError) as fehler:
            raise EinheitGescheitertError(str(fehler)) from None
        if not isinstance(self._ablage, _Probeablage):
            self._geschrieben.append(dokument.id)
            _gib_der_ablage(self._ablage, dokument.id)
        return dokument

    def raeume_auf(self) -> None:
        """Dateien einer gescheiterten Einheit aus der Ablage entfernen."""
        for dokument_id in self._geschrieben:
            self._ablage.loesche(dokument_id)
        self._geschrieben.clear()
