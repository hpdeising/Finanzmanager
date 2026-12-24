// SPDX-License-Identifier: AGPL-3.0-or-later
// Kategorien und Regeln (Fachkonzept E-68). Regeln schlagen vor; auf vorhandene Umsätze wirken sie
// erst, wenn die Person es will, und nur auf Umsätze ohne Kategorie.
import { Plus } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Haken, Knopf, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { Kontenkopf } from "./Kontenkopf";
import { NICHT_LESBAR, paare, RICHTUNG, SUCHFELD, type Kategorie, type Richtung } from "./texte";
import { useKategorien } from "./useKategorien";

type Regel = Schemas["RegelAusgabe"];
const NAME_LAENGE = 200;

function KategorieFormular({
  kategorie,
  fertig,
}: {
  kategorie: Kategorie | null;
  fertig: () => void;
}) {
  const [name, setName] = useState(kategorie?.name ?? "");
  const [richtung, setRichtung] = useState<Richtung>("ausgabe");
  const [ausgeblendet, setAusgeblendet] = useState(kategorie?.ausgeblendet ?? false);
  const [fehler, setFehler] = useState<string | null>(null);
  const abschluss = (error: unknown) => (error ? setFehler(fehlertext(error)) : fertig());

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = kategorie
      ? await api.PUT("/api/konten/kategorien/{kategorie_id}", {
          params: { path: { kategorie_id: kategorie.id } },
          body: { name, ausgeblendet },
        })
      : await api.POST("/api/konten/kategorien", { body: { name, richtung } });
    abschluss(error);
  }
  async function loesche(id: string) {
    const { error } = await api.DELETE("/api/konten/kategorien/{kategorie_id}", {
      params: { path: { kategorie_id: id } },
    });
    abschluss(error);
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Kategorie">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld id="kn-name" label="Name" wert={name} setWert={setName} maxLength={NAME_LAENGE} />
      {kategorie ? (
        <Haken
          id="kn-aus"
          label="Nicht mehr zur Auswahl anbieten"
          wert={ausgeblendet}
          setWert={setAusgeblendet}
        />
      ) : (
        <Auswahl
          id="kn-richtung"
          label="Für"
          hinweis="Lässt sich später nicht ändern."
          werte={paare(RICHTUNG)}
          wert={richtung}
          setWert={setRichtung}
        />
      )}
      <Absenden>Speichern</Absenden>
      {kategorie &&
        (kategorie.benutzt ? (
          <p className="fm-klein fm-leise">
            Diese Kategorie steht an Umsätzen und lässt sich deshalb nicht löschen.
          </p>
        ) : (
          <Rueckfrage
            text="Kategorie löschen"
            frage="Ihre Regeln und Budgets werden mit gelöscht."
            ja="Ja, löschen"
            tue={() => loesche(kategorie.id)}
          />
        ))}
    </form>
  );
}

function RegelFormular({
  regel,
  kategorien,
  fertig,
}: {
  regel: Regel | null;
  kategorien: Kategorie[];
  fertig: () => void;
}) {
  const [suchtext, setSuchtext] = useState(regel?.suchtext ?? "");
  const [suchtIn, setSuchtIn] = useState<Schemas["Suchfeld"]>(regel?.sucht_in ?? "beides");
  const [kategorie, setKategorie] = useState(regel?.kategorie_id ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (kategorie === "") {
      setFehler("Wähle eine Kategorie.");
      return;
    }
    const body = { kategorie_id: kategorie, suchtext, sucht_in: suchtIn };
    const { error } = regel
      ? await api.PUT("/api/konten/regeln/{regel_id}", {
          params: { path: { regel_id: regel.id } },
          body,
        })
      : await api.POST("/api/konten/regeln", { body });
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Regel">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="r-feld"
        label="Suchen in"
        werte={paare(SUCHFELD)}
        wert={suchtIn}
        setWert={setSuchtIn}
      />
      <Textfeld
        id="r-text"
        label="Enthält"
        hinweis="Groß- und Kleinschreibung ist egal."
        wert={suchtext}
        setWert={setSuchtext}
        maxLength={NAME_LAENGE}
      />
      <Auswahl
        id="r-kategorie"
        label="Kategorie"
        leer="Bitte wählen"
        werte={kategorien
          .filter((k) => !k.ausgeblendet || k.id === regel?.kategorie_id)
          .map((k) => [k.id, `${k.name ?? NICHT_LESBAR} (${RICHTUNG[k.richtung]})`] as const)}
        wert={kategorie}
        setWert={setKategorie}
      />
      <Absenden>Speichern</Absenden>
    </form>
  );
}

