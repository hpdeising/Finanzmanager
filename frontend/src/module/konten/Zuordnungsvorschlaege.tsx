// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze mit einem eindeutigen Vorschlag: Zahlung auf eine Akte oder Umbuchung (Fachkonzept E-72).
// Jeder lässt sich einzeln übernehmen, mehrere über die Auswahl zusammen.
import { useCallback, useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Haken, Knopf } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { useGegenseiten } from "./gegenseitenantwort";
import { Gegenseitenvorschlaege } from "./Gegenseiten";
import { Kontenkopf } from "./Kontenkopf";
import { kontotitel, nachMonaten, umsatztitel, type Kategorie, type Konto } from "./texte";
import { useKategorien } from "./useKategorien";
import { useKonten } from "./useKonten";
import { zugehoerigkeit } from "./Umsatzdetails";
import { einziger, Eurofeld, useEurobetrag, Vorschlagsliste } from "./Zuordnung";

type Offen = Schemas["OffenerVorschlag"];

function Vorschlagszeile({
  offen,
  konten,
  kategorien,
  ausgewaehlt,
  waehle,
  fertig,
}: {
  offen: Offen;
  konten: Konto[];
  kategorien: Kategorie[];
  ausgewaehlt: boolean;
  waehle: (ausgewaehlt: boolean) => void;
  fertig: () => void;
}) {
  const u = offen.umsatz;
  const euro = useEurobetrag(u);
  const titel = umsatztitel(u);
  const tag = formatiereDatum(u.buchungstag);
  const neben = [
    kontotitel(konten, u.bankkonto_id),
    u.verwendungszweck !== titel && u.verwendungszweck,
    zugehoerigkeit(u, konten),
  ].filter(Boolean);
  return (
    <li className="fm-zeile">
      <div className="fm-zeile__kern fm-zeile__kern--vorschlag">
        <span className="fm-zeile__haken">
          {einziger(offen) && (
            <input
              type="checkbox"
              className="kern-form-check__checkbox"
              aria-label={`Auswählen: ${titel}, ${tag}, ${formatiereBetrag(u.betrag, u.waehrung)}`}
              checked={ausgewaehlt}
              onChange={(e) => waehle(e.target.checked)}
            />
          )}
        </span>
        <span className="fm-zeile__tag fm-klein">{tag}</span>
        <span className="fm-zeile__titel fm-fett fm-kurz-1">{titel}</span>
        <span className="fm-zeile__neben fm-klein fm-leise fm-kurz-1">{neben.join(" · ")}</span>
        <span className="fm-zeile__betrag fm-betrag fm-fett">
          {formatiereBetrag(u.betrag, u.waehrung)}
        </span>
        <div className="fm-zeile__kategorie">
          {u.zuordnung !== null && (
            <p className="fm-klein">
              Welcher Umsatz auf dem anderen Konto dazugehört, ist nicht eindeutig. Wähle ihn, wenn du
              ihn erkennst.
            </p>
          )}
          {offen.zahlungen.length > 0 && <Eurofeld umsatz={u} euro={euro} />}
          <Vorschlagsliste
            umsatz={u}
            konten={konten}
            kategorien={kategorien}
            euro={euro.betrag}
            zahlungen={offen.zahlungen}
            umbuchungen={offen.umbuchungen}
            fertig={fertig}
          />
        </div>
      </div>
    </li>
  );
}

