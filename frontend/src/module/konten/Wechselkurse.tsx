// SPDX-License-Identifier: AGPL-3.0-or-later
// Wechselkurse zu Konten in fremder Währung (Fachkonzept Kap. 5.9 und 11.1, E-77): die der EZB,
// geladen nur mit Zustimmung, und eigene Kurse für Tage ohne Kurs der EZB.
import { Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Knopf, Textfeld } from "../../kern/formular";
import { zahlAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { useSenden } from "../../kern/senden";
import { EURO, WAEHRUNGSWAHL } from "../../kern/waehrungen";
import { Wechselkurshinweis } from "../../kern/Wechselkurshinweis";
import { Kontenkopf } from "./Kontenkopf";
import { istFremd, kurstext, ZU_WECHSELKURSEN, type Konto } from "./texte";
import { useKonten } from "./useKonten";

type Stand = Schemas["WechselkurseAusgabe"];

/** Fehlende Kurse laden; die Meldung sagt, warum es nicht ging. */
async function ladeKurse(vonSelbst: boolean): Promise<{ neu: boolean; meldung: string | null }> {
  const { data, error } = await api.POST("/api/konten/wechselkurse/abruf", {
    body: { von_selbst: vonSelbst },
  });
  return data ?? { neu: false, meldung: fehlertext(error) };
}

const geladenBis = (stand: Stand) =>
  stand.bis === null ? "noch nicht geladen" : `geladen bis ${formatiereDatum(stand.bis)}`;

/**
 * Auf der Seite der Konten: Hinweis vor dem ersten Laden, danach der Stand. Beim Öffnen lädt das
 * Programm fehlende Kurse; ob es heute noch dran ist, entscheidet der Server. Ohne Konto in
 * fremder Währung steht hier nichts, und niemand wird gefragt.
 */
export function Wechselkursstand({ konten, geladen }: { konten: Konto[]; geladen: () => void }) {
  const fremd = konten.some(istFremd);
  const [stand, setStand] = useState<Stand | null>(null);
  const [meldung, setMeldung] = useState<string | null>(null);
  const melde = useRef(geladen);
  useEffect(() => {
    melde.current = geladen;
  }, [geladen]);
  const lies = useCallback(async (nochDa: () => boolean, vonSelbst: boolean) => {
    const { data } = await api.GET("/api/wechselkurse");
    if (!data || !nochDa()) return;
    setStand(data);
    if (!data.zugestimmt) return;
    const ergebnis = await ladeKurse(vonSelbst);
    if (!nochDa()) return;
    setMeldung(ergebnis.meldung);
    if (!ergebnis.neu) return;
    melde.current();
    const danach = await api.GET("/api/wechselkurse");
    if (danach.data && nochDa()) setStand(danach.data);
  }, []);
  useEffect(() => {
    if (!fremd) return;
    let da = true;
    void lies(() => da, true);
    return () => {
      da = false;
    };
  }, [fremd, lies]);

  if (!fremd || stand === null) return null;
  return (
    <>
      {meldung && <Meldung art="warning">{meldung}</Meldung>}
      {!stand.zugestimmt && (
        <Wechselkurshinweis adresse={stand.adresse} zugestimmt={() => void lies(() => true, false)} />
      )}
      <p className="fm-klein fm-leise">
        Wechselkurse der EZB: {geladenBis(stand)}.{" "}
        <a className="kern-link" href={ZU_WECHSELKURSEN}>
          Wechselkurse ansehen und eintragen
        </a>
      </p>
    </>
  );
}

function KursFormular({
  vorgabe,
  fertig,
}: {
  vorgabe: string;
  fertig: (stand: Stand) => void;
}) {
  const [waehrung, setWaehrung] = useState(vorgabe);
  const [tag, setTag] = useState(heute());
  const [kurs, setKurs] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const zahl = zahlAusEingabe(kurs);
    if (waehrung === "") return setFehler("Wähle eine Währung.");
    if (zahl === null) return setFehler("Der Kurs ist ungültig. Gib ihn so ein: 1,0825.");
    setLaeuft(true);
    const { data, error } = await api.POST("/api/wechselkurse/eigene", {
      body: { waehrung, tag, kurs: zahl },
    });
    setLaeuft(false);
    if (data) fertig(data);
    else setFehler(fehlertext(error));
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="w-waehrung"
        label="Währung"
        leer="Bitte wählen"
        werte={WAEHRUNGSWAHL.filter(([kuerzel]) => kuerzel !== EURO)}
        wert={waehrung}
        setWert={setWaehrung}
      />
      <Textfeld
        id="w-tag"
        label="Tag"
        hinweis="Der Kurs gilt ab diesem Tag, bis du einen neueren einträgst."
        type="date"
        bisHeute
        wert={tag}
        setWert={setTag}
      />
      <Textfeld
        id="w-kurs"
        label={`So viel ${waehrung || "der Währung"} bekommst du für 1 €`}
        hinweis="Höchstens acht Nachkommastellen, etwa 1,0825."
        betrag
        wert={kurs}
        setWert={setKurs}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function EigeneKurse({
  stand,
  konten,
  setStand,
}: {
  stand: Stand;
  konten: Konto[];
  setStand: (stand: Stand) => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const fremde = konten.filter(istFremd);
  const vorgabe = (fremde.find((k) => k.umrechnung === null) ?? fremde[0])?.waehrung ?? "";
  async function loesche(kurs_id: string) {
    const { data, error } = await api.DELETE("/api/wechselkurse/eigene/{kurs_id}", {
      params: { path: { kurs_id } },
    });
    if (data) setStand(data);
    setFehler(data ? null : fehlertext(error));
  }
  return (
    <section className="kern-stack" aria-labelledby="eigene-kurse">
      <h2 className="kern-heading-medium" id="eigene-kurse">
        Eigene Kurse
      </h2>
      <p className="kern-body">
        Für Währungen und Tage, zu denen die EZB keinen Kurs nennt. Gibt es einen der EZB, gilt
        dieser. Deine Kurse gelten für deine Konten und dein Depot; nur du siehst sie.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-aktionsleiste">
        <Dialogknopf text="Kurs eintragen" Symbol={Plus}>
          {(schliessen) => (
            <KursFormular
              vorgabe={vorgabe}
              fertig={(neu) => {
                schliessen();
                setStand(neu);
              }}
            />
          )}
        </Dialogknopf>
      </div>
      {stand.eigene.length === 0 ? (
        <p className="kern-body">Noch kein eigener Kurs.</p>
      ) : (
        <ul className="fm-eintraege">
          {stand.eigene.map((k) => (
            <li key={k.id} className="fm-stapel-eng">
              <p>
                <span className="fm-fett">{kurstext(k.kurs, k.waehrung)}</span> vom{" "}
                {formatiereDatum(k.tag)}
              </p>
              <Rueckfrage
                text={`Kurs ${k.waehrung} vom ${formatiereDatum(k.tag)} löschen`}
                frage="Beträge ab diesem Tag werden dann zu einem älteren Kurs von dir umgerechnet oder gar nicht mehr."
                ja="Ja, löschen"
                tue={() => loesche(k.id)}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Wechselkurse() {
  const { konten, fehler: ladefehler, lade } = useKonten();
  const [stand, setStand] = useState<Stand | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erfolg, setErfolg] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const lies = useCallback(async () => {
    const { data, error } = await api.GET("/api/wechselkurse");
    if (data) setStand(data);
    else setFehler(fehlertext(error));
  }, []);
  useEffect(() => void lies(), [lies]);
  const { fehler: sendefehler, sende } = useSenden(() => {
    setErfolg(null);
    void lies();
  });
  const fremd = (konten ?? []).some(istFremd);

  async function ladeJetzt() {
    setFehler(null);
    setErfolg(null);
    setLaeuft(true);
    const { neu, meldung } = await ladeKurse(false);
    setLaeuft(false);
    setFehler(meldung);
    if (meldung === null) {
      setErfolg(neu ? "Die Wechselkurse sind geladen." : "Es gibt keine neueren Wechselkurse.");
    }
    await lies();
    lade();
  }

  const probleme = fehler ?? sendefehler ?? ladefehler;
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten" />
      {probleme && <Meldung art="danger">{probleme}</Meldung>}
      {erfolg && <Meldung art="success">{erfolg}</Meldung>}
      {stand === null || konten === null ? (
        !probleme && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          <section className="kern-stack" aria-labelledby="ezb-kurse">
            <h2 className="kern-heading-medium" id="ezb-kurse">
              Wechselkurse der EZB
            </h2>
            <p className="kern-body">
              Mit ihnen rechnet das Programm Beträge in fremder Währung in Euro um: einen Kontostand
              zum letzten Kurs, einen Umsatz zum Kurs seines Tages. Stand: {geladenBis(stand)}.
            </p>
            {!fremd ? (
              <p className="kern-body">
                Geladen werden sie erst, wenn du ein Konto in fremder Währung hast.
              </p>
            ) : stand.zugestimmt ? (
              <div className="fm-aktionen">
                <Knopf art="secondary" gesperrt={laeuft} onClick={() => void ladeJetzt()}>
                  {laeuft ? "Wechselkurse werden geladen …" : "Wechselkurse laden"}
                </Knopf>
              </div>
            ) : (
              <Wechselkurshinweis adresse={stand.adresse} zugestimmt={() => void ladeJetzt()} />
            )}
            {stand.zugestimmt && (
              <Rueckfrage
                text="Zustimmung zurücknehmen"
                frage="Das Programm lädt dann keine Wechselkurse mehr, auch nicht für dein Depot. Die vorhandenen gelten weiter."
                ja="Ja, zurücknehmen"
                tue={() => sende(api.DELETE("/api/wechselkurse/zustimmung"))}
              />
            )}
          </section>
          <EigeneKurse
            stand={stand}
            konten={konten}
            setStand={(neu) => {
              setStand(neu);
              lade();
            }}
          />
        </>
      )}
    </article>
  );
}
