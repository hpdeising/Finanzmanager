// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Umsatz in der Liste (Fachkonzept Kap. 10, E-68): eine Zeile mit Tag, Gegenüber, Zweck,
// Kategorie und Betrag. Die Kategorie steht direkt zur Wahl; alles Weitere öffnet der Titel.
import { useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Knopf } from "../../kern/formular";
import { formatiereBetrag, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { setzeKategorien } from "./KategorieWahl";
import {
  kategorisierbar,
  kontotitel,
  NICHT_LESBAR,
  richtungVon,
  umsatztitel,
  UMSCHICHTUNG,
  UMSCHICHTUNG_WERT,
  UMSATZSTAND,
  verschiebbar,
  waehlbareKategorien,
  type Kategorie,
  type Konto,
  type Umsatz,
} from "./texte";
import { ImmerVerwenden } from "./ImmerVerwenden";
import { Umsatzdetails, zugehoerigkeit } from "./Umsatzdetails";

/** Wert der Auswahl für einen Umsatz, der auf mehrere Kategorien verteilt ist. */
const AUFGETEILT = "aufgeteilt";

/** Warum eine Zeile vielleicht doppelt ist. */
function grund(u: Umsatz): string {
  const g = u.gleicht;
  if (!g) return "Am selben Tag gibt es schon einen Umsatz mit gleichem Betrag und Zweck.";
  if (g.selbe_datei) return "Diese Zeile steht in derselben Datei noch einmal.";
  const wer = g.gegenueber ?? g.verwendungszweck;
  const welcher = `Umsatz vom ${formatiereDatum(g.buchungstag)}${wer ? `, „${wer}“` : ""}`;
  if (g.stand === "storniert") {
    return `Der gleiche ${welcher}${wer ? "," : ""} ist inzwischen storniert.`;
  }
  return g.herkunft === "hand"
    ? `Gleicher Betrag wie der ${welcher}, den du von Hand erfasst hast.`
    : `Gleicht dem ${welcher}, aus einem früheren Auszug.`;
}

function Kategorieauswahl({
  umsatz: u,
  name,
  kategorien,
  gewaehlt,
}: {
  umsatz: Umsatz;
  name: string;
  kategorien: Kategorie[];
  gewaehlt: (id: string) => void;
}) {
  const benutzt = u.kategorien.map((k) => k.kategorie_id);
  const geteilt = benutzt.length > 1;
  return (
    <select
      className="fm-zeilenwahl"
      aria-label={`Kategorie: ${name}`}
      value={geteilt ? AUFGETEILT : (benutzt[0] ?? "")}
      onChange={(e) => gewaehlt(e.target.value)}
    >
      <option value="">Ohne Kategorie</option>
      {geteilt && (
        <option value={AUFGETEILT} disabled>
          {u.kategorien.map((k) => k.name ?? NICHT_LESBAR).join(" + ")}
        </option>
      )}
      {waehlbareKategorien(kategorien, richtungVon(u), benutzt).map(([id, text]) => (
        <option key={id} value={id}>
          {text}
        </option>
      ))}
      <option value={UMSCHICHTUNG_WERT}>{UMSCHICHTUNG}</option>
    </select>
  );
}

export function Umsatzzeile({
  umsatz: u,
  konten,
  kategorien,
  mitKonto,
  ausgewaehlt,
  waehle,
  ersetze,
  geaendert,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  kategorien: Kategorie[];
  /** Das Konto nennen, weil die Liste mehrere zeigt. */
  mitKonto: boolean;
  ausgewaehlt: boolean;
  waehle: (ausgewaehlt: boolean) => void;
  /** Eine neue Kategorie zeigen, ohne die Liste neu zu laden: Die Zeile bleibt, wo sie ist. */
  ersetze: (umsatz: Umsatz) => void;
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  /** Womit „immer verwenden“ angeboten wird; ohne Kategorie als Umschichtung. */
  const [neu, setNeu] = useState<{ kategorieId: string | null } | null>(null);
  const titel = umsatztitel(u);
  const tag = formatiereDatum(u.buchungstag);
  const name = `${titel}, ${tag}, ${formatiereBetrag(u.betrag, u.waehrung)}`;
  const frei = kategorisierbar(u);
  const offen = u.eigen && u.stand === "moegliche_dublette";
  const doppelt = u.eigen && u.stand === "dublette";
  const gehoertZu = zugehoerigkeit(u, konten);
  const vorschlag =
    u.vorschlag?.kategorie_id === null ? UMSCHICHTUNG : (u.vorschlag?.name ?? NICHT_LESBAR);
  const zweck = u.verwendungszweck === titel ? null : u.verwendungszweck;
  const neben = [
    zweck,
    mitKonto && kontotitel(konten, u.bankkonto_id),
    u.notiz && "Mit Notiz",
  ].filter(Boolean);

  async function entscheide(ist_dublette: boolean) {
    const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/dublette", {
      params: { path: { umsatz_id: u.id } },
      body: { ist_dublette },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function schichteUm() {
    const { error } = await api.PUT("/api/konten/umsaetze/umschichtung", {
      body: { umsatz_ids: [u.id] },
    });
    setFehler(error ? fehlertext(error) : null);
    if (error) return;
    ersetze({
      ...u,
      vorschlag: null,
      kategorien: [],
      zuordnung: {
        art: "umschichtung",
        verknuepft: [],
        euro_betrag: null,
        gegenumsatz_id: null,
        gegenkonto_id: null,
        ist_umtausch: false,
        umtausch: null,
        wieder_umschichtung: false,
      },
    });
    setNeu(u.gegenueber && u.vorschlag?.kategorie_id !== null ? { kategorieId: null } : null);
  }
  async function setze(id: string) {
    if (id === UMSCHICHTUNG_WERT) return schichteUm();
    const abgelehnt = await setzeKategorien(
      u,
      id === "" ? [] : [{ ziel: id, betrag: ohneVorzeichen(u.betrag) }],
    );
    setFehler(abgelehnt);
    if (abgelehnt) return;
    const kategorie = kategorien.find((k) => k.id === id);
    ersetze({
      ...u,
      vorschlag: id === "" ? u.vorschlag : null,
      kategorien: kategorie ? [{ kategorie_id: id, name: kategorie.name, betrag: u.betrag }] : [],
    });
    // Folgt die Wahl schon einer Regel, braucht es keine weitere.
    setNeu(
      id !== "" && u.gegenueber && u.vorschlag?.kategorie_id !== id ? { kategorieId: id } : null,
    );
  }

  return (
    <li className="fm-zeile">
      <div className="fm-zeile__kern">
        <span className="fm-zeile__haken">
          {(frei || verschiebbar(konten, u)) && (
            <input
              type="checkbox"
              className="kern-form-check__checkbox"
              aria-label={`Auswählen: ${name}`}
              checked={ausgewaehlt}
              onChange={(e) => waehle(e.target.checked)}
            />
          )}
        </span>
        <span className="fm-zeile__tag fm-klein">{tag}</span>
        <span className="fm-zeile__titel">
          <Dialogknopf text={titel} zeile>
            {(schliessen) => (
              <Umsatzdetails
                umsatz={u}
                konten={konten}
                kategorien={kategorien}
                fertig={() => {
                  schliessen();
                  geaendert();
                }}
              />
            )}
          </Dialogknopf>
        </span>
        <span className="fm-zeile__neben fm-klein fm-leise fm-kurz-1">{neben.join(" · ")}</span>
        <span className="fm-zeile__kategorie">
          {frei ? (
            <>
              <Kategorieauswahl
                umsatz={u}
                name={name}
                kategorien={kategorien}
                gewaehlt={(id) => void setze(id)}
              />
              {u.vorschlag && (
                <button
                  type="button"
                  className="fm-zeilenknopf fm-zeilenknopf--vorschlag"
                  aria-label={`Vorschlag „${vorschlag}“ übernehmen: ${name}`}
                  onClick={() => void setze(u.vorschlag!.kategorie_id ?? UMSCHICHTUNG_WERT)}
                >
                  <span className="fm-kurz-1">{vorschlag}?</span>
                </button>
              )}
            </>
          ) : gehoertZu ? (
            <span className="fm-klein fm-kurz-1">{gehoertZu}</span>
          ) : u.stand !== "gebucht" ? (
            <span className={`fm-etikett${offen ? " fm-etikett--frist" : ""}`}>
              {UMSATZSTAND[u.stand]}
            </span>
          ) : (
            <span className="fm-klein fm-kurz-1">
              {u.kategorien.map((k) => k.name ?? NICHT_LESBAR).join(" + ")}
            </span>
          )}
        </span>
        <span
          className={`fm-zeile__betrag fm-betrag fm-fett${u.stand === "gebucht" ? "" : " fm-leise"}`}
        >
          {formatiereBetrag(u.betrag, u.waehrung)}
        </span>
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {neu && (
        <ImmerVerwenden
          key={neu.kategorieId}
          umsatz={u}
          kategorieId={neu.kategorieId}
          kategorien={kategorien}
          fertig={() => setNeu(null)}
          geaendert={geaendert}
        />
      )}
      {(offen || doppelt) && (
        <div className="fm-zeile__frage" role="group" aria-label={name}>
          <p className="fm-klein" id={`doppelt-${u.id}`}>
            {grund(u)} {offen ? "Dieser hier zählt erst, wenn du entscheidest." : "Zählt nicht."}
          </p>
          <Knopf art="secondary" onClick={() => void entscheide(false)}>
            Eigener Umsatz, zählt mit
          </Knopf>
          {offen && <Knopf onClick={() => void entscheide(true)}>Doppelt, zählt nicht</Knopf>}
        </div>
      )}
    </li>
  );
}