export function Zuordnungsvorschlaege() {
  const { konten, lade: ladeKonten } = useKonten();
  const gegenseiten = useGegenseiten();
  const { kategorien } = useKategorien();
  const [offene, setOffene] = useState<Offen[] | null>(null);
  const [auswahl, setAuswahl] = useState<ReadonlySet<string>>(new Set());
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const kopf = useRef<HTMLHeadingElement>(null);
  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/konten/vorschlaege");
    if (data) setOffene(data);
    else setFehler(fehlertext(error));
  }, []);
  useEffect(() => void lade(), [lade]);
  // Der Knopf verschwindet mit seinem Eintrag; der Fokus bleibt auf der Seite, ohne zu scrollen.
  const danach = () => void lade().then(() => kopf.current?.focus({ preventScroll: true }));

  const waehlbar = (offene ?? []).filter((o) => einziger(o) !== null);
  const gewaehlte = waehlbar.filter((o) => auswahl.has(o.umsatz.id));
  const waehle = (id: string, ja: boolean) =>
    setAuswahl((alt) => {
      const neu = new Set(alt);
      if (ja) neu.add(id);
      else neu.delete(id);
      return neu;
    });
  async function uebernimmAlle() {
    setFehler(null);
    setLaeuft(true);
    for (const offen of gewaehlte) {
      const grund = await einziger(offen)!();
      if (grund) {
        setFehler(`${umsatztitel(offen.umsatz)}: ${grund}`);
        break;
      }
    }
    setLaeuft(false);
    setAuswahl(new Set());
    danach();
  }
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten/zuordnen" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Hier stehen Umsätze, die zu einer Zahlung in einem anderen Bereich oder zu einem anderen
        eigenen Konto passen. Nichts wird ohne dich übernommen. Alles andere ordnest du an den{" "}
        <a className="kern-link" href="#/konten/umsaetze">
          Umsätzen
        </a>{" "}
        zu.
      </p>
      <Gegenseitenvorschlaege
        stand={gegenseiten}
        konten={konten ?? []}
        geaendert={() => {
          ladeKonten();
          void lade();
        }}
      />
      {offene === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : offene.length === 0 ? (
        <p className="kern-body" role="status">
          {(gegenseiten.daten?.vorschlaege.length ?? 0) > 0
            ? "Weitere Vorschläge gibt es gerade nicht."
            : "Gerade gibt es keine Vorschläge."}
        </p>
      ) : (
        <section aria-labelledby="vorschlaege">
          <h2 className="kern-heading-medium" id="vorschlaege" ref={kopf} tabIndex={-1}>
            {offene.length === 1 ? "1 Vorschlag" : `${offene.length} Vorschläge`}
          </h2>
          {waehlbar.length > 1 && (
            <Haken
              id="alle-vorschlaege"
              label="Alle mit genau einem Vorschlag auswählen"
              wert={gewaehlte.length === waehlbar.length}
              setWert={(ja) => setAuswahl(new Set(ja ? waehlbar.map((o) => o.umsatz.id) : []))}
            />
          )}
          {nachMonaten(offene, (o) => o.umsatz.buchungstag).map(({ monat, eintraege }) => (
            <section key={monat} aria-label={monat}>
              <h3 className="fm-monat">{monat}</h3>
              <ul className="fm-zeilen">
                {eintraege.map((o) => (
                  <Vorschlagszeile
                    key={o.umsatz.id}
                    offen={o}
                    konten={konten ?? []}
                    kategorien={kategorien ?? []}
                    ausgewaehlt={auswahl.has(o.umsatz.id)}
                    waehle={(ja) => waehle(o.umsatz.id, ja)}
                    fertig={danach}
                  />
                ))}
              </ul>
            </section>
          ))}
          {gewaehlte.length > 0 && (
            <div className="fm-sammelwahl" role="group" aria-label="Ausgewählte Vorschläge">
              <p className="fm-fett" role="status">
                {gewaehlte.length} ausgewählt
              </p>
              <Knopf art="secondary" gesperrt={laeuft} onClick={() => void uebernimmAlle()}>
                {gewaehlte.length === 1
                  ? "1 Vorschlag übernehmen"
                  : `${gewaehlte.length} Vorschläge übernehmen`}
              </Knopf>
              <Knopf gesperrt={laeuft} onClick={() => setAuswahl(new Set())}>
                Auswahl aufheben
              </Knopf>
            </div>
          )}
        </section>
      )}
    </article>
  );
}
