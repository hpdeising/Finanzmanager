// SPDX-License-Identifier: AGPL-3.0-or-later
// Formulare der eigenen Forderungen (Fachkonzept E-70). Zinsen entstehen nur aus Regeln, die der
// Nutzer einträgt; das Programm schlägt weder Verzug noch einen Zinssatz vor.
import { useState, type FormEvent } from "react";

import { api, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Haken, Knopf, Mehrzeilig, paare, Textfeld } from "../../kern/formular";
import { betragAusEingabe, betragZurEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { useSenden } from "../../kern/senden";
import {
  BESTANDTEILART,
  EREIGNIS,
  GRUPPE,
  teilname,
  titelname,
  ZINSREGELTYP,
  type Bestandteil,
  type Ereignisart,
  type Forderung,
  type Zinsregel,
} from "./texte";

export const LAENGE = { name: 300, anschrift: 1000, notiz: 20000 };
export const oderNichts = (text: string) => text.trim() || null;

const LAENDER: [string, string][] = [
  ["BW", "Baden-Württemberg"],
  ["BY", "Bayern"],
  ["BE", "Berlin"],
  ["BB", "Brandenburg"],
  ["HB", "Bremen"],
  ["HH", "Hamburg"],
  ["HE", "Hessen"],
  ["MV", "Mecklenburg-Vorpommern"],
  ["NI", "Niedersachsen"],
  ["NW", "Nordrhein-Westfalen"],
  ["RP", "Rheinland-Pfalz"],
  ["SL", "Saarland"],
  ["SN", "Sachsen"],
  ["ST", "Sachsen-Anhalt"],
  ["SH", "Schleswig-Holstein"],
  ["TH", "Thüringen"],
];

export function Landwahl({
  id,
  label,
  wert,
  setWert,
}: {
  id: string;
  label: string;
  wert: string;
  setWert: (wert: string) => void;
}) {
  return (
    <Auswahl
      id={id}
      label={label}
      optional
      werte={LAENDER}
      wert={wert}
      setWert={setWert}
      leer="Keine Angabe"
    />
  );
}

// --- Schuldner ------------------------------------------------------------------------------

export interface Schuldnerfelder {
  name: string;
  anschrift: string;
  kontakt: string;
  notiz: string;
}
export const LEERER_SCHULDNER: Schuldnerfelder = {
  name: "",
  anschrift: "",
  kontakt: "",
  notiz: "",
};

export const alsSchuldner = (s: Schuldnerfelder): Schemas["SchuldnerEingabe"] => ({
  name: s.name,
  anschrift: oderNichts(s.anschrift),
  kontakt: oderNichts(s.kontakt),
  notiz: oderNichts(s.notiz),
});

export function SchuldnerFelder({
  wert,
  setWert,
}: {
  wert: Schuldnerfelder;
  setWert: (wert: Schuldnerfelder) => void;
}) {
  return (
    <>
      <Textfeld
        id="fs-name"
        label="Name"
        wert={wert.name}
        setWert={(name) => setWert({ ...wert, name })}
        maxLength={LAENGE.name}
      />
      <Mehrzeilig
        id="fs-anschrift"
        label="Anschrift"
        hinweis="Eine Angabe je Zeile, zuletzt PLZ und Ort. Sie steht in den Schreiben als Empfänger."
        optional
        wert={wert.anschrift}
        setWert={(anschrift) => setWert({ ...wert, anschrift })}
        maxLength={LAENGE.anschrift}
      />
      <Textfeld
        id="fs-kontakt"
        label="Telefon oder E-Mail"
        optional
        wert={wert.kontakt}
        setWert={(kontakt) => setWert({ ...wert, kontakt })}
        maxLength={LAENGE.anschrift}
      />
      <Mehrzeilig
        id="fs-notiz"
        label="Notiz zur Person"
        optional
        wert={wert.notiz}
        setWert={(notiz) => setWert({ ...wert, notiz })}
        maxLength={LAENGE.notiz}
      />
    </>
  );
}

// --- Bestandteile und Zinsregeln ---------------------------------------------------------------

interface Regelfelder {
  nr: number;
  typ: Schemas["Zinsregeltyp"];
  wert: string;
  ab: string;
  bis: string;
}

export interface Teilfelder {
  art: keyof typeof BESTANDTEILART;
  betrag: string;
  bezeichnung: string;
  entstanden: string;
  faellig: string;
  kenntnis: string;
  regeln: Regelfelder[];
}

export const LEERER_TEIL: Teilfelder = {
  art: "hauptforderung",
  betrag: "",
  bezeichnung: "",
  entstanden: "",
  faellig: "",
  kenntnis: "",
  regeln: [],
};

const teilfelder = (b: Bestandteil): Teilfelder => ({
  art: b.art as Teilfelder["art"],
  betrag: betragZurEingabe(b.betrag),
  bezeichnung: b.bezeichnung ?? "",
  entstanden: b.entstanden_am ?? "",
  faellig: b.faellig_am ?? "",
  kenntnis: b.kenntnis_am ?? "",
  regeln: b.zinsregeln.map((r, nr) => ({
    nr,
    typ: r.typ,
    wert: (r.satz ?? r.aufschlag ?? "").replace(".", ","),
    ab: r.ab ?? "",
    bis: r.bis ?? "",
  })),
});

/** Die Zinsregeln für den Server oder eine Meldung, was daran nicht stimmt. */
function alsRegeln(felder: Regelfelder[]): Zinsregel[] | string {
  const regeln: Zinsregel[] = [];
  for (const f of felder) {
    const zahl = f.typ === "fest" || f.typ === "basiszins_plus" ? betragAusEingabe(f.wert) : null;
    if ((f.typ === "fest" || f.typ === "basiszins_plus") && zahl === null) {
      return "Der Zinssatz ist ungültig, etwa 4 oder 4,5.";
    }
    regeln.push({
      typ: f.typ,
      ab: oderNichts(f.ab),
      bis: f.typ === "keine" ? null : oderNichts(f.bis),
      satz: f.typ === "fest" ? zahl : null,
      aufschlag: f.typ === "basiszins_plus" ? zahl : null,
    });
  }
  return regeln;
}

/** Der Bestandteil für den Server oder eine Meldung, was daran nicht stimmt. */
export function alsBestandteil(f: Teilfelder): Schemas["ForderungsbestandteilEingabe"] | string {
  const betrag = betragAusEingabe(f.betrag);
  if (betrag === null) return "Der Betrag ist ungültig, etwa 1.250,00.";
  const zinsregeln = alsRegeln(f.regeln);
  if (typeof zinsregeln === "string") return zinsregeln;
  return {
    art: f.art,
    betrag,
    bezeichnung: oderNichts(f.bezeichnung),
    entstanden_am: oderNichts(f.entstanden),
    faellig_am: oderNichts(f.faellig),
    kenntnis_am: oderNichts(f.kenntnis),
    zinsregeln,
  };
}

function RegelFelder({
  regel,
  nummer,
  setRegel,
  entferne,
}: {
  regel: Regelfelder;
  nummer: number;
  setRegel: (regel: Regelfelder) => void;
  entferne: () => void;
}) {
  const id = `fz-${regel.nr}`;
  return (
    <fieldset className="kern-fieldset">
      <legend className="kern-label">Zinsregel {nummer}</legend>
      <div className="kern-fieldset__body kern-stack">
        <Auswahl
          id={`${id}-typ`}
          label="Zinssatz"
          werte={paare(ZINSREGELTYP)}
          wert={regel.typ}
          setWert={(typ) => setRegel({ ...regel, typ })}
        />
        {(regel.typ === "fest" || regel.typ === "basiszins_plus") && (
          <Textfeld
            id={`${id}-wert`}
            label={regel.typ === "fest" ? "Prozent im Jahr" : "Aufschlag in Prozentpunkten"}
            betrag
            wert={regel.wert}
            setWert={(wert) => setRegel({ ...regel, wert })}
          />
        )}
        <Textfeld
          id={`${id}-ab`}
          label="Zinsen ab"
          type="date"
          wert={regel.ab}
          setWert={(ab) => setRegel({ ...regel, ab })}
        />
        {regel.typ !== "keine" && (
          <Textfeld
            id={`${id}-bis`}
            label="Zinsen bis"
            optional
            type="date"
            wert={regel.bis}
            setWert={(bis) => setRegel({ ...regel, bis })}
          />
        )}
        <Knopf onClick={entferne}>Zinsregel {nummer} entfernen</Knopf>
      </div>
    </fieldset>
  );
}

/** Felder eines Bestandteils; ``gebucht`` lässt nur, was sich ohne Storno ändern lässt. */
export function BestandteilFelder({
  wert,
  setWert,
  gebucht = false,
}: {
  wert: Teilfelder;
  setWert: (wert: Teilfelder) => void;
  gebucht?: boolean;
}) {
  const setze = (teil: Partial<Teilfelder>) => setWert({ ...wert, ...teil });
  return (
    <>
      {!gebucht && (
        <>
          <Auswahl
            id="fb-art"
            label="Art"
            werte={paare(BESTANDTEILART)}
            wert={wert.art}
            setWert={(art) => setze({ art, ...(art === "zinsen" ? { regeln: [] } : {}) })}
          />
          <Textfeld
            id="fb-betrag"
            label="Betrag in Euro"
            betrag
            wert={wert.betrag}
            setWert={(betrag) => setze({ betrag })}
          />
          <Textfeld
            id="fb-entstanden"
            label="Entstanden am"
            hinweis="Der Tag, an dem du Geld gegeben oder etwas geleistet hast."
            optional
            type="date"
            bisHeute
            wert={wert.entstanden}
            setWert={(entstanden) => setze({ entstanden })}
          />
        </>
      )}
      <Textfeld
        id="fb-faellig"
        label="Fällig am"
        hinweis="Ab diesem Tag kannst du die Zahlung verlangen. Ohne Tag rechnet das Programm keine Verjährung."
        optional
        type="date"
        wert={wert.faellig}
        setWert={(faellig) => setze({ faellig })}
      />
      <details className="fm-aufklapper">
        <summary>Weitere Angaben und Zinsen</summary>
        <div className="kern-stack">
          <Textfeld
            id="fb-bezeichnung"
            label="Eigene Bezeichnung"
            optional
            wert={wert.bezeichnung}
            setWert={(bezeichnung) => setze({ bezeichnung })}
            maxLength={LAENGE.name}
          />
          <Textfeld
            id="fb-kenntnis"
            label="Davon erfahren am"
            hinweis="Nur, wenn du erst später davon erfahren hast."
            optional
            type="date"
            wert={wert.kenntnis}
            setWert={(kenntnis) => setze({ kenntnis })}
          />
          {wert.art === "zinsen" ? (
            <p className="kern-body">Auf Zinsen rechnet das Programm keine weiteren Zinsen.</p>
          ) : (
            <>
              <p className="kern-body">
                Zinsen rechnet das Programm nur nach Regeln, die du hier einträgst. Es schlägt
                keinen Zinssatz vor.
              </p>
              {wert.regeln.map((regel, i) => (
                <RegelFelder
                  key={regel.nr}
                  regel={regel}
                  nummer={i + 1}
                  setRegel={(neu) =>
                    setze({ regeln: wert.regeln.map((r) => (r.nr === neu.nr ? neu : r)) })
                  }
                  entferne={() => setze({ regeln: wert.regeln.filter((r) => r.nr !== regel.nr) })}
                />
              ))}
              <Knopf
                art="secondary"
                onClick={() =>
                  setze({
                    regeln: [
                      ...wert.regeln,
                      {
                        nr: Math.max(-1, ...wert.regeln.map((r) => r.nr)) + 1,
                        typ: "fest",
                        wert: "",
                        ab: "",
                        bis: "",
                      },
                    ],
                  })
                }
              >
                Zinsregel hinzufügen
              </Knopf>
            </>
          )}
        </div>
      </details>
    </>
  );
}

export function BestandteilFormular({
  forderungId,
  teil,
  fertig,
}: {
  forderungId: string;
  teil: Bestandteil | null;
  fertig: () => void;
}) {
  const [felder, setFelder] = useState(teil ? teilfelder(teil) : LEERER_TEIL);
  const { fehler, setFehler, laeuft, sende } = useSenden(fertig);

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const body = alsBestandteil(felder);
    if (typeof body === "string") {
      setFehler(body);
      return;
    }
    const pfad = { forderung_id: forderungId };
    if (teil === null) {
      void sende(
        api.POST("/api/forderungen/forderungen/{forderung_id}/bestandteile", {
          params: { path: pfad },
          body,
        }),
      );
      return;
    }
    const { bezeichnung = null, faellig_am = null, kenntnis_am = null, zinsregeln = [] } = body;
    void sende(
      api.PUT("/api/forderungen/forderungen/{forderung_id}/bestandteile/{bestandteil_id}", {
        params: { path: { ...pfad, bestandteil_id: teil.id } },
        body: { bezeichnung, faellig_am, kenntnis_am, zinsregeln },
      }),
    );
  }

  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {teil?.nicht_lesbar && (
        <Meldung art="warning">
          Die Bezeichnung lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt sie.
        </Meldung>
      )}
      {teil && (
        <p className="kern-body">
          Art, Betrag und Tag der Entstehung sind gebucht. Sind sie falsch, storniere den Teil und
          lege ihn neu an.
        </p>
      )}
      <BestandteilFelder wert={felder} setWert={setFelder} gebucht={teil !== null} />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

// --- Rechenvorgaben ----------------------------------------------------------------------------

export type Vorgaben = Schemas["Rechenvorgaben"];

export const VORGABEN: Vorgaben = {
  anrechnung: "bgb_367",
  reihenfolge: null,
  tageszaehlung: "act_365",
  zinsbeginn: "genannter_tag",
  zahltag: "alter_betrag",
  teilung: "kalender",
  p01: "frueheres_ende",
  p02: "frueheres_ende",
  p17: "frueheres_ende",
};

const REIHENFOLGEN = (
  [
    ["kosten", "zinsen", "hauptforderung"],
    ["kosten", "hauptforderung", "zinsen"],
    ["zinsen", "kosten", "hauptforderung"],
    ["zinsen", "hauptforderung", "kosten"],
    ["hauptforderung", "kosten", "zinsen"],
    ["hauptforderung", "zinsen", "kosten"],
  ] as const
).map((gruppen) => [gruppen.join(","), gruppen.map((g) => GRUPPE[g]).join(", ")] as const);

const FRUEHER = "Früheres Ende zeigen";

export function VorgabenFelder({
  wert,
  setWert,
}: {
  wert: Vorgaben;
  setWert: (wert: Vorgaben) => void;
}) {
  return (
    <details className="fm-aufklapper">
      <summary>So wird gerechnet</summary>
      <div className="kern-stack">
        <Auswahl
          id="fv-anrechnung"
          label="Worauf eine Zahlung zuerst angerechnet wird"
          werte={[
            ["bgb_367", "Kosten, Zinsen, Hauptforderung (§ 367 Abs. 1 BGB)"],
            ["individuell", "Andere Reihenfolge, so vereinbart"],
          ]}
          wert={wert.anrechnung ?? "bgb_367"}
          setWert={(anrechnung) =>
            setWert({
              ...wert,
              anrechnung,
              reihenfolge:
                anrechnung === "individuell" ? ["hauptforderung", "zinsen", "kosten"] : null,
            })
          }
        />
        {wert.anrechnung === "individuell" && (
          <Auswahl
            id="fv-reihenfolge"
            label="Vereinbarte Reihenfolge"
            werte={REIHENFOLGEN}
            wert={(wert.reihenfolge ?? []).join(",")}
            setWert={(text) =>
              setWert({ ...wert, reihenfolge: text.split(",") as Schemas["Gruppe"][] })
            }
          />
        )}
        <Auswahl
          id="fv-tage"
          label="Tage im Jahr für die Zinsen"
          werte={[
            ["act_365", "Genaue Tage, 365 Tage im Jahr"],
            ["act_act", "Genaue Tage, im Schaltjahr 366"],
            ["act_360", "Genaue Tage, 360 Tage im Jahr"],
            ["30_360", "30 Tage im Monat, 360 im Jahr"],
          ]}
          wert={wert.tageszaehlung ?? "act_365"}
          setWert={(tageszaehlung) => setWert({ ...wert, tageszaehlung })}
        />
        <Auswahl
          id="fv-beginn"
          label="Erster Tag mit Zinsen"
          werte={[
            ["genannter_tag", "Der eingetragene Tag"],
            ["folgetag", "Der Tag danach"],
          ]}
          wert={wert.zinsbeginn ?? "genannter_tag"}
          setWert={(zinsbeginn) => setWert({ ...wert, zinsbeginn })}
        />
        <Auswahl
          id="fv-zahltag"
          label="Zinsen am Tag einer Zahlung"
          werte={[
            ["alter_betrag", "Noch auf den alten Betrag"],
            ["verminderter_betrag", "Schon auf den verminderten Betrag"],
          ]}
          wert={wert.zahltag ?? "alter_betrag"}
          setWert={(zahltag) => setWert({ ...wert, zahltag })}
        />
        <p className="kern-body">
          Bei der Verjährung sind drei Fragen ungeklärt. Voreingestellt zeigt das Programm immer das
          frühere Ende, damit du nichts versäumst.
        </p>
        <Auswahl
          id="fv-p01"
          label="Das Ende fällt auf ein Wochenende oder einen Feiertag"
          werte={[
            ["frueheres_ende", FRUEHER],
            ["nicht_verschieben", "Es bleibt bei diesem Tag"],
            ["verschieben", "Es verschiebt sich auf den nächsten Werktag"],
          ]}
          wert={wert.p01 ?? "frueheres_ende"}
          setWert={(p01) => setWert({ ...wert, p01 })}
        />
        <Auswahl
          id="fv-p02"
          label="Eine Teilzahlung lässt die Frist neu beginnen"
          werte={[
            ["frueheres_ende", FRUEHER],
            ["angerechnete", "Nur für den Teil, auf den sie angerechnet ist"],
            ["alle", "Für alle Teile"],
          ]}
          wert={wert.p02 ?? "frueheres_ende"}
          setWert={(p02) => setWert({ ...wert, p02 })}
        />
        <Auswahl
          id="fv-p17"
          label="Eine Zahlung ging zurück"
          werte={[
            ["frueheres_ende", FRUEHER],
            ["kein_neubeginn", "Die Frist beginnt nicht neu"],
            ["neubeginn", "Die Frist beginnt neu"],
          ]}
          wert={wert.p17 ?? "frueheres_ende"}
          setWert={(p17) => setWert({ ...wert, p17 })}
        />
      </div>
    </details>
  );
}

// --- Zahlungen und Ereignisse ------------------------------------------------------------------

export function ZahlungFormular({
  forderungId,
  fertig,
}: {
  forderungId: string;
  fertig: () => void;
}) {
  const [datum, setDatum] = useState(heute());
  const [betrag, setBetrag] = useState("");
  const { fehler, setFehler, laeuft, sende } = useSenden(fertig);

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const wert = betragAusEingabe(betrag);
    if (wert === null) {
      setFehler("Der Betrag ist ungültig, etwa 50,00.");
      return;
    }
    void sende(
      api.POST("/api/forderungen/forderungen/{forderung_id}/zahlungen", {
        params: { path: { forderung_id: forderungId } },
        body: { datum, betrag: wert },
      }),
    );
  }

  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Ist die Zahlung schon als Umsatz auf einem deiner Konten, ordne sie besser dort zu. Dann
        zählt sie nur einmal.
      </p>
      <Textfeld
        id="fe-datum"
        label="Eingegangen am"
        type="date"
        bisHeute
        wert={datum}
        setWert={setDatum}
      />
      <Textfeld id="fe-betrag" label="Betrag in Euro" betrag wert={betrag} setWert={setBetrag} />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

const MIT_LAND: readonly Ereignisart[] = [
  "zustellung_vollstreckungsbescheid",
  "zustellung_urteil",
  "zustellung_kostenfestsetzungsbeschluss",
];

export function EreignisFormular({ daten, fertig }: { daten: Forderung; fertig: () => void }) {
  const [art, setArt] = useState<Ereignisart>("ratenplan_vereinbart");
  const [datum, setDatum] = useState(heute());
  const [betrag, setBetrag] = useState("");
  const [umfang, setUmfang] = useState<Schemas["Erlassumfang"]>("betrag");
  const [teile, setTeile] = useState<string[]>([]);
  const [versaeumnis, setVersaeumnis] = useState(false);
  const [land, setLand] = useState("");
  const [titelId, setTitelId] = useState("");
  const { fehler, setFehler, laeuft, sende } = useSenden(fertig);
  const mitBetrag = art === "ratenplan_vereinbart" || (art === "erlass" && umfang === "betrag");

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const wert = mitBetrag ? betragAusEingabe(betrag) : null;
    if (mitBetrag && wert === null) {
      setFehler("Der Betrag ist ungültig, etwa 50,00.");
      return;
    }
    const zurueck = art === "zahlung_zurueckgegeben";
    void sende(
      api.POST("/api/forderungen/forderungen/{forderung_id}/ereignisse", {
        params: { path: { forderung_id: daten.id } },
        body: {
          typ: zurueck ? "zahlung" : art,
          datum,
          zurueckgegeben: zurueck,
          rate: art === "ratenplan_vereinbart" ? wert : null,
          umfang: art === "erlass" ? umfang : null,
          betrag: art === "erlass" ? wert : null,
          bestandteile: art === "erlass" && umfang === "betrag" ? teile : [],
          versaeumnisurteil: art === "zustellung_urteil" && versaeumnis,
          gericht_land: MIT_LAND.includes(art) ? oderNichts(land) : null,
          titel_id: oderNichts(titelId),
        },
      }),
    );
  }

  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="fe-art"
        label="Was ist passiert?"
        werte={paare(EREIGNIS)}
        wert={art}
        setWert={(neu) => {
          setArt(neu);
          setTitelId("");
        }}
      />
      {art === "zahlung_zurueckgegeben" && (
        <p className="kern-body">
          Für eine Zahlung, die nicht hier erfasst ist und zurückging. Sie mindert den offenen
          Betrag nicht.
        </p>
      )}
      <Textfeld
        id="fe-datum"
        label="Tag"
        type="date"
        bisHeute
        wert={datum}
        setWert={setDatum}
      />
      {art === "erlass" && (
        <Auswahl
          id="fe-umfang"
          label="Worauf verzichtest du?"
          werte={[
            ["betrag", "Auf einen Betrag"],
            ["rest", "Auf den ganzen Rest"],
          ]}
          wert={umfang}
          setWert={setUmfang}
        />
      )}
      {mitBetrag && (
        <Textfeld
          id="fe-betrag"
          label={art === "erlass" ? "Betrag in Euro" : "Rate im Monat in Euro"}
          betrag
          wert={betrag}
          setWert={setBetrag}
        />
      )}
      {art === "erlass" && umfang === "betrag" && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Für welche Teile?</legend>
          <div className="kern-fieldset__body">
            {daten.bestandteile
              .filter((b) => b.storniert_am === null)
              .map((b) => (
                <Haken
                  key={b.id}
                  id={`fe-teil-${b.id}`}
                  label={teilname(b)}
                  wert={teile.includes(b.kennung)}
                  setWert={(an) =>
                    setTeile(an ? [...teile, b.kennung] : teile.filter((k) => k !== b.kennung))
                  }
                />
              ))}
          </div>
        </fieldset>
      )}
      {art === "zustellung_urteil" && (
        <Haken
          id="fe-versaeumnis"
          label="Es ist ein Versäumnisurteil"
          wert={versaeumnis}
          setWert={setVersaeumnis}
        />
      )}
      {MIT_LAND.includes(art) && (
        <Landwahl id="fe-land" label="Bundesland des Gerichts" wert={land} setWert={setLand} />
      )}
      {daten.titel.length > 0 &&
        !(
          [
            "erlass",
            "ratenplan_vereinbart",
            "ratenplan_beendet",
            "zahlung_zurueckgegeben",
          ] as Ereignisart[]
        ).includes(art) && (
          <Auswahl
            id="fe-titel"
            label="Gehört zum Titel"
            optional
            werte={daten.titel.map((t) => [t.id, titelname(t)] as const)}
            wert={titelId}
            setWert={setTitelId}
            leer="Keine Angabe"
          />
        )}
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
