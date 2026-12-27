// SPDX-License-Identifier: AGPL-3.0-or-later
// Töpfe eines Kontos (Fachkonzept Kap. 5.10, E-78): aus vorhandenen Umsätzen vorschlagen, von Hand
// anlegen und bekannte Stände angeben. Die Summe bleibt dabei immer der Kontostand der Bank.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Absenden, Haken, Textfeld } from "../../kern/formular";
import { betragMitVorzeichen, betragZurEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { inWaehrung } from "../../kern/waehrungen";
import { kontoname, NICHT_ZUGEORDNET, toepfeVon, umsatzzahl, type Konto } from "./texte";

type Vorschlag = Schemas["TopfaufteilungAusgabe"];

function Aufteilen({
  konto,
  vorschlag: v,
  fertig,
}: {
  konto: Konto;
  vorschlag: Vorschlag;
  fertig: () => void;
}) {
  const [namen, setNamen] = useState(() => v.toepfe.map((t) => t.name));
  const [ohne, setOhne] = useState<ReadonlySet<number>>(new Set());
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (ohne.size === v.toepfe.length) return setFehler("Wähle mindestens einen Topf.");
    setLaeuft(true);
    const { error } = await api.POST("/api/konten/bankkonten/{konto_id}/aufteilung", {
      params: { path: { konto_id: konto.id } },
      body: {
        toepfe: v.toepfe.map((t, i) => ({
          vorschlag: t.name,
          name: ohne.has(i) ? null : namen[i]!.trim(),
        })),
      },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  const betrag = (text: string) => formatiereBetrag(text, konto.waehrung);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void absenden(e)}
      aria-label="In Töpfe aufteilen"
    >
      <h3 className="fm-titel-klein">Aus deinen Umsätzen</h3>
      <p className="kern-body">
        Die Umsätze dieses Kontos nennen {v.toepfe.length === 1 ? "einen Topf" : "diese Töpfe"}. Sie
        werden im alten Konto storniert und im Topf neu gebucht. Die Summe bleibt gleich.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {v.toepfe.map((t, i) => (
        <div className="fm-stapel-eng" key={t.name}>
          <Haken
            id={`ta-${i}`}
            label={`${t.name}: ${umsatzzahl(t.umsaetze)}, zusammen ${betrag(t.betrag)}`}
            wert={!ohne.has(i)}
            setWert={(ja) =>
              setOhne((alt) => {
                const neu = new Set(alt);
                if (ja) neu.delete(i);
                else neu.add(i);
                return neu;
              })
            }
          />
          {!ohne.has(i) && t.topf_id === null && (
            <Textfeld
              id={`ta-${i}-name`}
              label={`Name für „${t.name}“`}
              wert={namen[i]!}
              setWert={(name) => setNamen((alt) => alt.map((n, j) => (i === j ? name : n)))}
              maxLength={200}
            />
          )}
        </div>
      ))}
      {v.toepfe.length > 1 && (
        <p className="fm-klein fm-leise">Gleiche Namen ergeben einen gemeinsamen Topf.</p>
      )}
      {v.offen > 0 && (
        <p className="fm-klein">
          {umsatzzahl(v.offen)} ({betrag(v.betrag_offen)}) {v.offen === 1 ? "passt" : "passen"} zu
          keinem Topf eindeutig und {v.offen === 1 ? "bleibt" : "bleiben"} „{NICHT_ZUGEORDNET}“. Du
          kannst sie bei den Umsätzen verschieben.
        </p>
      )}
      <Absenden laeuft={laeuft}>In Töpfe aufteilen</Absenden>
    </form>
  );
}

function Verteilen({
  konto,
  toepfe,
  verteilung: v,
  fertig,
}: {
  konto: Konto;
  toepfe: Konto[];
  verteilung: Schemas["VerteilungAusgabe"];
  fertig: () => void;
}) {
  const offene = toepfe.filter((t) => v.toepfe.some((o) => o.topf_id === t.id));
  const anfang = (t: Konto) => betragZurEingabe(t.stand, t.waehrung);
  const [staende, setStaende] = useState<Record<string, string>>(() =>
    Object.fromEntries(offene.map((t) => [t.id, anfang(t)])),
  );
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const neu = [];
    for (const t of offene) {
      const eingabe = staende[t.id]!;
      const schon = v.toepfe.find((o) => o.topf_id === t.id)!.angegeben;
      if (eingabe.trim() === "") {
        if (schon) neu.push({ topf_id: t.id, stand: null });
        continue;
      }
      if (eingabe === anfang(t)) continue; // nicht angefasst
      const stand = betragMitVorzeichen(eingabe);
      if (stand === null) return setFehler(`Der Stand von „${kontoname(t)}“ ist ungültig.`);
      neu.push({ topf_id: t.id, stand });
    }
    if (neu.length === 0) return setFehler("Ändere mindestens einen Stand.");
    setLaeuft(true);
    const { error } = await api.PUT("/api/konten/bankkonten/{konto_id}/verteilung", {
      params: { path: { konto_id: konto.id } },
      body: { toepfe: neu },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  if (offene.length === 0) return null;
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Stände angeben">
      <h3 className="fm-titel-klein">Stände angeben</h3>
      {v.tag === null ? (
        <p className="kern-body">
          Gib zuerst den Kontostand an, unter „Konto ändern“. Dann kannst du ihn auf die Töpfe
          verteilen.
        </p>
      ) : (
        <>
          <p className="kern-body">
            Wie viel lag in jedem Topf nach dem letzten Umsatz vom {formatiereDatum(v.tag)}? Der Rest
            bleibt „{NICHT_ZUGEORDNET}“, zurzeit {formatiereBetrag(konto.stand, konto.waehrung)}.
          </p>
          {fehler && <Meldung art="danger">{fehler}</Meldung>}
          {offene.map((t) => (
            <Textfeld
              key={t.id}
              id={`tv-${t.id}`}
              label={`${kontoname(t)} in ${inWaehrung(t.waehrung)}`}
              betrag
              optional
              wert={staende[t.id]!}
              setWert={(wert) => setStaende((alt) => ({ ...alt, [t.id]: wert }))}
            />
          ))}
          <p className="fm-klein fm-leise">
            Leer heißt: Der Topf enthält nur, was seine Umsätze ergeben.
          </p>
          <Absenden laeuft={laeuft}>Stände speichern</Absenden>
        </>
      )}
    </form>
  );
}

function Anlegen({ konto, fertig }: { konto: Konto; fertig: () => void }) {
  const [name, setName] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setLaeuft(true);
    const { error } = await api.POST("/api/konten/bankkonten", {
      body: {
        art: konto.art,
        waehrung: konto.waehrung,
        name: name.trim(),
        hauptkonto_id: konto.id,
        topf: true,
        sichtbar: konto.sichtbar,
      },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Topf anlegen">
      <h3 className="fm-titel-klein">Topf anlegen</h3>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld id="tn-name" label="Name" wert={name} setWert={setName} maxLength={200} />
      <Absenden laeuft={laeuft}>Topf anlegen</Absenden>
    </form>
  );
}

export function Toepfe({
  konto,
  konten,
  fertig,
}: {
  konto: Konto;
  konten: Konto[];
  fertig: () => void;
}) {
  const [vorschlag, setVorschlag] = useState<Vorschlag | null>(null);
  const [verteilung, setVerteilung] = useState<Schemas["VerteilungAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const kontoId = konto.id;
  const lade = useCallback(async () => {
    const pfad = { params: { path: { konto_id: kontoId } } };
    const [a, b] = await Promise.all([
      api.GET("/api/konten/bankkonten/{konto_id}/aufteilung", pfad),
      api.GET("/api/konten/bankkonten/{konto_id}/verteilung", pfad),
    ]);
    const abgelehnt = a.error ?? b.error;
    if (abgelehnt) setFehler(fehlertext(abgelehnt));
    setVorschlag(a.data ?? null);
    setVerteilung(b.data ?? null);
  }, [kontoId]);
  useEffect(() => void lade(), [lade]);
  return (
    <div className="kern-stack">
      <p className="kern-body">
        In einem Topf liegt Geld, das die Bank im Stand von „{kontoname(konto)}“ mitzählt, etwa ein
        Sparziel, ein Pocket oder ein Space.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {vorschlag === null || verteilung === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          {vorschlag.toepfe.length > 0 && (
            <Aufteilen konto={konto} vorschlag={vorschlag} fertig={fertig} />
          )}
          <Verteilen
            konto={konto}
            toepfe={toepfeVon(konten, konto.id)}
            verteilung={verteilung}
            fertig={fertig}
          />
          <Anlegen konto={konto} fertig={fertig} />
        </>
      )}
    </div>
  );
}