function Regeln({ kategorien }: { kategorien: Kategorie[] }) {
  const [regeln, setRegeln] = useState<Regel[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [meldung, setMeldung] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/konten/regeln").then(({ data, error }) => {
      if (data) setRegeln(data);
      else setFehler(fehlertext(error));
    });
  }, []);
  useEffect(lade, [lade]);

  function danach(error: unknown) {
    setFehler(error ? fehlertext(error) : null);
    lade();
  }
  async function wendeAn(regel_id: string | null) {
    const { data, error } = await api.POST("/api/konten/regeln/anwendung", { body: { regel_id } });
    setMeldung(
      data
        ? data.zugeordnet === 1
          ? "1 Umsatz hat jetzt eine Kategorie."
          : `${data.zugeordnet} Umsätze haben jetzt eine Kategorie.`
        : null,
    );
    danach(error);
  }
  async function verschiebe(nummer: number, um: -1 | 1) {
    const ids = (regeln ?? []).map((r) => r.id);
    [ids[nummer], ids[nummer + um]] = [ids[nummer + um]!, ids[nummer]!];
    danach((await api.PUT("/api/konten/regeln/reihenfolge", { body: { regel_ids: ids } })).error);
  }
  async function loesche(id: string) {
    const { error } = await api.DELETE("/api/konten/regeln/{regel_id}", {
      params: { path: { regel_id: id } },
    });
    danach(error);
  }
  const treffer = (regeln ?? []).some((r) => r.treffer > 0);

  return (
    <section aria-labelledby="regeln" className="kern-stack">
      <h2 className="kern-heading-medium" id="regeln">
        Regeln
      </h2>
      <p className="kern-body">
        Eine Regel schlägt für passende Umsätze eine Kategorie vor. Es gilt die erste, die passt.
        Umsätze mit Kategorie bleiben, wie sie sind.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {meldung && <Meldung art="success">{meldung}</Meldung>}
      <div className="fm-aktionsleiste">
        <Dialogknopf text="Regel anlegen" Symbol={Plus}>
          {(schliessen) => (
            <RegelFormular
              regel={null}
              kategorien={kategorien}
              fertig={() => {
                schliessen();
                lade();
              }}
            />
          )}
        </Dialogknopf>
        {treffer && (
          <Knopf art="secondary" onClick={() => void wendeAn(null)}>
            Alle Regeln anwenden
          </Knopf>
        )}
      </div>
      {regeln !== null && regeln.length === 0 && <p className="kern-body">Noch keine Regel.</p>}
      {regeln !== null && regeln.length > 0 && (
        <ol className="fm-eintraege">
          {regeln.map((r, i) => {
            const text = `${SUCHFELD[r.sucht_in]} enthält „${r.suchtext ?? NICHT_LESBAR}“`;
            return (
              <li className="fm-stapel-eng" key={r.id}>
                <p className="fm-umbruch">
                  {text} →{" "}
                  <span className="fm-fett">
                    {kategorien.find((k) => k.id === r.kategorie_id)?.name ?? NICHT_LESBAR}
                  </span>
                </p>
                <div className="fm-aktionen" role="group" aria-label={text}>
                  {r.treffer > 0 && (
                    <Knopf art="secondary" onClick={() => void wendeAn(r.id)}>
                      {r.treffer === 1
                        ? "Auf 1 Umsatz anwenden"
                        : `Auf ${r.treffer} Umsätze anwenden`}
                    </Knopf>
                  )}
                  <Dialogknopf text="Ändern" titel="Regel ändern" klein>
                    {(schliessen) => (
                      <RegelFormular
                        regel={r}
                        kategorien={kategorien}
                        fertig={() => {
                          schliessen();
                          lade();
                        }}
                      />
                    )}
                  </Dialogknopf>
                  {i > 0 && <Knopf onClick={() => void verschiebe(i, -1)}>Nach oben</Knopf>}
                  {i < regeln.length - 1 && (
                    <Knopf onClick={() => void verschiebe(i, 1)}>Nach unten</Knopf>
                  )}
                  <Knopf onClick={() => void loesche(r.id)}>Löschen</Knopf>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export function Kategorien() {
  const { kategorien, fehler, lade } = useKategorien();
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten/kategorien" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {kategorien === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : kategorien.length === 0 ? (
        <p className="kern-body">
          Kategorien entstehen mit dem ersten Konto.{" "}
          <a className="kern-link" href="#/konten">
            Lege zuerst ein Konto an.
          </a>
        </p>
      ) : (
        <>
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Kategorie anlegen" Symbol={Plus} haupt>
              {(schliessen) => (
                <KategorieFormular
                  kategorie={null}
                  fertig={() => {
                    schliessen();
                    lade();
                  }}
                />
              )}
            </Dialogknopf>
          </div>
          <Regeln kategorien={kategorien} />
          {paare(RICHTUNG).map(([richtung, titel]) => (
            <section key={richtung} aria-labelledby={`kat-${richtung}`}>
              <h2 className="kern-heading-medium" id={`kat-${richtung}`}>
                {titel}
              </h2>
              <ul className="fm-eintraege fm-eintraege--eng">
                {kategorien
                  .filter((k) => k.richtung === richtung)
                  .map((k) => (
                    <li className="fm-umsatz" key={k.id}>
                      <span className={`fm-umbruch${k.ausgeblendet ? " fm-leise" : ""}`}>
                        {k.name ?? NICHT_LESBAR}
                        {k.ausgeblendet && " (ausgeblendet)"}
                      </span>
                      <Dialogknopf text="Ändern" titel={k.name ?? "Kategorie ändern"} klein>
                        {(schliessen) => (
                          <KategorieFormular
                            kategorie={k}
                            fertig={() => {
                              schliessen();
                              lade();
                            }}
                          />
                        )}
                      </Dialogknopf>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </>
      )}
    </article>
  );
}
