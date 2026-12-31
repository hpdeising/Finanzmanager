// SPDX-License-Identifier: AGPL-3.0-or-later
// Töpfe eines Kontos (Fachkonzept Kap. 5.10, E-78): aus vorhandenen Umsätzen vorschlagen, von Hand
// anlegen und bekannte Stände angeben. Die Summe bleibt dabei immer der Kontostand der Bank.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Haken, Textfeld } from "../../kern/formular";
import { formatiereBetrag, offenerRest } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import {
  kontoname,
  kontostand,
  NICHT_ZUGEORDNET,
  toepfeVon,
  umsatzzahl,
  type Konto,
} from "./texte";
import { Standformular, Topfhinweis, type Angaben } from "./Topfstaende";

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

type Verteilung = Schemas["VerteilungAusgabe"];

function Verteilen({
  konto,
  toepfe,
  verteilung: v,
  ueberschrift = true,
  fertig,
}: {
  konto: Konto;
  toepfe: Konto[];
  verteilung: Verteilung;
  ueberschrift?: boolean;
  fertig: () => void;
}) {
  const offene = toepfe.filter((t) => v.toepfe.some((o) => o.topf_id === t.id));
  const andere = toepfe.filter((t) => !offene.includes(t));
  if (offene.length === 0) return null;
  if (v.tag === null) {
    return (
      <>
        {ueberschrift && <h3 className="fm-titel-klein">Stände angeben</h3>}
        <p className="kern-body">
          Gib zuerst den Kontostand an, unter „Konto ändern“. Dann kannst du ihn auf die Töpfe
          verteilen.
        </p>
      </>
    );
  }
  async function sende(neu: Angaben): Promise<string | null> {
    const { error } = await api.PUT("/api/konten/bankkonten/{konto_id}/verteilung", {
      params: { path: { konto_id: konto.id } },
      body: { toepfe: neu.map((a) => ({ topf_id: a.topf, stand: a.stand })) },
    });
    if (error) return fehlertext(error);
    fertig();
    return null;
  }
  return (
    <Standformular
      id="tv"
      felder={offene.map((t) => ({
        id: t.id,
        name: kontoname(t),
        stand: t.stand,
        unklar: t.stand_unklar,
        // Was seine Umsätze allein ergeben: Ohne Angabe beginnt ein Topf bei null.
        ohneAngabe: v.toepfe.some((o) => o.topf_id === t.id && o.angegeben)
          ? offenerRest(t.stand, [t.anfangsbestand])
          : null,
      }))}
      gesamt={
        offenerRest(
          kontostand(konto),
          andere.map((t) => t.stand),
        ) ?? konto.stand
      }
      waehrung={konto.waehrung}
      einleitung={
        <>
          Wie viel lag in jedem Topf nach dem letzten Umsatz vom {formatiereDatum(v.tag)}? Der Rest
          bleibt „{NICHT_ZUGEORDNET}“.
        </>
      }
      knopf="Stände speichern"
      ueberschrift={ueberschrift}
      sende={sende}
    />
  );
}

/** Nur das Formular „Stände angeben“, für den Hinweis über unvollständigen Töpfen. */
export function Topfverteilung({
  konto,
  konten,
  fertig,
}: {
  konto: Konto;
  konten: Konto[];
  fertig: () => void;
}) {
  const [verteilung, setVerteilung] = useState<Verteilung | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const kontoId = konto.id;
  useEffect(() => {
    void api
      .GET("/api/konten/bankkonten/{konto_id}/verteilung", {
        params: { path: { konto_id: kontoId } },
      })
      .then(({ data, error }) => {
        if (data) setVerteilung(data);
        else setFehler(fehlertext(error));
      });
  }, [kontoId]);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (verteilung === null) return <p className="kern-body">Lädt …</p>;
  return (
    <Verteilen
      konto={konto}
      toepfe={toepfeVon(konten, konto.id)}
      verteilung={verteilung}
      ueberschrift={false}
      fertig={fertig}
    />
  );
}

/** Hinweis über den Töpfen eines Kontos mit dem Knopf zum Formular. Haben alle Töpfe eine Angabe,
 * führt ein Link zu den Umsätzen des Kontos selbst; das sind die ohne Topf. */
export function HinweisZuToepfen({
  konto,
  konten,
  geaendert,
  mitNamen = false,
}: {
  konto: Konto;
  konten: Konto[];
  geaendert: () => void;
  /** Wo das Konto nicht darüber steht. */
  mitNamen?: boolean;
}) {
  const toepfe = toepfeVon(konten, konto.id).filter((t) => t.geschlossen_am === null);
  return (
    <Topfhinweis
      toepfe={toepfe}
      name={mitNamen ? kontoname(konto) : null}
      rest={konto.stand}
      waehrung={konto.waehrung}
      standBekannt={konto.bekannter_stand !== null}
      aenderbar={konto.eigen && konto.geschlossen_am === null}
    >
      <Dialogknopf
        text={`Stände angeben: ${kontoname(konto)}`}
        titel="Stände angeben"
        kurz="Stände angeben"
      >
        {(schliessen) => (
          <Topfverteilung
            konto={konto}
            konten={konten}
            fertig={() => {
              schliessen();
              geaendert();
            }}
          />
        )}
      </Dialogknopf>
      {!toepfe.some((t) => t.stand_unklar) && (
        <a className="kern-link fm-linkziel" href={`#/konten/umsaetze/${konto.id}`}>
          Nicht zugeordnete Umsätze ansehen
          <span className="kern-sr-only"> in {kontoname(konto)}</span>
        </a>
      )}
    </Topfhinweis>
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
  const [verteilung, setVerteilung] = useState<Verteilung | null>(null);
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
