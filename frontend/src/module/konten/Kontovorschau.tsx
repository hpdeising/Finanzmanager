// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Konto der Datei in der Vorschau (Fachkonzept Kap. 5.8, 5.10 und 8, E-76, E-78): wohin seine
// Umsätze gehen, was sich ändert, seine Töpfe und der Vergleich mit dem Saldo der Datei.
import { useState, type FormEvent, type ReactNode } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Frage, Haken, Textfeld } from "../../kern/formular";
import { formatiereBetrag, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { EURO, WAEHRUNGSWAHL } from "../../kern/waehrungen";
import {
  ungeklaert,
  type Entscheidung,
  type Entscheidungen,
  type KontoVorschau,
  type Kontoplan,
  type Topfziel,
  type Vorschau,
} from "./auszug";
import { Fondsstand } from "./Fondsstand";
import { beschreibbar, kontoname, kontotitel, umsatzzahl, type Konto } from "./texte";
import { Topfvorschau } from "./Topfvorschau";

function Zeile({ name, wert, vorher }: { name: string; wert: ReactNode; vorher?: string | undefined }) {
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

const NEU = "neu";
const AUSLASSEN = "auslassen";

/** Wohin die Umsätze dieses Kontos gehen. */
function Kontowahl({
  k,
  konten,
  fertig,
}: {
  k: KontoVorschau;
  konten: Konto[];
  fertig: (entscheidung: Entscheidung) => void;
}) {
  const offen = k.weg === "offen";
  const [ziel, setZiel] = useState(offen ? "" : k.wahl === "vorhanden" ? k.konto_id! : k.wahl);
  const [name, setName] = useState(k.wahl === "neu" ? k.name : "");
  const [waehrung, setWaehrung] = useState(k.waehrung || EURO);
  const [fehler, setFehler] = useState<string | null>(null);
  const passende = beschreibbar(konten).filter(
    (konto) =>
      !konto.topf &&
      konto.art !== "bargeld" &&
      (k.art !== "geldmarktfonds" || konto.art === "geldmarktfonds" || konto.art === "sparen") &&
      (k.waehrung_waehlbar || konto.waehrung === k.waehrung),
  );
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (ziel === "") return setFehler("Wähle ein Konto.");
    if (ziel === NEU) {
      if (name.trim() === "") return setFehler("Gib dem Konto einen Namen.");
      return fertig({
        wahl: "neu",
        name: name.trim(),
        konto_id: null,
        ...(k.waehrung_waehlbar ? { waehrung } : {}),
      });
    }
    if (ziel === AUSLASSEN) return fertig({ wahl: "auslassen", konto_id: null, name: null });
    fertig({ wahl: "vorhanden", konto_id: ziel, name: null });
  }
  const id = `w-${k.nummer}`;
  return (
    <form className="kern-stack" onSubmit={absenden} aria-label={`Konto für ${k.name}`}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id={`${id}-ziel`}
        label="Umsätze einlesen in"
        {...(offen ? { leer: "Bitte wählen" } : {})}
        werte={[
          ...passende.map((p) => [p.id, kontotitel(konten, p.id)] as [string, string]),
          [NEU, "Neues Konto"],
          [AUSLASSEN, "Nicht einlesen"],
        ]}
        wert={ziel}
        setWert={setZiel}
      />
      {ziel === NEU && (
        <Textfeld id={`${id}-name`} label="Name" wert={name} setWert={setName} maxLength={200} />
      )}
      {ziel === NEU && k.waehrung_waehlbar && (
        <Auswahl
          id={`${id}-waehrung`}
          label="Währung"
          hinweis="Die Datei nennt keine."
          werte={WAEHRUNGSWAHL}
          wert={waehrung}
          setWert={setWaehrung}
        />
      )}
      <Absenden>Übernehmen</Absenden>
    </form>
  );
}

/** Ob das Konto der Datei eines ist, das die Person schon angelegt hat. */
function Bankfrage({
  k,
  konten,
  entscheide,
  gesperrt,
}: {
  k: KontoVorschau;
  konten: Konto[];
  entscheide: (entscheidung: Entscheidung) => void;
  gesperrt: boolean;
}) {
  const titel = (id: string) => kontotitel(konten, id);
  const [erstes, ...weitere] = k.gleiche_bank;
  if (erstes === undefined) return null;
  const eines = weitere.length === 0;
  return (
    <Frage
      id={`v-dasselbe-${k.nummer}`}
      frage={
        eines
          ? `Du hast schon ein Konto „${titel(erstes)}“ bei dieser Bank. Ist es dasselbe?`
          : `Du hast schon ${k.gleiche_bank.length} passende Konten bei dieser Bank. Ist es eines davon?`
      }
      werte={[
        ...k.gleiche_bank.map(
          (id): [string, string] => [
            id,
            eines ? "Ja, dorthin einlesen" : `Ja, in „${titel(id)}“ einlesen`,
          ],
        ),
        [NEU, "Nein, neues Konto anlegen"],
      ]}
      wert={ungeklaert(k) ? "" : (k.konto_id ?? NEU)}
      setWert={(ziel) => {
        if (gesperrt) return;
        entscheide(
          ziel === NEU
            ? { wahl: "neu", konto_id: null }
            : { wahl: "vorhanden", konto_id: ziel, name: null },
        );
      }}
    />
  );
}

function Tagesfrage({
  id,
  frage: f,
  enthalten,
  setEnthalten,
}: {
  id: string;
  frage: Schemas["TagesfrageAusgabe"];
  /** Antwort der Person; `null`, solange sie fehlt. */
  enthalten: boolean | null;
  setEnthalten: (enthalten: boolean) => void;
}) {
  const tag = formatiereDatum(f.tag);
  if (f.antwort === "datei") {
    return (
      <Meldung art="info">
        Du hast den Kontostand vom {tag} angegeben, und die Datei enthält {umsatzzahl(f.umsaetze)}{" "}
        von diesem Tag. Laut Saldo der Datei{" "}
        {f.enthalten === 0
          ? "war davon noch nichts im angegebenen Stand enthalten."
          : f.enthalten === f.umsaetze
            ? "war das alles im angegebenen Stand schon enthalten."
            : `waren davon ${f.enthalten} im angegebenen Stand schon enthalten.`}
      </Meldung>
    );
  }
  return (
    <Frage
      id={id}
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
      wert={enthalten === null ? "" : enthalten ? "ja" : "nein"}
      setWert={(antwort) => setEnthalten(antwort === "ja")}
    />
  );
}

function Saldovergleich({
  p,
  waehrung,
  ohneStand,
}: {
  p: Kontoplan;
  waehrung: string;
  ohneStand: boolean;
}) {
  const betrag = (text: string) => formatiereBetrag(text, waehrung);
  if (p.schlusssaldo === null) {
    return (
      <p className="kern-body">
        {p.saldo_hinweis ?? "Die Datei nennt keinen Saldo, mit dem sich der Stand vergleichen lässt."}
      </p>
    );
  }
  if (p.uebernimmt_stand) {
    return (
      <p className="kern-body">
        Als Kontostand gilt danach der letzte der Datei: {betrag(p.schlusssaldo)} am{" "}
        {formatiereDatum(p.schlusssaldo_am)}.
      </p>
    );
  }
  if (p.abweichung === null) {
    return <p className="kern-body">Der Saldo der Datei passt zum berechneten Stand.</p>;
  }
  const { tag, laut_datei, berechnet, differenz } = p.abweichung;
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

function inhalt(p: Kontoplan): string {
  const doppelt =
    p.moegliche_dubletten > 0 &&
    `davon ${p.moegliche_dubletten} vielleicht doppelt; ${p.moegliche_dubletten === 1 ? "er zählt" : "sie zählen"} erst nach deiner Entscheidung`;
  return [
    p.neu === 0 ? "Keine neuen Umsätze" : p.neu === 1 ? "1 neuer Umsatz" : `${p.neu.toLocaleString("de-DE")} neue Umsätze`,
    doppelt,
    p.gebuehren > 0 && `${p.gebuehren} mit Gebühr`,
  ]
    .filter(Boolean)
    .join(", ");
}

function schonDa(p: Kontoplan): string {
  return [
    p.bekannt > 0 && `${umsatzzahl(p.bekannt)} aus einem früheren Auszug`,
    p.nachgetragen > 0 && `${umsatzzahl(p.nachgetragen)} aus einem früheren Import mit CSV-Profil`,
    p.storniert > 0 && `${umsatzzahl(p.storniert)}, von dir storniert`,
  ]
    .filter(Boolean)
    .join("; ");
}

function Planangaben({ p, waehrung }: { p: Kontoplan; waehrung: string }) {
  const betrag = (text: string) => formatiereBetrag(text, waehrung);
  const da = schonDa(p);
  return (
    <dl className="kern-description-list">
      <Zeile
        name="Zeitraum der Datei"
        wert={`${formatiereDatum(p.von)} bis ${formatiereDatum(p.bis)}`}
      />
      <Zeile name="Inhalt" wert={inhalt(p)} />
      {da !== "" && <Zeile name="Schon eingelesen" wert={da} />}
      <Zeile
        name="Beginn des Kontos"
        wert={formatiereDatum(p.nachher.anfang_am)}
        vorher={p.vorher ? formatiereDatum(p.vorher.anfang_am) : undefined}
      />
      <Zeile
        name="Berechneter Anfangsbestand"
        wert={betrag(p.nachher.anfangsbestand)}
        vorher={p.vorher ? betrag(p.vorher.anfangsbestand) : undefined}
      />
      <Zeile
        name="Stand heute"
        wert={betrag(p.nachher.stand_heute)}
        vorher={p.vorher ? betrag(p.vorher.stand_heute) : undefined}
      />
    </dl>
  );
}

function etikett(k: KontoVorschau): string | null {
  if (k.wahl === "auslassen") return "Wird nicht eingelesen";
  if (k.weg === "offen" || ungeklaert(k)) return null;
  if (k.wahl === "neu") return "Neu";
  return k.weg === "vorschlag" ? "Vorschlag" : null;
}

/** Name des Kontos, unter dem dieses entsteht. */
function darueber(k: KontoVorschau, v: Vorschau, konten: Konto[]): string | null {
  if (k.wahl !== "neu") return null;
  if (k.unter_nummer !== null) {
    return v.konten.find((anderes) => anderes.nummer === k.unter_nummer)?.name ?? null;
  }
  return k.unter_id === null ? null : kontoname(konten.find((konto) => konto.id === k.unter_id));
}

export function Kontovorschau({
  k,
  vorschau,
  konten,
  entscheidung,
  entscheide,
  zugeordnet,
  ordneZu,
  topfstaende,
  setTopfstaende,
  gesperrt,
}: {
  k: KontoVorschau;
  vorschau: Vorschau;
  konten: Konto[];
  entscheidung: Entscheidung | undefined;
  /** Mit der Nummer dieses Kontos oder eines seiner Töpfe. */
  entscheide: (nummer: number, neu: Entscheidung) => void;
  zugeordnet: ReadonlyMap<number, Topfziel>;
  ordneZu: (zeilen: number[], ziel: Topfziel | null) => void;
  topfstaende: Entscheidungen["topfstaende"];
  setTopfstaende: (neu: Entscheidungen["topfstaende"]) => void;
  gesperrt: boolean;
}) {
  const p = k.plan;
  const vorhanden = konten.find((konto) => konto.id === k.konto_id);
  const ohneStand = vorhanden !== undefined && vorhanden.bekannter_stand === null;
  const uebernehmen = entscheidung?.stand_uebernehmen ?? false;
  const anbieten =
    p !== null &&
    p.schlusssaldo !== null &&
    (uebernehmen || (!p.uebernimmt_stand && (p.abweichung !== null || ohneStand)));
  const zeichen = etikett(k);
  const unter = darueber(k, vorschau, konten);
  const offen = k.weg === "offen";
  const titel = offen ? "Konto wählen" : k.name;
  const wahl = (schliessen?: () => void) => (
    <Kontowahl
      k={k}
      konten={konten}
      fertig={(neu) => {
        schliessen?.();
        entscheide(k.nummer, neu);
      }}
    />
  );
  return (
    <section className="kern-stack" aria-labelledby={`v-konto-${k.nummer}`}>
      <div className="fm-stapel-eng">
        <div className="fm-neben">
          <h4 className="fm-titel-klein fm-umbruch" id={`v-konto-${k.nummer}`}>
            {titel}
          </h4>
          {zeichen && <span className="fm-etikett">{zeichen}</span>}
        </div>
        <p className="fm-klein fm-leise fm-umbruch">
          {[
            k.in_datei ? `In der Datei: ${k.in_datei}` : "Die Datei nennt kein Konto",
            !k.waehrung_waehlbar && k.waehrung,
            umsatzzahl(k.zeilen),
            unter && `wird Unterkonto von „${unter}“`,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {!offen && !gesperrt && (
          <div className="fm-aktionen">
            <Dialogknopf
              text={k.wahl === "neu" ? "Umbenennen oder anderes Konto wählen" : "Anderes Konto wählen"}
              titel={`Konto für „${k.in_datei ?? k.name}“`}
              klein
            >
              {wahl}
            </Dialogknopf>
          </div>
        )}
      </div>
      {offen && wahl()}
      <Bankfrage
        k={k}
        konten={konten}
        entscheide={(neu) => entscheide(k.nummer, neu)}
        gesperrt={gesperrt}
      />
      {/* Ohne Antwort ist offen, für welches Konto diese Zahlen gälten. */}
      {p && !offen && !ungeklaert(k) && (
        <>
          <Planangaben p={p} waehrung={k.waehrung} />
          {p.toepfe.length > 0 && (
            <Topfvorschau
              k={k}
              p={p}
              konten={konten}
              entscheide={entscheide}
              zugeordnet={zugeordnet}
              ordneZu={ordneZu}
              staende={topfstaende}
              setStaende={setTopfstaende}
              gesperrt={gesperrt}
            />
          )}
          {p.frage && (
            <Tagesfrage
              id={`v-enthalten-${k.nummer}`}
              frage={p.frage}
              enthalten={entscheidung?.im_stand_enthalten ?? null}
              setEnthalten={(im_stand_enthalten) => entscheide(k.nummer, { im_stand_enthalten })}
            />
          )}
          {k.art === "geldmarktfonds" ? (
            <Fondsstand
              k={k}
              p={p}
              wirdFonds={vorhanden !== undefined && vorhanden.art !== "geldmarktfonds"}
              bekanntAm={vorhanden?.bekannt_am ?? null}
              angabe={entscheidung?.bekannter_stand ?? null}
              setAngabe={(bekannter_stand) => entscheide(k.nummer, { bekannter_stand })}
              gesperrt={gesperrt}
            />
          ) : (
            <Saldovergleich p={p} waehrung={k.waehrung} ohneStand={ohneStand} />
          )}
          {anbieten && (
            <Haken
              id={`v-stand-${k.nummer}`}
              label={`Stand aus der Datei übernehmen: ${formatiereBetrag(p.schlusssaldo ?? "", k.waehrung)} am ${formatiereDatum(p.schlusssaldo_am)}`}
              wert={uebernehmen}
              setWert={(stand_uebernehmen) => entscheide(k.nummer, { stand_uebernehmen })}
            />
          )}
        </>
      )}
    </section>
  );
}
