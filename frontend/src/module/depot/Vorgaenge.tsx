// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorgänge eines Depots: erfassen, filtern, berichtigen, stornieren (Fachkonzept Kap. 5.7, E-71).
import { SlidersHorizontal } from "lucide-react";
import { useState } from "react";

import { api } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Auswahl, Knopf } from "../../kern/formular";
import { formatiereBetrag, formatiereZahl, istNull } from "../../kern/geld";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { angaben, type Papiere, type Seite } from "./seite";
import { papiername, stuecktext, VORGANGSART, type Vorgang, type Vorgangsart } from "./texte";
import { VorgangFormular } from "./VorgangFormular";

export function NeuerVorgang({ daten, papiere, mitSchluss }: Seite) {
  if (daten.geschlossen_am) return null;
  return (
    <Dialogknopf text="Vorgang erfassen" haupt>
      {(schliessen) => (
        <VorgangFormular
          depotId={daten.id}
          vorgang={null}
          papiere={[...papiere.values()]}
          fertig={mitSchluss(schliessen)}
        />
      )}
    </Dialogknopf>
  );
}

function Vorgangszeile({ v, daten, papiere, mitSchluss, tue }: { v: Vorgang } & Seite) {
  const papier = v.wertpapier_id ? papiere.get(v.wertpapier_id) : undefined;
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <span className="fm-fett fm-umbruch">
          {VORGANGSART[v.art]}
          {v.wertpapier_id && ` ${papiername(papier)}`}
        </span>
        {!istNull(v.geldfluss) && (
          <span className="fm-fett fm-betrag">{formatiereBetrag(v.geldfluss)}</span>
        )}
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {angaben([
          formatiereDatum(v.tag),
          v.stueck && stuecktext(v.stueck, papier?.art),
          v.neu && v.alt && `${formatiereZahl(v.neu)} neue für ${formatiereZahl(v.alt)} alte`,
          v.betrag && `Betrag ${formatiereBetrag(v.betrag)}`,
          v.art !== "gebuehr" && !istNull(v.gebuehr) && `Gebühr ${formatiereBetrag(v.gebuehr)}`,
          v.art !== "steuer" && !istNull(v.steuer) && `Steuer ${formatiereBetrag(v.steuer)}`,
          v.einstand && `Einstand ${formatiereBetrag(v.einstand)}`,
          v.angeschafft_am && `Angeschafft am ${formatiereDatum(v.angeschafft_am)}`,
          v.fremdwaehrung &&
            `Abgerechnet in ${v.fremdwaehrung}${
              v.umrechnungskurs ? ` zum Kurs ${formatiereZahl(v.umrechnungskurs)}` : ""
            }`,
          v.nicht_lesbar && "Notiz nicht lesbar",
        ])}
      </p>
      {v.notiz && <p className="kern-body fm-umbruch">{v.notiz}</p>}
      {v.storniert ? (
        <p>
          <span className="fm-etikett">Storniert</span>
        </p>
      ) : (
        !daten.geschlossen_am && (
          <div className="fm-aktionen">
            <Dialogknopf text="Berichtigen" titel="Vorgang berichtigen" klein>
              {(schliessen) => (
                <VorgangFormular
                  depotId={daten.id}
                  vorgang={v}
                  papiere={[...papiere.values()]}
                  fertig={mitSchluss(schliessen)}
                />
              )}
            </Dialogknopf>
            <Rueckfrage
              text="Stornieren"
              frage="Der Vorgang gilt danach als nie geschehen. Das lässt sich nicht zurücknehmen."
              ja="Ja, stornieren"
              tue={() =>
                tue(
                  api.POST("/api/depot/vorgaenge/{vorgang_id}/storno", {
                    params: { path: { vorgang_id: v.id } },
                  }),
                )
              }
            />
          </div>
        )
      )}
    </li>
  );
}

const PAKET = 50;
/** Ab so vielen Vorgängen lohnen sich die Filter. */
const FILTER_AB = 10;
const STORNIERT = "storniert";
const KEIN_FILTER = { papier: "", art: "" as Vorgangsart | typeof STORNIERT | "", jahr: "" };
type Vorgangsfilter = typeof KEIN_FILTER;

const jahrVon = (v: Vorgang) => v.tag.slice(0, 4);
const passt = (v: Vorgang, { papier, art, jahr }: Vorgangsfilter) =>
  (papier === "" || v.wertpapier_id === papier) &&
  (art === "" || (art === STORNIERT ? v.storniert : v.art === art)) &&
  (jahr === "" || jahrVon(v) === jahr);

