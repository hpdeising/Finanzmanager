// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten mit ihrem Stand (Fachkonzept Kap. 4.5, 5.8 und 5.9, E-68, E-76, E-77). Ein Konto
// sieht nur, wer es anlegt, außer es ist für alle im Haushalt sichtbar; ändern darf es nur, wer es
// angelegt hat.
import { Landmark } from "lucide-react";

import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { KontoFormular } from "./KontoFormular";
import { formatiereIban, istFremd, kontoname, KONTOTYP, umgerechnet, type Konto } from "./texte";
import { useKonten } from "./useKonten";
import { Wechselkursstand } from "./Wechselkurse";

function Kontozeile({ konto, geaendert }: { konto: Konto; geaendert: () => void }) {
  const angaben = [KONTOTYP[konto.art], konto.bank, konto.iban && formatiereIban(konto.iban)];
  const etiketten = [
    !konto.eigen && "Von einer anderen Person",
    konto.eigen && konto.sichtbar && "Für alle sichtbar",
    konto.geschlossen_am && `Geschlossen am ${formatiereDatum(konto.geschlossen_am)}`,
  ].filter((e) => typeof e === "string");
  const ohneStand = konto.bekannter_stand === null;
  const ohneKurs = istFremd(konto) && konto.umrechnung === null;
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <a className="kern-link fm-fett fm-umbruch" href={`#/konten/umsaetze/${konto.id}`}>
          {kontoname(konto)}
        </a>
        <span className="fm-fett fm-betrag">{formatiereBetrag(konto.stand, konto.waehrung)}</span>
      </div>
      {konto.umrechnung && (
        <p className="fm-klein fm-leise">Umgerechnet {umgerechnet(konto.umrechnung, konto.waehrung)}</p>
      )}
      <p className="fm-klein fm-leise fm-umbruch">{angaben.filter(Boolean).join(" · ")}</p>
      {(etiketten.length > 0 || ohneStand || ohneKurs || konto.moegliche_dubletten > 0) && (
        <ul className="fm-etiketten" aria-label={`Hinweise zu ${kontoname(konto)}`}>
          {etiketten.map((e) => (
            <li key={e}>
              <span className="fm-etikett">{e}</span>
            </li>
          ))}
          {ohneStand && (
            <li>
              <span className="fm-etikett fm-etikett--frist">Kontostand nicht angegeben</span>
            </li>
          )}
          {ohneKurs && (
            <li>
              <span className="fm-etikett fm-etikett--frist">
                Kein Wechselkurs, fehlt in Summen in Euro
              </span>
            </li>
          )}
          {konto.moegliche_dubletten > 0 && (
            <li>
              <span className="fm-etikett fm-etikett--frist">
                {konto.moegliche_dubletten === 1
                  ? "1 Umsatz vielleicht doppelt"
                  : `${konto.moegliche_dubletten} Umsätze vielleicht doppelt`}
              </span>
            </li>
          )}
        </ul>
      )}
      {konto.eigen && (
        <div className="fm-aktionen">
          {konto.art !== "bargeld" && konto.geschlossen_am === null && (
            <a className="kern-link fm-linkziel" href={`#/konten/auszug/${konto.id}`}>
              Kontoauszug einlesen
              <span className="kern-sr-only"> für {kontoname(konto)}</span>
            </a>
          )}
          <Dialogknopf text="Konto ändern" klein>
            {(schliessen) => (
              <KontoFormular
                konto={konto}
                fertig={() => {
                  schliessen();
                  geaendert();
                }}
              />
            )}
          </Dialogknopf>
        </div>
      )}
    </li>
  );
}

export function Konten() {
  const { konten, fehler, lade } = useKonten();
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {konten === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          <p className="kern-body">
            {konten.length === 0
              ? "Noch kein Konto. Lege zuerst eines an, am einfachsten mit dem Stand von heute."
              : "Der Stand heute ergibt sich aus dem angegebenen Kontostand und den gebuchten Umsätzen."}
          </p>
          <Wechselkursstand konten={konten} geladen={lade} />
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Konto anlegen" Symbol={Landmark} haupt>
              {(schliessen) => (
                <KontoFormular
                  konto={null}
                  fertig={() => {
                    schliessen();
                    lade();
                  }}
                />
              )}
            </Dialogknopf>
          </div>
          {konten.length > 0 && (
            <section aria-labelledby="kontenliste">
              <h2 className="kern-heading-medium" id="kontenliste">
                Stand heute
              </h2>
              <ul className="fm-eintraege">
                {konten.map((k) => (
                  <Kontozeile key={k.id} konto={k} geaendert={lade} />
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </article>
  );
}
