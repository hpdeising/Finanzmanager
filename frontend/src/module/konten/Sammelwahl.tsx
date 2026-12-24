// SPDX-License-Identifier: AGPL-3.0-or-later
// Mehreren ausgewählten Umsätzen zusammen eine Kategorie geben (Fachkonzept Kap. 10, E-68).
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { richtungVon, waehlbareKategorien, type Kategorie, type Umsatz } from "./texte";

/** Wert der Auswahl, der die Kategorien entfernt. */
const KEINE = "keine";

export function Sammelwahl({
  umsaetze,
  kategorien,
  aufheben,
  fertig,
}: {
  umsaetze: Umsatz[];
  kategorien: Kategorie[];
  aufheben: () => void;
  fertig: () => void;
}) {
  const [kategorie, setKategorie] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const richtungen = [...new Set(umsaetze.map(richtungVon))];
  const werte = richtungen.length === 1 ? waehlbareKategorien(kategorien, richtungen[0]!) : [];
  // Wechselt die Auswahl von Ausgaben zu Einnahmen, passt die gewählte Kategorie nicht mehr.
  const gilt = kategorie === KEINE || werte.some(([id]) => id === kategorie) ? kategorie : "";
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (gilt === "") return setFehler("Wähle eine Kategorie.");
    setLaeuft(true);
    const { error } = await api.PUT("/api/konten/umsaetze/kategorie", {
      body: {
        umsatz_ids: umsaetze.map((u) => u.id),
        kategorie_id: gilt === KEINE ? null : gilt,
      },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form
      className="fm-sammelwahl"
      onSubmit={(e) => void absenden(e)}
      aria-label="Ausgewählte Umsätze"
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="fm-fett" role="status">
        {umsaetze.length} ausgewählt
      </p>
      <select
        className="fm-zeilenwahl"
        aria-label="Kategorie für alle ausgewählten"
        value={gilt}
        onChange={(e) => setKategorie(e.target.value)}
      >
        <option value="">Kategorie wählen</option>
        {werte.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
        <option value={KEINE}>Ohne Kategorie</option>
      </select>
      <button
        type="submit"
        className="kern-btn kern-btn--primary kern-btn--small"
        disabled={laeuft}
      >
        <span className="kern-label">Übernehmen</span>
      </button>
      <Knopf onClick={aufheben}>Auswahl aufheben</Knopf>
      {richtungen.length > 1 && (
        <p className="fm-klein">
          Einnahmen und Ausgaben haben eigene Kategorien. Wähle nur das eine oder das andere aus.
        </p>
      )}
    </form>
  );
}