/** Zur Wahl steht nur, was vorkommt. */
function Vorgangsfilterfelder({
  vorgaenge,
  papiere,
  filter,
  setze,
}: {
  vorgaenge: Vorgang[];
  papiere: Papiere;
  filter: Vorgangsfilter;
  setze: (filter: Vorgangsfilter) => void;
}) {
  const [offen, setOffen] = useState(false);
  const aktive = Object.values(filter).filter((wert) => wert !== "").length;
  const arten = new Set(vorgaenge.map((v) => v.art));
  const ids = new Set(vorgaenge.map((v) => v.wertpapier_id));
  const jahre = [...new Set(vorgaenge.map(jahrVon))].sort().reverse();
  return (
    <div className="fm-suchleiste" role="group" aria-label="Vorgänge filtern">
      <button
        type="button"
        className="kern-btn kern-btn--secondary fm-suchleiste__knopf"
        aria-expanded={offen}
        aria-controls="v-felder"
        onClick={() => setOffen(!offen)}
      >
        <SlidersHorizontal aria-hidden="true" className="fm-symbol" />
        <span className="kern-label">{aktive > 0 ? `Filter (${aktive})` : "Filter"}</span>
      </button>
      <div id="v-felder" className="fm-formular fm-suchleiste__felder" data-offen={offen}>
        <Auswahl
          id="v-papier"
          label="Wertpapier"
          leer="Alle"
          werte={[...papiere.values()]
            .filter((p) => ids.has(p.id))
            .map((p) => [p.id, papiername(p)] as const)}
          wert={filter.papier}
          setWert={(papier) => setze({ ...filter, papier })}
        />
        <Auswahl<Vorgangsfilter["art"]>
          id="v-art"
          label="Art"
          leer="Alle"
          werte={[
            ...(Object.keys(VORGANGSART) as Vorgangsart[])
              .filter((a) => arten.has(a))
              .map((a) => [a, VORGANGSART[a]] as const),
            ...(vorgaenge.some((v) => v.storniert)
              ? [[STORNIERT, "Nur stornierte"] as const]
              : []),
          ]}
          wert={filter.art}
          setWert={(art) => setze({ ...filter, art })}
        />
        <Auswahl
          id="v-jahr"
          label="Jahr"
          leer="Alle"
          werte={jahre.map((j) => [j, j] as const)}
          wert={filter.jahr}
          setWert={(jahr) => setze({ ...filter, jahr })}
        />
      </div>
    </div>
  );
}

const zahl = (n: number) => formatiereZahl(String(n));

/** Zeigt je Klick ein Paket mehr. */
export function Vorgangsliste({
  vorgaenge,
  paket,
  seite,
}: {
  vorgaenge: Vorgang[];
  paket: number;
  seite: Seite;
}) {
  const [sichtbar, setSichtbar] = useState(paket);
  const rest = vorgaenge.length - sichtbar;
  return (
    <>
      <ul className="fm-eintraege">
        {vorgaenge.slice(0, sichtbar).map((v) => (
          <Vorgangszeile key={v.id} v={v} {...seite} />
        ))}
      </ul>
      {rest > 0 && (
        <div>
          <Knopf art="secondary" onClick={() => setSichtbar(sichtbar + paket)}>
            {`${Math.min(rest, paket)} weitere von ${zahl(rest)} anzeigen`}
          </Knopf>
        </div>
      )}
    </>
  );
}

export function Vorgaenge(seite: Seite) {
  const { daten, papiere } = seite;
  const [filter, setFilter] = useState(KEIN_FILTER);
  const liste = daten.vorgaenge.filter((v) => passt(v, filter));
  return (
    <section aria-label="Vorgänge" className="kern-stack">
      <p className="kern-body">
        {daten.vorgaenge.length === 0
          ? "Noch kein Vorgang. Erfasse zuerst einen Kauf oder eine Einbuchung."
          : "Der Betrag rechts ist das, was sich auf dem Bankkonto bewegt."}
      </p>
      <div className="fm-aktionsleiste">
        <NeuerVorgang {...seite} />
      </div>
      {daten.vorgaenge.length > 0 && (
        <>
          {daten.vorgaenge.length > FILTER_AB && (
            <>
              <Vorgangsfilterfelder
                vorgaenge={daten.vorgaenge}
                papiere={papiere}
                filter={filter}
                setze={setFilter}
              />
              <p className="fm-klein fm-leise" role="status">
                {liste.length === 0
                  ? "Kein Vorgang passt zum Filter."
                  : `${zahl(liste.length)} von ${zahl(daten.vorgaenge.length)} Vorgängen, die neuesten zuerst`}
              </p>
            </>
          )}
          <Vorgangsliste
            key={Object.values(filter).join()}
            vorgaenge={liste}
            paket={PAKET}
            seite={seite}
          />
        </>
      )}
    </section>
  );
}
