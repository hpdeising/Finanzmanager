// SPDX-License-Identifier: AGPL-3.0-or-later
// Was das Einlesen eines Kontoauszugs ändern würde (Fachkonzept Kap. 5.8 und 8, E-76): Zeitraum,
// neuer Beginn, berechneter Anfangsbestand, Stand heute und der Vergleich mit dem Saldo der Datei.
import { type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Frage, Haken } from "../../kern/formular";
import { formatiereBetrag, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import type { Konto } from "./texte";

export type Vorschau = Schemas["ImportvorschauAusgabe"];

/** Was die Person in der Vorschau entscheidet. */
export interface Wahl {
  /** Antwort zu den Umsätzen am Tag des bekannten Stands; leer, solange sie fehlt. */
  enthalten: "ja" | "nein" | "";
  standUebernehmen: boolean;
}

export const OHNE_WAHL: Wahl = { enthalten: "", standUebernehmen: false };

/** Fehlt noch eine Antwort, ohne die das Programm nicht einliest? */
export const antwortFehlt = (v: Vorschau) => v.frage?.antwort === "offen";

function Zeile({ name, wert, vorher }: { name: string; wert: string; vorher?: string }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{name}</dt>
      <dd className="kern-description-list-item__value">
        {wert}
        {vorher !== undefined && vorher !== wert && (
          <span className="fm-leise"> (bisher {vorher})</span>
        )}
      </dd>
    </div>
  );
}

const umsaetze = (anzahl: number) => (anzahl === 1 ? "1 Umsatz" : `${anzahl} Umsätze`);

function Tagesfrage({
  frage: f,
  wahl,
  setWahl,
}: {
  frage: Schemas["TagesfrageAusgabe"];
  wahl: Wahl;
  setWahl: (wahl: Wahl) => void;
}) {
  const tag = formatiereDatum(f.tag);
  if (f.antwort === "datei") {
    const alle = f.enthalten === f.umsaetze;
    return (
      <Meldung art="info">
        Du hast den Kontostand vom {tag} angegeben, und die Datei enthält {umsaetze(f.umsaetze)} von
        diesem Tag. Laut Saldo der Datei{" "}
        {f.enthalten === 0
          ? "war davon noch nichts im angegebenen Stand enthalten."
          : alle
            ? "war das alles im angegebenen Stand schon enthalten."
            : `waren davon ${f.enthalten} im angegebenen Stand schon enthalten.`}
      </Meldung>
    );
  }
  return (
    <Frage
      id="v-enthalten"
      frage={
        f.umsaetze === 1
          ? `Du hast den Kontostand vom ${tag} angegeben. War der Umsatz der Datei von diesem Tag darin schon enthalten?`
          : `Du hast den Kontostand vom ${tag} angegeben. Waren die ${f.umsaetze} Umsätze der Datei von diesem Tag darin schon enthalten?`
      }
      werte={
        [
          ["ja", "Ja, schon enthalten"],
          ["nein", "Nein, erst danach gekommen"],
        ] as const
      }
      wert={wahl.enthalten}
      setWert={(enthalten) => setWahl({ ...wahl, enthalten })}
    />
  );
}

function Saldovergleich({ v, ohneStand }: { v: Vorschau; ohneStand: boolean }) {
  if (v.schlusssaldo === null) {
    return (
      <p className="kern-body">
        {v.saldo_hinweis ?? "Die Datei nennt keinen Saldo, mit dem sich der Stand vergleichen lässt."}
      </p>
    );
  }
  if (v.abweichung === null) {
    return <p className="kern-body">Der Saldo der Datei passt zum berechneten Stand.</p>;
  }
  const { tag, laut_datei, berechnet, differenz } = v.abweichung;
  const betrag = (text: string) => formatiereBetrag(text, v.waehrung);
  return (
    <Meldung art="warning">
      Am {formatiereDatum(tag)} nennt die Datei {betrag(laut_datei)}, berechnet sind{" "}
      {betrag(berechnet)}. Das sind {betrag(ohneVorzeichen(differenz))} Unterschied.{" "}
      {ohneStand
        ? "Für dieses Konto ist noch kein Kontostand angegeben. Du kannst den aus der Datei übernehmen."
        : "Prüfe den angegebenen Kontostand und ob ein Auszug fehlt, oder übernimm den Stand aus der Datei."}
    </Meldung>
  );
}

export function Importvorschau({
  vorschau: v,
  konto,
  wahl,
  setWahl,
}: {
  vorschau: Vorschau;
  konto: Konto;
  wahl: Wahl;
  setWahl: (wahl: Wahl) => void;
}) {
  const { vorher, nachher } = v;
  const betrag = (text: string) => formatiereBetrag(text, v.waehrung);
  const dubletten = v.moegliche_dubletten;
  const ohneStand = konto.bekannter_stand === null;
  const anbieten =
    v.schlusssaldo !== null && (v.abweichung !== null || ohneStand || wahl.standUebernehmen);
  return (
    <>
      <dl className="kern-description-list">
        <Zeile
          name="Zeitraum der Datei"
          wert={`${formatiereDatum(v.von)} bis ${formatiereDatum(v.bis)}`}
        />
        <Zeile
          name="Inhalt"
          wert={
            umsaetze(v.zeilen) +
            (dubletten > 0
              ? `, davon ${dubletten} vielleicht doppelt; ${dubletten === 1 ? "er zählt" : "sie zählen"} erst nach deiner Entscheidung`
              : "")
          }
        />
        <Zeile
          name="Beginn des Kontos"
          wert={formatiereDatum(nachher.anfang_am)}
          vorher={formatiereDatum(vorher.anfang_am)}
        />
        <Zeile
          name="Berechneter Anfangsbestand"
          wert={betrag(nachher.anfangsbestand)}
          vorher={betrag(vorher.anfangsbestand)}
        />
        <Zeile
          name="Stand heute"
          wert={betrag(nachher.stand_heute)}
          vorher={betrag(vorher.stand_heute)}
        />
      </dl>
      {v.frage && <Tagesfrage frage={v.frage} wahl={wahl} setWahl={setWahl} />}
      <Saldovergleich v={v} ohneStand={ohneStand} />
      {anbieten && (
        <Haken
          id="v-stand"
          label={`Stand aus der Datei übernehmen: ${betrag(v.schlusssaldo ?? "")} am ${formatiereDatum(v.schlusssaldo_am)}`}
          wert={wahl.standUebernehmen}
          setWert={(standUebernehmen) => setWahl({ ...wahl, standUebernehmen })}
        />
      )}
    </>
  );
}
