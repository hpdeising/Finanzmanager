// SPDX-License-Identifier: AGPL-3.0-or-later
// Entwicklung eines Geldmarktfonds unter seinem Stand (Fachkonzept Kap. 5.11, E-84). Gerechnet wird
// im Backend; Steuern berechnet das Programm nicht.
import { useEffect, useId, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Auswahl } from "../../kern/formular";
import { formatiereBetrag, istNull, mitVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { istFremd, kontoname, ZU_WECHSELKURSEN, type Konto } from "./texte";

type Zeitraum = Schemas["Fondszeitraum"];

const ZEITRAUM = [
  ["dieses_jahr", "Dieses Jahr"],
  ["zwoelf_monate", "Letzte zwölf Monate"],
  ["gesamt", "Gesamt"],
] as const satisfies readonly (readonly [Zeitraum, string])[];

export function Entwicklung({ konto }: { konto: Konto }) {
  const id = useId();
  const [zeitraum, setZeitraum] = useState<Zeitraum>("dieses_jahr");
  const [e, setE] = useState<Schemas["EntwicklungAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  // Mit jedem neu geladenen Konto können sich auch die Umsätze geändert haben.
  useEffect(() => {
    let aktiv = true;
    void api
      .POST("/api/konten/bankkonten/{konto_id}/entwicklung", {
        params: { path: { konto_id: konto.id } },
        body: { zeitraum },
      })
      .then(({ data, error }) => {
        if (!aktiv) return;
        setFehler(data ? null : fehlertext(error));
        if (data) setE(data);
      });
    return () => {
      aktiv = false;
    };
  }, [konto, zeitraum]);
  const betrag = (text: string) => formatiereBetrag(text, konto.waehrung);
  return (
    <section className="fm-stapel-eng fm-entwicklung" aria-labelledby={`${id}-titel`}>
      <h3 className="fm-titel-klein" id={`${id}-titel`}>
        Entwicklung<span className="kern-sr-only"> von {kontoname(konto)}</span>
      </h3>
      <Auswahl id={`${id}-zeitraum`} label="Zeitraum" werte={ZEITRAUM} wert={zeitraum} setWert={setZeitraum} />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {e && (
        <>
          <dl className="fm-entwicklung__werte">
            {(
              [
                !istNull(e.bestand) && [`Bestand am ${formatiereDatum(e.von)}`, betrag(e.bestand)],
                ["Eingezahlt", betrag(e.eingezahlt)],
                ["Ausgezahlt", betrag(e.ausgezahlt)],
                ["Zinsen", betrag(e.zinsen)],
                ["Gebühren", betrag(e.gebuehren)],
                istFremd(konto) && [
                  "Wechselkurs",
                  e.wechselkurs === null
                    ? "Kurs fehlt"
                    : mitVorzeichen(e.wechselkurs, formatiereBetrag(e.wechselkurs)),
                ],
              ] as (false | [string, string])[]
            )
              .filter((zeile) => zeile !== false)
              .map(([name, wert]) => (
                <div key={name} className="fm-umsatz">
                  <dt>{name}</dt>
                  <dd className="fm-betrag">{wert}</dd>
                </div>
              ))}
          </dl>
          {e.kurs_fehlt_am !== null && (
            <p className="fm-klein">
              Für den {formatiereDatum(e.kurs_fehlt_am)} gibt es keinen Wechselkurs. Geschätzt wird
              nichts.{" "}
              <a className="kern-link" href={ZU_WECHSELKURSEN}>
                Kurs eintragen
              </a>
            </p>
          )}
          <p className="fm-klein fm-leise">
            Zinsen vor Abzug der Gebühren.
            {istFremd(konto) &&
              " „Wechselkurs“ ist, was allein die Kurse in Euro gebracht oder gekostet haben."}{" "}
            Steuern berechnet das Programm nicht.
          </p>
        </>
      )}
    </section>
  );
}
