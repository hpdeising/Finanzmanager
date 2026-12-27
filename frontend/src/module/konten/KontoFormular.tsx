// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Konto anlegen oder ändern (Fachkonzept Kap. 4.5, 5.8 und 5.9, E-76, E-77). Die Währung steht
// nach dem Anlegen fest.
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
import { KONTOTYP, paare, type Konto } from "./texte";

/** Der Stand im Eingabefeld: Bei der Kreditkarte steht der offene Betrag ohne Minus. */
function standZurEingabe(konto: Konto | null): string {
  if (!konto || konto.bekannter_stand === null) return "";
  const stand = konto.bekannter_stand;
  return betragZurEingabe(konto.art === "kreditkarte" ? umgekehrt(stand) : stand, konto.waehrung);
}

export function KontoFormular({
  konto,
  vorgabe = EURO,
  fertig,
}: {
  konto: Konto | null;
  /** Währung, mit der das Formular für ein neues Konto beginnt. */
  vorgabe?: string;
  /** Bekommt die Kennung des Kontos. */
  fertig: (id: string) => void;
}) {
  const [art, setArt] = useState<Schemas["Kontotyp"]>(konto?.art ?? "giro");
  const [waehrung, setWaehrung] = useState(konto?.waehrung ?? vorgabe);
  const [name, setName] = useState(konto?.name ?? "");
  const [bank, setBank] = useState(konto?.bank ?? "");
  const [iban, setIban] = useState(konto?.iban ?? "");
  const [stand, setStand] = useState(standZurEingabe(konto));
  const [tag, setTag] = useState(konto?.bekannt_am ?? heute());
  const [unbekannt, setUnbekannt] = useState(konto !== null && konto.bekannter_stand === null);
  const [sichtbar, setSichtbar] = useState(konto?.sichtbar ?? false);
  const [geschlossen, setGeschlossen] = useState(konto?.geschlossen_am ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const karte = art === "kreditkarte";
  const beispiel = (betrag: string) => betragZurEingabe(betrag, waehrung);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const betrag = unbekannt ? null : betragMitVorzeichen(stand);
    if (!unbekannt && betrag === null) {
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
      bekannt_am: unbekannt ? null : tag,
      sichtbar,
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
      <Textfeld id="k-name" label="Name" wert={name} setWert={setName} maxLength={200} />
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
      {konto && (
        <Textfeld
          id="k-geschlossen"
          label="Geschlossen am"
          hinweis="Ein geschlossenes Konto bleibt erhalten, nimmt aber nichts mehr an."
          optional
          type="date"
          bisHeute
          wert={geschlossen}
          setWert={setGeschlossen}
        />
      )}
      <Haken
        id="k-sichtbar"
        label="Für alle im Haushalt sichtbar"
        wert={sichtbar}
        setWert={setSichtbar}
      />
      <p className="kern-body fm-klein fm-leise">
        Dann sehen die anderen Stand und Umsätze. Ändern kannst nur du etwas.
      </p>
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
