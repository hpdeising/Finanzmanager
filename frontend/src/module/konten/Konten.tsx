// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten mit ihrem Stand (Fachkonzept Kap. 4.5, 5.8 bis 5.10, E-68, E-76 bis E-78). Unter
// einem Hauptkonto stehen seine Unterkonten, unter einem Konto seine Töpfe, jeweils einklappbar.
// Ein Konto sieht nur, wer es anlegt, außer es ist für alle im Haushalt sichtbar; ändern darf es nur,
// wer es angelegt hat.
import { ChevronDown, FileUp, Landmark } from "lucide-react";

import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Entwicklung } from "./Entwicklung";
import { flusstext, useGegenseiten } from "./gegenseitenantwort";
import { EigeneNamen, Gegenseitenantworten, Gegenseitenvorschlaege } from "./Gegenseiten";
import { Kontenkopf } from "./Kontenkopf";
import { KontoFormular } from "./KontoFormular";
import {
  abgelegte,
  formatiereIban,
  istFremd,
  kontoname,
  kontostand,
  KONTOTYP,
  NICHT_ZUGEORDNET,
  ohneToepfe,
  STAND_FEHLT,
  toepfeVon,
  umgerechnet,
  type Konto,
} from "./texte";
import { HinweisZuToepfen, Toepfe } from "./Toepfe";
import { Topfbetrag, Umsatzsumme } from "./Topfstaende";
import { useKonten } from "./useKonten";
import { Wechselkursstand } from "./Wechselkurse";

interface Teile {
  konten: Konto[];
  geaendert: () => void;
}

function Hinweise({ konto, unter }: { konto: Konto; unter: boolean }) {
  const hinweise = [
    !konto.eigen && !unter && "Von einer anderen Person",
    konto.eigen && konto.sichtbar && !unter && "Für alle sichtbar",
    konto.geschlossen_am && `Geschlossen am ${formatiereDatum(konto.geschlossen_am)}`,
  ].filter((e) => typeof e === "string");
  const offen = [
    !konto.topf &&
      konto.bekannter_stand === null &&
      !konto.stand_fehlt &&
      "Kontostand nicht angegeben",
    istFremd(konto) &&
      konto.umrechnung === null &&
      !konto.stand_fehlt && "Kein Wechselkurs, fehlt in Summen in Euro",
    konto.moegliche_dubletten > 0 &&
      (konto.moegliche_dubletten === 1
        ? "1 Umsatz vielleicht doppelt"
        : `${konto.moegliche_dubletten} Umsätze vielleicht doppelt`),
  ].filter((e) => typeof e === "string");
  if (hinweise.length + offen.length === 0) return null;
  return (
    <ul className="fm-etiketten" aria-label={`Hinweise zu ${kontoname(konto)}`}>
      {hinweise.map((e) => (
        <li key={e}>
          <span className="fm-etikett">{e}</span>
        </li>
      ))}
      {offen.map((e) => (
        <li key={e}>
          <span className="fm-etikett fm-etikett--frist">{e}</span>
        </li>
      ))}
    </ul>
  );
}

function Aktionen({ konto, konten, geaendert }: Teile & { konto: Konto }) {
  if (!konto.eigen) return null;
  const offen = konto.geschlossen_am === null;
  const name = kontoname(konto);
  return (
    <div className="fm-aktionen">
      {konto.art !== "bargeld" && offen && (
        <a className="kern-link fm-linkziel" href={`#/konten/auszug/${konto.id}`}>
          Kontoauszug einlesen
          <span className="kern-sr-only"> für {name}</span>
        </a>
      )}
      <Dialogknopf text={`Konto ändern: ${name}`} titel="Konto ändern" kurz="Konto ändern" klein>
        {(schliessen) => (
          <KontoFormular
            konto={konto}
            konten={konten}
            fertig={() => {
              schliessen();
              geaendert();
            }}
          />
        )}
      </Dialogknopf>
      {!ohneToepfe(konto) && offen && (
        <Dialogknopf text={`Töpfe: ${name}`} kurz="Töpfe" klein>
          {(schliessen) => (
            <Toepfe
              konto={konto}
              konten={konten}
              fertig={() => {
                schliessen();
                geaendert();
              }}
            />
          )}
        </Dialogknopf>
      )}
    </div>
  );
}

