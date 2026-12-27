// SPDX-License-Identifier: AGPL-3.0-or-later
// Einen Vorgang im Depot erfassen oder berichtigen (Fachkonzept Kap. 5.7, E-71). Welche Felder
// gelten, hängt von der Art ab; geprüft wird im Backend.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Mehrzeilig, paare, Textfeld } from "../../kern/formular";
import {
  betragAusEingabe,
  betragMitVorzeichen,
  betragZurEingabe,
  istNull,
  zahlAusEingabe,
  zahlZurEingabe,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { LEERES_PAPIER, oderNichts, WertpapierFelder } from "./formulare";
import { LAENGE, VORGANGSART, type Vorgang, type Vorgangsart, type Wertpapier } from "./texte";

type Zahlenfeld =
  "stueck" | "betrag" | "gebuehr" | "steuer" | "einstand" | "neu" | "alt" | "umrechnungskurs";

const GELD: Zahlenfeld[] = ["betrag", "gebuehr", "steuer", "umrechnungskurs"];
const FELDER: Record<Vorgangsart, Zahlenfeld[]> = {
  kauf: ["stueck", ...GELD],
  verkauf: ["stueck", ...GELD],
  ausschuettung: GELD,
  gebuehr: ["gebuehr"],
  steuer: ["steuer"],
  einbuchung: ["stueck", "einstand"],
  ausbuchung: ["stueck"],
  teilung: ["neu", "alt"],
};
/** Darf fehlen; alles andere verlangt die Art. */
const OPTIONAL: Partial<Record<Vorgangsart, Zahlenfeld[]>> = {
  kauf: ["gebuehr", "steuer", "umrechnungskurs"],
  verkauf: ["gebuehr", "steuer", "umrechnungskurs"],
  ausschuettung: ["gebuehr", "steuer", "umrechnungskurs"],
  einbuchung: ["einstand"],
};
const NEU = "neu";

const NAME: Record<Zahlenfeld, string> = {
  stueck: "Stückzahl",
  betrag: "Betrag in Euro",
  gebuehr: "Gebühr in Euro",
  steuer: "Steuer in Euro",
  einstand: "Einstand in Euro",
  neu: "Neue Stücke",
  alt: "Für so viele alte",
  umrechnungskurs: "Umrechnungskurs",
};
const HINWEIS: Partial<Record<Zahlenfeld, string>> = {
  betrag: "Laut Abrechnung, vor Gebühr und Steuer.",
  steuer: "Laut Abrechnung. Eine Erstattung mit Minus.",
  einstand: "Was die Stücke zusammen gekostet haben. Leer heißt: unbekannt.",
  neu: "Bei einer Teilung 1 zu 4 steht hier die 4.",
};

const lies = (feld: Zahlenfeld, text: string) =>
  feld === "steuer"
    ? betragMitVorzeichen(text)
    : ["betrag", "gebuehr", "einstand"].includes(feld)
      ? betragAusEingabe(text)
      : zahlAusEingabe(text);

function anfangswerte(v: Vorgang | null): Record<Zahlenfeld, string> {
  const geld = (wert: string | null | undefined) => (wert ? betragZurEingabe(wert) : "");
  const zahl = (wert: string | null | undefined) => (wert ? zahlZurEingabe(wert) : "");
  const ohneNull = (wert: string | undefined) => (wert && !istNull(wert) ? geld(wert) : "");
  return {
    stueck: zahl(v?.stueck),
    betrag: geld(v?.betrag),
    gebuehr: ohneNull(v?.gebuehr),
    steuer: ohneNull(v?.steuer),
    einstand: geld(v?.einstand),
    neu: zahl(v?.neu),
    alt: zahl(v?.alt),
    umrechnungskurs: zahl(v?.umrechnungskurs),
  };
}

export function VorgangFormular({
  depotId,
  vorgang,
  papiere,
  fertig,
}: {
  depotId: string;
  /** Der Vorgang, den die Eingabe ersetzt; ohne ihn entsteht ein neuer. */
  vorgang: Vorgang | null;
  papiere: Wertpapier[];
  fertig: () => void;
}) {
  const [art, setArt] = useState<Vorgangsart>(vorgang?.art ?? "kauf");
  const [tag, setTag] = useState(vorgang?.tag ?? heute());
  const [papier, setPapier] = useState(
    vorgang ? (vorgang.wertpapier_id ?? "") : (papiere[0]?.id ?? NEU),
  );
  const [neues, setNeues] = useState(LEERES_PAPIER);
  const [zahlen, setZahlen] = useState(anfangswerte(vorgang));
  const [angeschafft, setAngeschafft] = useState(vorgang?.angeschafft_am ?? "");
  const [waehrung, setWaehrung] = useState(vorgang?.fremdwaehrung ?? "");
  const [notiz, setNotiz] = useState(vorgang?.notiz ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  const ohnePapierErlaubt = art === "gebuehr" || art === "steuer";
  const anleihe = (papiere.find((p) => p.id === papier)?.art ?? neues.art) === "anleihe";
  const optional = (feld: Zahlenfeld) => OPTIONAL[art]?.includes(feld) ?? false;
  const mitWaehrung = FELDER[art].includes("umrechnungskurs");
  const name = (feld: Zahlenfeld) =>
    feld === "stueck" && anleihe ? "Nennbetrag in Euro" : NAME[feld];

  function eingabe(): Partial<Record<Zahlenfeld, string>> | string {
    const werte: Partial<Record<Zahlenfeld, string>> = {};
    for (const feld of FELDER[art]) {
      const text = zahlen[feld].trim();
      if (text === "" && optional(feld)) continue;
      const wert = lies(feld, text);
      if (wert === null) return `${name(feld)}: Das ist keine gültige Zahl, etwa 12,50.`;
      werte[feld] = wert;
    }
    return werte;
  }

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const werte = eingabe();
    if (typeof werte === "string") return setFehler(werte);
    if (papier === "" && !ohnePapierErlaubt) return setFehler("Wähle ein Wertpapier.");
    setLaeuft(true);
    let papierId = papier || null;
    if (papier === NEU) {
      const { data, error } = await api.POST("/api/depot/wertpapiere", { body: neues });
      if (!data) {
        setLaeuft(false);
        return setFehler(fehlertext(error));
      }
      papierId = data.id;
    }
    const body: Schemas["DepotvorgangEingabe"] = {
      art,
      tag,
      wertpapier_id: papierId,
      ...werte,
      ...(art === "einbuchung" ? { angeschafft_am: angeschafft || null } : {}),
      ...(mitWaehrung ? { fremdwaehrung: oderNichts(waehrung) } : {}),
      notiz: oderNichts(notiz),
    };
    const { error } = vorgang
      ? await api.PUT("/api/depot/vorgaenge/{vorgang_id}", {
          params: { path: { vorgang_id: vorgang.id } },
          body,
        })
      : await api.POST("/api/depot/depots/{depot_id}/vorgaenge", {
          params: { path: { depot_id: depotId } },
          body,
        });
    if (error && papier === NEU && papierId) {
      // Ohne den Vorgang bliebe ein Wertpapier übrig, und der nächste Versuch fände die ISIN vor.
      await api.DELETE("/api/depot/wertpapiere/{wertpapier_id}", {
        params: { path: { wertpapier_id: papierId } },
      });
    }
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }

  const feld = (f: Zahlenfeld) => (
    <Textfeld
      key={f}
      id={`v-${f}`}
      label={name(f)}
      hinweis={HINWEIS[f]}
      optional={optional(f)}
      betrag
      wert={zahlen[f]}
      setWert={(wert) => setZahlen({ ...zahlen, [f]: wert })}
    />
  );

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {vorgang && (
        <p className="kern-body">
          Der bisherige Vorgang wird storniert und durch diesen ersetzt. Beide bleiben sichtbar.
        </p>
      )}
      <Auswahl id="v-art" label="Was?" werte={paare(VORGANGSART)} wert={art} setWert={setArt} />
      <Textfeld id="v-tag" label="Tag" type="date" bisHeute wert={tag} setWert={setTag} />
      <Auswahl
        id="v-papier"
        label="Wertpapier"
        {...(ohnePapierErlaubt ? { leer: "Keines, gilt für das ganze Depot" } : {})}
        werte={[
          ...papiere.map((p) => [p.id, `${p.name ?? p.isin} (${p.isin})`] as const),
          [NEU, "Ein neues Wertpapier"] as const,
        ]}
        wert={papier}
        setWert={setPapier}
      />
      {papier === NEU && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Neues Wertpapier</legend>
          <div className="kern-fieldset__body kern-stack">
            <WertpapierFelder wert={neues} setWert={setNeues} />
          </div>
        </fieldset>
      )}
      {FELDER[art].filter((f) => f !== "umrechnungskurs").map(feld)}
      {art === "einbuchung" && (
        <Textfeld
          id="v-angeschafft"
          label="Angeschafft am"
          hinweis="Bestimmt, welche Stücke zuerst als verkauft gelten. Leer heißt: am Tag oben."
          type="date"
          bisHeute
          optional
          wert={angeschafft}
          setWert={setAngeschafft}
        />
      )}
      <details className="fm-aufklapper" open={Boolean(waehrung || notiz) || undefined}>
        <summary>{mitWaehrung ? "Fremdwährung und Notiz" : "Notiz"}</summary>
        <div className="kern-stack">
          {mitWaehrung && (
            <>
              <Textfeld
                id="v-waehrung"
                label="Fremdwährung"
                hinweis="Drei Buchstaben, etwa USD. Gerechnet wird immer in Euro."
                optional
                wert={waehrung}
                setWert={setWaehrung}
                maxLength={3}
              />
              {feld("umrechnungskurs")}
            </>
          )}
          <Mehrzeilig
            id="v-notiz"
            label="Notiz"
            optional
            wert={notiz}
            setWert={setNotiz}
            maxLength={LAENGE.notiz}
          />
        </div>
      </details>
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
