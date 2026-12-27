// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten mit ihrem Stand (Fachkonzept Kap. 4.5 und 5.8, E-68, E-76). Ein Konto sieht nur, wer es anlegt,
// außer es ist für alle im Haushalt sichtbar; ändern darf es nur, wer es angelegt hat.
import { Landmark } from "lucide-react";
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Haken, Textfeld } from "../../kern/formular";
import {
  betragMitVorzeichen,
  betragZurEingabe,
  formatiereBetrag,
  umgekehrt,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { formatiereIban, kontoname, KONTOTYP, paare, type Konto } from "./texte";
import { useKonten } from "./useKonten";

/** Der Stand im Eingabefeld: Bei der Kreditkarte steht der offene Betrag ohne Minus. */
function standZurEingabe(konto: Konto | null): string {
  if (!konto || konto.bekannter_stand === null) return "";
  const stand = konto.bekannter_stand;
  return betragZurEingabe(konto.art === "kreditkarte" ? umgekehrt(stand) : stand);
}

function KontoFormular({ konto, fertig }: { konto: Konto | null; fertig: () => void }) {
  const [art, setArt] = useState<Schemas["Kontotyp"]>(konto?.art ?? "giro");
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

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const betrag = unbekannt ? null : betragMitVorzeichen(stand);
    if (!unbekannt && betrag === null) {
      setFehler(
        karte
          ? "Der offene Betrag ist ungültig. Gib ihn so ein: 250,00."
          : "Der Kontostand ist ungültig. Gib ihn so ein: 1.250,00 oder −80,00.",
      );
      return;
    }
    const body = {
      art,
      name,
      bank: bank.trim() || null,
      iban: iban.trim() || null,
      bekannter_stand: betrag !== null && karte ? umgekehrt(betrag) : betrag,
      bekannt_am: unbekannt ? null : tag,
      sichtbar,
      geschlossen_am: geschlossen || null,
    };
    setLaeuft(true);
    const { error } = konto
      ? await api.PUT("/api/konten/bankkonten/{konto_id}", {
          params: { path: { konto_id: konto.id } },
          body,
        })
      : await api.POST("/api/konten/bankkonten", { body });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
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
      <Textfeld id="k-name" label="Name" wert={name} setWert={setName} maxLength={200} />
      <Textfeld id="k-bank" label="Bank" optional wert={bank} setWert={setBank} maxLength={200} />
      <Textfeld id="k-iban" label="IBAN" optional wert={iban} setWert={setIban} maxLength={50} />
      {!unbekannt && (
        <>
          <Textfeld
            id="k-stand"
            label={karte ? "Offener Betrag in Euro" : "Kontostand in Euro"}
            hinweis={
              karte
                ? "Was du der Bank noch schuldest, ohne Minus. Ein Guthaben gibst du mit Minus an."
                : "Ist das Konto überzogen, mit Minus, etwa −80,00."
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
          Das Konto beginnt mit 0,00 € vor dem ersten Umsatz. Der Kontostand stimmt erst, wenn du
          einen Stand angibst. Das geht jederzeit.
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

function Kontozeile({ konto, geaendert }: { konto: Konto; geaendert: () => void }) {
  const angaben = [KONTOTYP[konto.art], konto.bank, konto.iban && formatiereIban(konto.iban)];
  const etiketten = [
    !konto.eigen && "Von einer anderen Person",
    konto.eigen && konto.sichtbar && "Für alle sichtbar",
    konto.geschlossen_am && `Geschlossen am ${formatiereDatum(konto.geschlossen_am)}`,
  ].filter((e) => typeof e === "string");
  const ohneStand = konto.bekannter_stand === null;
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <a className="kern-link fm-fett fm-umbruch" href={`#/konten/umsaetze/${konto.id}`}>
          {kontoname(konto)}
        </a>
        <span className="fm-fett fm-betrag">{formatiereBetrag(konto.stand)}</span>
      </div>
      <p className="fm-klein fm-leise fm-umbruch">{angaben.filter(Boolean).join(" · ")}</p>
      {(etiketten.length > 0 || ohneStand || konto.moegliche_dubletten > 0) && (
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
