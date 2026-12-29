// SPDX-License-Identifier: AGPL-3.0-or-later
// Der Stand eines Geldmarktfonds in der Vorschau (Fachkonzept Kap. 5.11 und 8, E-84): Sein Auszug
// nennt keinen. Die Person vergleicht den berechneten mit der App ihrer Bank und kann einen
// bekannten angeben; fehlt der Anfang, fragt das Programm danach. Hat das Konto schon einen
// bekannten Stand, fragt es nur noch, wenn die Umsätze der Datei nicht dazu passen.
import { useState, type FormEvent } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Knopf, Textfeld } from "../../kern/formular";
import { betragMitVorzeichen, betragZurEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import type { KontoVorschau, Kontoplan } from "./auszug";

type Angabe = Schemas["GenannterStandEingabe"];

function Standformular({
  id,
  waehrung,
  fertig,
}: {
  id: string;
  waehrung: string;
  fertig: (angabe: Angabe) => void;
}) {
  const [betrag, setBetrag] = useState("");
  const [tag, setTag] = useState(heute());
  const [fehler, setFehler] = useState<string | null>(null);
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const wert = betragMitVorzeichen(betrag);
    if (wert === null) {
      return setFehler(`Der Stand ist ungültig. Gib ihn so ein: ${betragZurEingabe("1250", waehrung)}.`);
    }
    if (tag === "") return setFehler("Gib den Tag an, an dem dieser Stand galt.");
    fertig({ tag, betrag: wert });
  }
  return (
    <form className="kern-stack" onSubmit={absenden} noValidate>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld
        id={`${id}-betrag`}
        label={`Stand in der App (${waehrung})`}
        wert={betrag}
        setWert={setBetrag}
        betrag
      />
      <Textfeld
        id={`${id}-tag`}
        label="Am Ende dieses Tages"
        type="date"
        wert={tag}
        setWert={setTag}
        bisHeute
      />
      <Absenden>Stand übernehmen</Absenden>
    </form>
  );
}

export function Fondsstand({
  k,
  p,
  wirdFonds,
  bekanntAm,
  angabe,
  setAngabe,
  gesperrt,
}: {
  k: KontoVorschau;
  p: Kontoplan;
  /** Das vorhandene Konto hat noch eine andere Art. */
  wirdFonds: boolean;
  /** Tag des Stands, der am Konto schon bekannt ist. */
  bekanntAm: string | null;
  /** Stand, den die Person zu dieser Datei genannt hat. */
  angabe: Angabe | null;
  setAngabe: (angabe: Angabe | null) => void;
  gesperrt: boolean;
}) {
  const betrag = (text: string) => formatiereBetrag(text, k.waehrung);
  const id = `v-fonds-${k.nummer}`;
  const fragt = bekanntAm === null || p.stand_weicht_ab;
  const vergleich = `Berechnet sind heute ${betrag(p.nachher.stand_heute)}. Vergleiche das mit der App.`;
  return (
    <>
      {wirdFonds && (
        <p className="kern-body">Das Konto „{k.name}“ bekommt dabei die Art „Geldmarktfonds“.</p>
      )}
      {p.wiederanlagen_storniert > 0 && (
        <Meldung art="info">
          {p.wiederanlagen_storniert === 1
            ? "Ein Kauf aus einem früheren Auszug war kein Zugang, sondern wieder angelegter Ertrag. Er wird storniert."
            : `${p.wiederanlagen_storniert} Käufe aus früheren Auszügen waren keine Zugänge, sondern wieder angelegter Ertrag. Sie werden storniert.`}
        </Meldung>
      )}
      {angabe ? (
        <div className="fm-aktionen">
          <span>
            Als bekannter Stand gilt danach {betrag(angabe.betrag)} am {formatiereDatum(angabe.tag)}.
          </span>
          <Knopf gesperrt={gesperrt} onClick={() => setAngabe(null)}>
            Angabe entfernen
          </Knopf>
        </div>
      ) : p.anfang_fehlt ? (
        <>
          <Meldung art="warning">
            In der Datei fehlt der Anfang: Sie verkauft mehr Anteile, als vorher gekauft wurden. Gib
            einen Stand an, den du kennst, oder lies zuerst den älteren Auszug ein. Ohne Angabe
            stimmt der Stand nicht.
          </Meldung>
          {!gesperrt && <Standformular id={id} waehrung={k.waehrung} fertig={setAngabe} />}
        </>
      ) : (
        <>
          {bekanntAm !== null && p.stand_weicht_ab ? (
            <Meldung art="warning">
              Umsätze der Datei passen nicht zum Kontostand vom {formatiereDatum(bekanntAm)}, den du
              angegeben hast. {vergleich}
            </Meldung>
          ) : (
            <p className="kern-body">
              Die Datei nennt keinen Kontostand.{" "}
              {bekanntAm === null
                ? vergleich
                : `Gerechnet wird mit dem vom ${formatiereDatum(bekanntAm)}, den du angegeben hast.`}
            </p>
          )}
          {!gesperrt && (
            <div className="fm-aktionen">
              {fragt && (
                <Knopf onClick={() => setAngabe({ tag: heute(), betrag: p.nachher.stand_heute })}>
                  Stimmt
                </Knopf>
              )}
              <Dialogknopf text="Anderen Stand angeben" klein>
                {(schliessen) => (
                  <Standformular
                    id={id}
                    waehrung={k.waehrung}
                    fertig={(neu) => {
                      schliessen();
                      setAngabe(neu);
                    }}
                  />
                )}
              </Dialogknopf>
            </div>
          )}
        </>
      )}
    </>
  );
}
