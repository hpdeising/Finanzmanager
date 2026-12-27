// SPDX-License-Identifier: AGPL-3.0-or-later
// Liste der eigenen Forderungen mit offenem Betrag von heute (Fachkonzept E-70). Eine Forderung
// sieht nur, wer sie anlegt.
import { HandCoins } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Mehrzeilig, Textfeld } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import {
  alsBestandteil,
  alsSchuldner,
  BestandteilFelder,
  LAENGE,
  LEERER_SCHULDNER,
  LEERER_TEIL,
  oderNichts,
  SchuldnerFelder,
  VORGABEN,
  VorgabenFelder,
} from "./formulare";
import { Forderungskopf } from "./Kopf";
import { useSenden } from "../../kern/senden";
import { NICHT_LESBAR, ZUSTAND } from "./texte";

type Kurz = Schemas["ForderungKurz"];
type Schuldner = Schemas["SchuldnerAusgabe"];
const NEU = "neu";

/** Eine neue Forderung absenden und danach ihre Seite öffnen. */
function useAnlegen() {
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function legeAn(body: Schemas["ForderungEingabe"]) {
    setLaeuft(true);
    const { data, error } = await api.POST("/api/forderungen/forderungen", { body });
    setLaeuft(false);
    if (data) window.location.hash = `#/forderungen/${data.id}`;
    else setFehler(fehlertext(error));
  }
  return { fehler, setFehler, laeuft, legeAn };
}

const gleicherName = (a: string, b: string) =>
  a.trim().toLocaleLowerCase("de") === b.trim().toLocaleLowerCase("de");

/**
 * Kurzer Weg für privat verliehenes Geld: Name, Betrag, Tag (Fachkonzept Kap. 10). Alles
 * Weitere, etwa Zinsen oder ein Ratenplan, kommt bei Bedarf auf der Seite der Forderung dazu.
 */