/** Ein Topf oder der Rest, der zu keinem gehört: Name links, Stand rechts. */
function Topfzeile({ topf, konten, geaendert }: Teile & { topf: Konto }) {
  return (
    <li className="fm-stapel-eng">
      <div className="fm-umsatz">
        <div className="fm-neben">
          <a className="kern-link fm-umbruch" href={`#/konten/umsaetze/${topf.id}`}>
            {kontoname(topf)}
          </a>
          {topf.eigen && (
            <Dialogknopf
              text={`Topf ändern: ${kontoname(topf)}`}
              titel="Topf ändern"
              kurz="Ändern"
              klein
            >
              {(schliessen) => (
                <KontoFormular
                  konto={topf}
                  konten={konten}
                  fertig={() => {
                    schliessen();
                    geaendert();
                  }}
                />
              )}
            </Dialogknopf>
          )}
        </div>
        <Topfbetrag stand={topf.stand} unklar={topf.stand_unklar} waehrung={topf.waehrung} />
      </div>
      {topf.stand_unklar && <Umsatzsumme stand={topf.stand} waehrung={topf.waehrung} />}
      <Hinweise konto={topf} unter />
    </li>
  );
}

const anzahl = (n: number, eins: string, viele: string) => (n === 1 ? `1 ${eins}` : `${n} ${viele}`);

