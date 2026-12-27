// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Konto anlegen oder ändern (Fachkonzept Kap. 4.5, 5.8 bis 5.10, E-76 bis E-78). Die Währung
// steht nach dem Anlegen fest. An einem Topf lassen sich nur Name und Schließen ändern.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Haken, Textfeld } from "../../kern/formular";
import {
  betragMitVorzeichen,
  betragZurEingabe,
  formatiereBetrag,
  umgekehrt,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { EURO, inWaehrung, WAEHRUNGSWAHL } from "../../kern/waehrungen";
import { beschreibbar, kontoname, KONTOTYP, paare, type Konto } from "./texte";

/** Der Stand im Eingabefeld: Bei der Kreditkarte steht der offene Betrag ohne Minus. */
function standZurEingabe(konto: Konto | null): string {
  if (!konto || konto.bekannter_stand === null) return "";
  const stand = konto.bekannter_stand;
  return betragZurEingabe(konto.art === "kreditkarte" ? umgekehrt(stand) : stand, konto.waehrung);
}

/** Konten, unter denen dieses stehen kann: eigene, offene, die selbst oben stehen. */
function hauptkonten(konten: Konto[], konto: Konto | null): Konto[] {
  const hatUnterkonten = konten.some((k) => !k.topf && k.hauptkonto_id === konto?.id);
  if (konto !== null && hatUnterkonten) return [];
  return beschreibbar(konten).filter((k) => k.hauptkonto_id === null && k.id !== konto?.id);
}

export function KontoFormular({
  konto,
  konten,
  fertig,
}: {
  konto: Konto | null;
  konten: Konto[];
  /** Bekommt die Kennung des Kontos. */
  fertig: (id: string) => void;
}) {
  const [art, setArt] = useState<Schemas["Kontotyp"]>(konto?.art ?? "giro");
  const [waehrung, setWaehrung] = useState(konto?.waehrung ?? EURO);
  const [name, setName] = useState(konto?.name ?? "");
  const [bank, setBank] = useState(konto?.bank ?? "");
  const [iban, setIban] = useState(konto?.iban ?? "");
  const [stand, setStand] = useState(standZurEingabe(konto));
  const [tag, setTag] = useState(konto?.bekannt_am ?? heute());
  const [unbekannt, setUnbekannt] = useState(konto !== null && konto.bekannter_stand === null);
  const [sichtbar, setSichtbar] = useState(konto?.sichtbar ?? false);
  const [hauptkonto, setHauptkonto] = useState(konto?.hauptkonto_id ?? "");
  const [geschlossen, setGeschlossen] = useState(konto?.geschlossen_am ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const topf = konto?.topf ?? false;
  const oben = hauptkonten(konten, konto);
  const karte = art === "kreditkarte";
  const beispiel = (betrag: string) => betragZurEingabe(betrag, waehrung);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const betrag = unbekannt || topf ? null : betragMitVorzeichen(stand);
    if (!unbekannt && !topf && betrag === null) {
      setFehler(
        karte
          ? `Der offene Betrag ist ungültig. Gib ihn so ein: ${beispiel("250")}.`
          : `Der Kontostand ist ungültig. Gib ihn so ein: ${beispiel("1250")} oder ${beispiel("-80")}.`,
      );
      return;
    }
    const body = {
      art,
      waehrung,
      name,
      bank: bank.trim() || null,
      iban: iban.trim() || null,
      bekannter_stand: betrag !== null && karte ? umgekehrt(betrag) : betrag,
      bekannt_am: unbekannt || topf ? null : tag,
      sichtbar,
      hauptkonto_id: hauptkonto || null,
      topf,
      geschlossen_am: geschlossen || null,
    };
    setLaeuft(true);
    const { data, error } = konto
      ? await api.PUT("/api/konten/bankkonten/{konto_id}", {
          params: { path: { konto_id: konto.id } },
          body,
        })
      : await api.POST("/api/konten/bankkonten", { body });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig(konto?.id ?? data!.id);
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {konto?.nicht_lesbar && (
        <Meldung art="warning">
          Ein Text dieses Kontos lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn
          durch das, was im Feld steht.
        </Meldung>
      )}
      {!topf && (
        <>
          <Auswahl id="k-art" label="Art" werte={paare(KONTOTYP)} wert={art} setWert={setArt} />
          {konto ? (
            <p className="kern-body">
              Währung: {inWaehrung(waehrung)}. Sie steht seit dem Anlegen fest. Für eine andere legst du
              ein neues Konto an.
            </p>
          ) : (
            <Auswahl
              id="k-waehrung"
              label="Währung"
              hinweis="Nach dem Anlegen lässt sie sich nicht mehr ändern."
              werte={WAEHRUNGSWAHL}
              wert={waehrung}
              setWert={setWaehrung}
            />
          )}
        </>
      )}
      <Textfeld id="k-name" label="Name" wert={name} setWert={setName} maxLength={200} />
      {!topf && (
        <>
          {(oben.length > 0 || hauptkonto !== "") && (
            <Auswahl
              id="k-hauptkonto"
              label="Gehört zu"
              hinweis="Ein Unterkonto steht in der Übersicht unter seinem Hauptkonto."
              optional
              leer="Keinem anderen Konto"
              werte={oben.map((k) => [k.id, kontoname(k)] as const)}
              wert={hauptkonto}
              setWert={setHauptkonto}
            />
          )}
          <Textfeld id="k-bank" label="Bank" optional wert={bank} setWert={setBank} maxLength={200} />
          <Textfeld id="k-iban" label="IBAN" optional wert={iban} setWert={setIban} maxLength={50} />
          {!unbekannt && (
            <>
              <Textfeld
                id="k-stand"
                label={`${karte ? "Offener Betrag" : "Kontostand"} in ${inWaehrung(waehrung)}`}
                hinweis={
                  karte
                    ? "Was du der Bank noch schuldest, ohne Minus. Ein Guthaben gibst du mit Minus an."
                    : `Ist das Konto überzogen, mit Minus, etwa ${beispiel("-80")}.`
                }
                betrag
                wert={stand}
                setWert={setStand}
              />
              <Textfeld
                id="k-tag"
                label="Stand vom"
                hinweis={
                  konto
                    ? "Gemeint ist der Stand am Ende dieses Tages. Bei einem neuen Stand gelten seine schon erfassten Umsätze als enthalten."
                    : "Gemeint ist der Stand am Ende dieses Tages. Ältere Umsätze kannst du jederzeit einlesen."
                }
                type="date"
                bisHeute
                wert={tag}
                setWert={setTag}
              />
            </>
          )}
          <Haken
            id="k-unbekannt"
            label="Ich kenne den Stand nicht"
            wert={unbekannt}
            setWert={setUnbekannt}
          />
          {unbekannt && (
            <Meldung art="info">
              Das Konto beginnt mit {formatiereBetrag("0", waehrung)} vor dem ersten Umsatz. Der
              Kontostand stimmt erst, wenn du einen Stand angibst. Das geht jederzeit.
            </Meldung>
          )}
        </>
      )}
      {konto && (
        <Textfeld
          id="k-geschlossen"
          label="Geschlossen am"
          hinweis={
            topf
              ? "Ein geschlossener Topf bleibt erhalten, nimmt aber nichts mehr an. Sein Stand muss dafür null sein."
              : "Ein geschlossenes Konto bleibt erhalten, nimmt aber nichts mehr an."
          }
          optional
          type="date"
          bisHeute
          wert={geschlossen}
          setWert={setGeschlossen}
        />
      )}
      {hauptkonto === "" ? (
        <>
          <Haken
            id="k-sichtbar"
            label="Für alle im Haushalt sichtbar"
            wert={sichtbar}
            setWert={setSichtbar}
          />
          <p className="kern-body fm-klein fm-leise">
            Dann sehen die anderen Stand und Umsätze. Ändern kannst nur du etwas.
          </p>
        </>
      ) : (
        <p className="kern-body fm-klein fm-leise">
          Wer es sieht, richtet sich nach dem Hauptkonto.
        </p>
      )}
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