function GeldVerliehen({ schuldner }: { schuldner: Schuldner[] }) {
  const [name, setName] = useState("");
  const [betrag, setBetrag] = useState("");
  const [tag, setTag] = useState(heute());
  const [zurueck, setZurueck] = useState("");
  const { fehler, setFehler, laeuft, legeAn } = useAnlegen();
  const bekannt = schuldner.find((s) => s.name !== null && gleicherName(s.name, name));
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const teil = alsBestandteil({ ...LEERER_TEIL, betrag, entstanden: tag, faellig: zurueck });
    if (typeof teil === "string") return setFehler(teil);
    void legeAn({
      ...(bekannt
        ? { schuldner_id: bekannt.id }
        : { schuldner: alsSchuldner({ ...LEERER_SCHULDNER, name }) }),
      bezeichnung: `Verliehen am ${formatiereDatum(tag)}`,
      vorgaben: VORGABEN,
      bestandteile: [teil],
    });
  }
  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld
        id="g-name"
        label="An wen?"
        hinweis={
          bekannt ? `${bekannt.name} steht schon unter „Schuldner“ und wird verwendet.` : undefined
        }
        wert={name}
        setWert={setName}
        maxLength={LAENGE.name}
      />
      <Textfeld id="g-betrag" label="Betrag in Euro" betrag wert={betrag} setWert={setBetrag} />
      <Textfeld
        id="g-tag"
        label="Verliehen am"
        type="date"
        bisHeute
        wert={tag}
        setWert={setTag}
      />
      <Textfeld
        id="g-zurueck"
        label="Zurück bis"
        hinweis="Der vereinbarte Tag. Ohne ihn berechnet das Programm keine Verjährung."
        optional
        type="date"
        wert={zurueck}
        setWert={setZurueck}
      />
      <p className="fm-klein">
        Zinsen, Raten und die Anschrift kannst du danach ergänzen, wenn du sie brauchst.
      </p>
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function NeueForderung({ schuldner }: { schuldner: Schuldner[] }) {
  const [wer, setWer] = useState(schuldner[0]?.id ?? NEU);
  const [person, setPerson] = useState(LEERER_SCHULDNER);
  const [bezeichnung, setBezeichnung] = useState("");
  const [rechtsgrund, setRechtsgrund] = useState("");
  const [notiz, setNotiz] = useState("");
  const [teil, setTeil] = useState(LEERER_TEIL);
  const [vorgaben, setVorgaben] = useState(VORGABEN);
  const { fehler, setFehler, laeuft, legeAn } = useAnlegen();

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const bestandteil = alsBestandteil(teil);
    if (typeof bestandteil === "string") {
      setFehler(bestandteil);
      return;
    }
    void legeAn({
      ...(wer === NEU ? { schuldner: alsSchuldner(person) } : { schuldner_id: wer }),
      bezeichnung,
      rechtsgrund: oderNichts(rechtsgrund),
      notiz: oderNichts(notiz),
      vorgaben,
      bestandteile: [bestandteil],
    });
  }

  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld
        id="f-bezeichnung"
        label="Wofür?"
        hinweis="Kurz, etwa „Darlehen Fahrrad“. Steht als Betreff in den Schreiben."
        wert={bezeichnung}
        setWert={setBezeichnung}
        maxLength={LAENGE.name}
      />
      {schuldner.length > 0 && (
        <Auswahl
          id="f-schuldner"
          label="Wer schuldet dir das Geld?"
          werte={[
            ...schuldner.map((s) => [s.id, s.name ?? NICHT_LESBAR] as const),
            [NEU, "Jemand anderes"] as const,
          ]}
          wert={wer}
          setWert={setWer}
        />
      )}
      {wer === NEU && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Schuldner</legend>
          <div className="kern-fieldset__body kern-stack">
            <SchuldnerFelder wert={person} setWert={setPerson} />
          </div>
        </fieldset>
      )}
      <BestandteilFelder wert={teil} setWert={setTeil} />
      <Textfeld
        id="f-rechtsgrund"
        label="Grund der Forderung"
        hinweis="Etwa Darlehen, Kauf oder Miete."
        optional
        wert={rechtsgrund}
        setWert={setRechtsgrund}
        maxLength={LAENGE.name}
      />
      <Mehrzeilig
        id="f-notiz"
        label="Notiz"
        optional
        wert={notiz}
        setWert={setNotiz}
        maxLength={LAENGE.notiz}
      />
      <VorgabenFelder wert={vorgaben} setWert={setVorgaben} />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function Zeile({ f }: { f: Kurz }) {
  const wiedervorlage = f.naechste_wiedervorlage;
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <a className="kern-link fm-fett fm-umbruch" href={`#/forderungen/${f.id}`}>
          {f.bezeichnung ?? NICHT_LESBAR}
        </a>
        <span className="fm-fett fm-betrag">
          {f.offen === null ? "Nicht berechnet" : formatiereBetrag(f.offen)}
        </span>
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {[
          f.schuldner_name ?? NICHT_LESBAR,
          f.zustand !== "offen" && f.zustand !== "nicht_berechnet" && ZUSTAND[f.zustand],
          f.verjaehrt_ab && `Verjährung frühestens nach dem ${formatiereDatum(f.verjaehrt_ab)}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {wiedervorlage && (
        <ul className="fm-etiketten" aria-label={`Hinweise zu ${f.bezeichnung ?? NICHT_LESBAR}`}>
          <li>
            <span className={`fm-etikett${wiedervorlage <= heute() ? " fm-etikett--frist" : ""}`}>
              Wiedervorlage am {formatiereDatum(wiedervorlage)}
            </span>
          </li>
        </ul>
      )}
    </li>
  );
}

function Liste({ titel, id, eintraege }: { titel: string; id: string; eintraege: Kurz[] }) {
  if (eintraege.length === 0) return null;
  return (
    <section aria-labelledby={id}>
      <h2 className="kern-heading-medium" id={id}>
        {titel}
      </h2>
      <ul className="fm-eintraege">
        {eintraege.map((f) => (
          <Zeile key={f.id} f={f} />
        ))}
      </ul>
    </section>
  );
}

export function Forderungen() {
  const [liste, setListe] = useState<Kurz[] | null>(null);
  const [schuldner, setSchuldner] = useState<Schuldner[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void Promise.all([
      api.GET("/api/forderungen/forderungen"),
      api.GET("/api/forderungen/schuldner"),
    ]).then(([forderungen, personen]) => {
      if (forderungen.data && personen.data) {
        setListe(forderungen.data);
        setSchuldner(personen.data);
      } else {
        setFehler(fehlertext(forderungen.error ?? personen.error));
      }
    });
  }, []);
  const offen = (f: Kurz) => f.zustand === "offen" || f.zustand === "nicht_berechnet";
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Forderungskopf aktiv="#/forderungen" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {liste === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          <p className="kern-body">
            {liste.length === 0
              ? "Noch keine Forderung. Lege zuerst an, wer dir Geld schuldet, wie viel und seit wann."
              : "Geld, das andere dir schulden, mit Zinsen und Zahlungen bis heute. Nur du siehst es."}
          </p>
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Forderung anlegen" Symbol={HandCoins} haupt>
              {() => <NeueForderung schuldner={schuldner} />}
            </Dialogknopf>
            <Dialogknopf text="Geld verliehen">
              {() => <GeldVerliehen schuldner={schuldner} />}
            </Dialogknopf>
          </div>
          <Liste titel="Offen" id="f-offen" eintraege={liste.filter(offen)} />
          <Liste titel="Erledigt" id="f-erledigt" eintraege={liste.filter((f) => !offen(f))} />
        </>
      )}
    </article>
  );
}

// --- Schuldner ---------------------------------------------------------------------------------

function SchuldnerFormular({
  schuldner,
  fertig,
}: {
  schuldner: Schuldner | null;
  fertig: () => void;
}) {
  const [felder, setFelder] = useState({
    name: schuldner?.name ?? "",
    anschrift: schuldner?.anschrift ?? "",
    kontakt: schuldner?.kontakt ?? "",
    notiz: schuldner?.notiz ?? "",
  });
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const body = alsSchuldner(felder);
        void sende(
          schuldner
            ? api.PUT("/api/forderungen/schuldner/{schuldner_id}", {
                params: { path: { schuldner_id: schuldner.id } },
                body,
              })
            : api.POST("/api/forderungen/schuldner", { body }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {schuldner?.nicht_lesbar && (
        <Meldung art="warning">
          Ein Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn durch das, was
          im Feld steht.
        </Meldung>
      )}
      <SchuldnerFelder wert={felder} setWert={setFelder} />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

export function Schuldnerliste() {
  const [liste, setListe] = useState<Schuldner[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/forderungen/schuldner").then(({ data, error }) => {
      if (data) {
        setListe(data);
        setFehler(null);
      } else {
        setFehler(fehlertext(error));
      }
    });
  }, []);
  useEffect(lade, [lade]);
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Forderungskopf aktiv="#/forderungen/schuldner" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {liste === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          <p className="kern-body">
            {liste.length === 0
              ? "Noch kein Schuldner. Du kannst ihn hier anlegen oder gleich mit der ersten Forderung."
              : "Die Anschrift steht in den Schreiben als Empfänger."}
          </p>
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Schuldner anlegen" haupt>
              {(schliessen) => (
                <SchuldnerFormular
                  schuldner={null}
                  fertig={() => {
                    schliessen();
                    lade();
                  }}
                />
              )}
            </Dialogknopf>
          </div>
          {liste.length > 0 && (
            <section aria-label="Schuldner">
              <ul className="fm-eintraege">
                {liste.map((s) => (
                  <li key={s.id} className="fm-stapel-eng">
                    <span className="fm-fett fm-umbruch">{s.name ?? NICHT_LESBAR}</span>
                    <p className="fm-klein fm-leise fm-umbruch">
                      {[s.anschrift?.split("\n").join(", "), s.kontakt, s.notiz]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                    <div className="fm-aktionen">
                      <Dialogknopf text="Schuldner ändern" klein>
                        {(schliessen) => (
                          <SchuldnerFormular
                            schuldner={s}
                            fertig={() => {
                              schliessen();
                              lade();
                            }}
                          />
                        )}
                      </Dialogknopf>
                      <Rueckfrage
                        text="Schuldner löschen"
                        frage="Name, Anschrift und Notiz sind danach weg. Das geht nur, solange es keine Forderung dazu gibt."
                        ja="Ja, löschen"
                        tue={async () => {
                          const { error } = await api.DELETE(
                            "/api/forderungen/schuldner/{schuldner_id}",
                            { params: { path: { schuldner_id: s.id } } },
                          );
                          if (error) setFehler(fehlertext(error));
                          else lade();
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </article>
  );
}
