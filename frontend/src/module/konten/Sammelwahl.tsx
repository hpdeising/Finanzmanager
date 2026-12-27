// SPDX-License-Identifier: AGPL-3.0-or-later
// Mehrere ausgewählte Umsätze zusammen einordnen: in eine Kategorie, als Umschichtung oder in einen
// Topf (Fachkonzept Kap. 5.10 und 10, E-68, E-78).
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import {
  kategorisierbar,
  richtungVon,
  UMSCHICHTUNG,
  UMSCHICHTUNG_WERT,
  verschiebeziele,
  waehlbareKategorien,
  type Kategorie,
  type Konto,
  type Umsatz,
} from "./texte";

/** Wert der Auswahl, der die Kategorien entfernt. */
const KEINE = "keine";
/** Vorsatz der Auswahl für einen Topf. */
const TOPF = "topf:";

/** Was die gemeinsame Kategorie ersetzt: vorhandene Kategorien und Aufteilungen. */
function verlust(mit: number, aufgeteilt: number): string {
  const haben = `${mit} davon ${mit === 1 ? "hat" : "haben"} schon eine Kategorie`;
  if (aufgeteilt === 0) return `${haben}. Sie wird ersetzt.`;
  return `${haben}, ${aufgeteilt} ${aufgeteilt === 1 ? "ist" : "sind"} aufgeteilt. Beides wird ersetzt.`;
}

export function Sammelwahl({
  umsaetze,
  konten,
  kategorien,
  aufheben,
  verkleinere,
  fertig,
}: {
  umsaetze: Umsatz[];
  konten: Konto[];
  kategorien: Kategorie[];
  aufheben: () => void;
  /** Nur diese Umsätze bleiben ausgewählt. */
  verkleinere: (umsaetze: Umsatz[]) => void;
  fertig: () => void;
}) {
  const [wahl, setWahl] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const richtungen = [...new Set(umsaetze.map(richtungVon))];
  // Eine Umbuchung lässt sich nur verschieben.
  const frei = umsaetze.every(kategorisierbar);
  const werte: (readonly [string, string])[] = !frei
    ? []
    : [
        ...(richtungen.length === 1 ? waehlbareKategorien(kategorien, richtungen[0]!) : []),
        [KEINE, "Ohne Kategorie"],
        [UMSCHICHTUNG_WERT, UMSCHICHTUNG],
      ];
  const toepfe = verschiebeziele(konten, umsaetze).map(
    ([id, name]) => [`${TOPF}${id}`, name] as const,
  );
  // Wechselt die Auswahl von Ausgaben zu Einnahmen, passt die gewählte Kategorie nicht mehr.
  const gilt = [...werte, ...toepfe].some(([id]) => id === wahl) ? wahl : "";
  const ohne = umsaetze.filter((u) => u.kategorien.length === 0);
  const aufgeteilt = umsaetze.filter((u) => u.kategorien.length > 1).length;
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (gilt === "") return setFehler("Wähle, was mit den Umsätzen geschehen soll.");
    setLaeuft(true);
    const umsatz_ids = umsaetze.map((u) => u.id);
    const { error } = gilt.startsWith(TOPF)
      ? await api.POST("/api/konten/bankkonten/{konto_id}/verschiebung", {
          params: { path: { konto_id: gilt.slice(TOPF.length) } },
          body: { umsatz_ids },
        })
      : gilt === UMSCHICHTUNG_WERT
        ? await api.PUT("/api/konten/umsaetze/umschichtung", { body: { umsatz_ids } })
        : await api.PUT("/api/konten/umsaetze/kategorie", {
            body: { umsatz_ids, kategorie_id: gilt === KEINE ? null : gilt },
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
        aria-label="Alle ausgewählten einordnen"
        value={gilt}
        onChange={(e) => setWahl(e.target.value)}
      >
        <option value="">{frei ? "Kategorie wählen" : "Topf wählen"}</option>
        {werte.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
        {toepfe.length > 0 && (
          <optgroup label="In Topf verschieben">
            {toepfe.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </optgroup>
        )}
      </select>
      <button
        type="submit"
        className="kern-btn kern-btn--primary kern-btn--small"
        disabled={laeuft}
      >
        <span className="kern-label">Übernehmen</span>
      </button>
      <Knopf onClick={aufheben}>Auswahl aufheben</Knopf>
      {frei && !gilt.startsWith(TOPF) && ohne.length < umsaetze.length && (
        <div className="fm-neben">
          <p className="fm-klein" role="status">
            {verlust(umsaetze.length - ohne.length, aufgeteilt)}
          </p>
          {ohne.length > 0 && (
            <Knopf art="secondary" onClick={() => verkleinere(ohne)}>
              Nur die ohne Kategorie
            </Knopf>
          )}
        </div>
      )}
      {frei && richtungen.length > 1 && (
        <p className="fm-klein">
          Einnahmen und Ausgaben haben eigene Kategorien. Wähle für eine Kategorie nur das eine oder
          das andere aus.
        </p>
      )}
    </form>
  );
}