function Kontozeile({ konto, konten, geaendert, unter = false }: Teile & { konto: Konto; unter?: boolean }) {
  const toepfe = toepfeVon(konten, konto.id);
  const abgelegt = abgelegte(konten);
  const liegtUnten = abgelegt.includes(konto);
  const darunter = konten.filter((k) => !k.topf && k.hauptkonto_id === konto.id);
  const unterkonten = darunter.filter((k) => liegtUnten || !abgelegt.includes(k));
  // In der Summe zählen auch geschlossene Unterkonten; sie stehen am Ende der Liste.
  const fehlende = darunter.filter((k) => !unterkonten.includes(k) && !istNull(kontostand(k)));
  const hauptkonto = !unter && konten.find((k) => k.id === konto.hauptkonto_id);
  const angaben = [
    KONTOTYP[konto.art],
    konto.bank,
    konto.iban && formatiereIban(konto.iban),
    hauptkonto && `Unterkonto von „${kontoname(hauptkonto)}“`,
  ];
  const stand = konto.stand_fehlt
    ? STAND_FEHLT
    : formatiereBetrag(kontostand(konto), konto.waehrung);
  // Wie der Betrag darüber: mit dem Geld in Töpfen.
  const umrechnung = konto.umrechnung_mit_toepfen ?? konto.umrechnung;
  // Ein Hauptkonto nennt oben die Summe aus allem darunter; sein eigener Stand steht in der Liste.
  const summe = unterkonten.length > 0 ? konto.summe : null;
  const teile = [
    unterkonten.length > 0 && anzahl(unterkonten.length, "Unterkonto", "Unterkonten"),
    toepfe.length > 0 && anzahl(toepfe.length, "Topf", "Töpfe"),
  ].filter(Boolean);
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <a className="kern-link fm-fett fm-umbruch" href={`#/konten/umsaetze/${konto.id}`}>
          {kontoname(konto)}
        </a>
        <span className={konto.stand_fehlt && !summe ? "fm-klein fm-leise" : "fm-fett fm-betrag"}>
          {summe ? (
            <>
              <span className="fm-klein fm-normal">Zusammen </span>
              {formatiereBetrag(summe.betrag, summe.waehrung)}
            </>
          ) : (
            stand
          )}
        </span>
      </div>
      {summe &&
        (summe.umgerechnet ||
          summe.unvollstaendig ||
          summe.ohne_stand > 0 ||
          fehlende.length > 0) && (
          <p className="fm-klein fm-leise">
            {[
              summe.umgerechnet && "Teils umgerechnet",
              fehlende.length > 0 && "Mit geschlossenen Unterkonten",
              summe.unvollstaendig && "Beträge ohne Wechselkurs fehlen in der Summe",
              summe.ohne_stand > 0 &&
                (summe.ohne_stand === 1
                  ? "1 Konto ohne bekannten Stand fehlt in der Summe"
                  : `${summe.ohne_stand} Konten ohne bekannten Stand fehlen in der Summe`),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}
      {umrechnung && !summe && !konto.stand_fehlt && (
        <p className="fm-klein fm-leise">Umgerechnet {umgerechnet(umrechnung, konto.waehrung)}</p>
      )}
      <p className="fm-klein fm-leise fm-umbruch">{angaben.filter(Boolean).join(" · ")}</p>
      {konto.umschichtungen.length > 0 && (
        <p className="fm-klein">
          {flusstext(konto.umschichtungen)}. Trag unter „Konto ändern“ einen Stand ein oder lies einen
          Auszug ein.
        </p>
      )}
      <Hinweise konto={konto} unter={unter} />
      {konto.art === "geldmarktfonds" && !konto.stand_fehlt && <Entwicklung konto={konto} />}
      <Aktionen konto={konto} konten={konten} geaendert={geaendert} />
      <HinweisZuToepfen konto={konto} konten={konten} geaendert={geaendert} />
      {teile.length > 0 && (
        <details className="fm-aufklapper" open>
          <summary>
            <ChevronDown aria-hidden="true" className="fm-symbol" />
            {teile.join(", ")}
            <span className="kern-sr-only"> von {kontoname(konto)}</span>
          </summary>
          <ul className="fm-eintraege fm-unterkonten">
            {summe && (
              <li className="fm-umsatz">
                <span>Dieses Konto allein</span>
                <span className="fm-betrag">{stand}</span>
              </li>
            )}
            {toepfe.map((t) => (
              <Topfzeile key={t.id} topf={t} konten={konten} geaendert={geaendert} />
            ))}
            {toepfe.length > 0 && (
              <li className="fm-umsatz">
                <a className="kern-link" href={`#/konten/umsaetze/${konto.id}`}>
                  {NICHT_ZUGEORDNET}
                </a>
                <span className="fm-betrag">{formatiereBetrag(konto.stand, konto.waehrung)}</span>
              </li>
            )}
            {unterkonten.map((k) => (
              <Kontozeile key={k.id} konto={k} konten={konten} geaendert={geaendert} unter />
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

export function Konten() {
  const { konten, fehler, lade } = useKonten();
  const gegenseiten = useGegenseiten();
  const abgelegt = abgelegte(konten ?? []);
  const oben = (konten ?? []).filter(
    (k) =>
      !abgelegt.includes(k) &&
      (k.hauptkonto_id === null || !konten!.some((h) => h.id === k.hauptkonto_id)),
  );
  // Liegt auch das Hauptkonto dort, steht ein Unterkonto unter ihm.
  const unten = abgelegt.filter((k) => !abgelegt.some((h) => h.id === k.hauptkonto_id));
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
              ? "Noch kein Konto. Lies einen Kontoauszug ein, dann schlägt das Programm deine Konten vor, oder lege selbst eines an."
              : "Der Stand heute ergibt sich aus dem angegebenen Kontostand und den gebuchten Umsätzen."}
          </p>
          <Wechselkursstand konten={konten} geladen={lade} />
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Konto anlegen" Symbol={Landmark} haupt>
              {(schliessen) => (
                <KontoFormular
                  konto={null}
                  konten={konten}
                  fertig={() => {
                    schliessen();
                    lade();
                  }}
                />
              )}
            </Dialogknopf>
            <a className="kern-btn kern-btn--secondary" href="#/konten/auszug">
              <FileUp aria-hidden="true" className="fm-symbol" />
              <span className="kern-label">Kontoauszug einlesen</span>
            </a>
          </div>
          {konten.length > 0 && (
            <section aria-labelledby="kontenliste">
              <h2 className="kern-heading-medium" id="kontenliste">
                Stand heute
              </h2>
              <ul className="fm-eintraege">
                {oben.map((k) => (
                  <Kontozeile key={k.id} konto={k} konten={konten} geaendert={lade} />
                ))}
              </ul>
              {unten.length > 0 && (
                <details className="fm-aufklapper">
                  <summary>
                    <ChevronDown aria-hidden="true" className="fm-symbol" />
                    Geschlossene Konten
                  </summary>
                  <ul className="fm-eintraege">
                    {unten.map((k) => (
                      <Kontozeile key={k.id} konto={k} konten={konten} geaendert={lade} />
                    ))}
                  </ul>
                </details>
              )}
            </section>
          )}
          <Gegenseitenvorschlaege stand={gegenseiten} konten={konten} geaendert={lade} />
          <Gegenseitenantworten stand={gegenseiten} konten={konten} geaendert={lade} />
          {konten.length > 0 && <EigeneNamen namen={gegenseiten.daten?.namen ?? null} geaendert={gegenseiten.lade} />}
        </>
      )}
    </article>
  );
}
