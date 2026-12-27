// SPDX-License-Identifier: AGPL-3.0-or-later
// Titel, Wiedervorlagen und Dokumente einer eigenen Forderung (Fachkonzept E-70).
import { useState } from "react";

import { bieteAn } from "../../kern/Anschrift";
import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { DATEINAME_KOPF, kodiereDateiname } from "../../kern/dateiname";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Knopf, Mehrzeilig, paare, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import type { Tue } from "./Forderung";
import { LAENGE, Landwahl, oderNichts } from "./formulare";
import { useSenden } from "../../kern/senden";
import { NICHT_LESBAR, TITELART, titelname, type Forderung, type Titel } from "./texte";

const BASIS = "/api/forderungen/forderungen/{forderung_id}";
type Wiedervorlage = Schemas["ForderungswiedervorlageAusgabe"];
type Dokument = Schemas["ForderungsdokumentAusgabe"];

function Unlesbar() {
  return (
    <Meldung art="warning">
      Ein Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn durch das, was im
      Feld steht.
    </Meldung>
  );
}

function TitelFormular({
  id,
  titel,
  fertig,
}: {
  id: string;
  titel: Titel | null;
  fertig: () => void;
}) {
  const [art, setArt] = useState<Schemas["Forderungstitelart"]>(
    titel?.art ?? "vollstreckungsbescheid",
  );
  const [stelle, setStelle] = useState(titel?.stelle ?? "");
  const [zeichen, setZeichen] = useState(titel?.aktenzeichen ?? "");
  const [land, setLand] = useState(titel?.land ?? "");
  const [erlassen, setErlassen] = useState(titel?.erlassen_am ?? "");
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const body = {
          art,
          stelle: oderNichts(stelle),
          aktenzeichen: oderNichts(zeichen),
          land: oderNichts(land),
          erlassen_am: oderNichts(erlassen),
        };
        void sende(
          titel
            ? api.PUT(`${BASIS}/titel/{titel_id}`, {
                params: { path: { forderung_id: id, titel_id: titel.id } },
                body,
              })
            : api.POST(`${BASIS}/titel`, { params: { path: { forderung_id: id } }, body }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {titel?.nicht_lesbar && <Unlesbar />}
      <Auswahl id="ft-art" label="Art" werte={paare(TITELART)} wert={art} setWert={setArt} />
      <Textfeld
        id="ft-stelle"
        label="Gericht oder Stelle"
        optional
        wert={stelle}
        setWert={setStelle}
        maxLength={LAENGE.name}
      />
      <Textfeld
        id="ft-zeichen"
        label="Aktenzeichen"
        optional
        wert={zeichen}
        setWert={setZeichen}
        maxLength={LAENGE.name}
      />
      <Landwahl id="ft-land" label="Bundesland" wert={land} setWert={setLand} />
      <Textfeld
        id="ft-erlassen"
        label="Datum des Titels"
        optional
        type="date"
        bisHeute
        wert={erlassen}
        setWert={setErlassen}
      />
      <p className="kern-body fm-klein fm-leise">
        Für die Verjährung zählen Zustellung und Rechtskraft. Erfasse sie im Überblick als Ereignis.
      </p>
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function WiedervorlageFormular({
  id,
  eintrag,
  fertig,
}: {
  id: string;
  eintrag: Wiedervorlage | null;
  fertig: () => void;
}) {
  const [betreff, setBetreff] = useState(eintrag?.betreff ?? "");
  const [tag, setTag] = useState(eintrag?.faellig_am ?? "");
  const [notiz, setNotiz] = useState(eintrag?.notiz ?? "");
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const body = {
          betreff,
          faellig_am: tag,
          notiz: oderNichts(notiz),
          erledigt_am: eintrag?.erledigt_am ?? null,
        };
        void sende(
          eintrag
            ? api.PUT(`${BASIS}/wiedervorlagen/{wiedervorlage_id}`, {
                params: { path: { forderung_id: id, wiedervorlage_id: eintrag.id } },
                body,
              })
            : api.POST(`${BASIS}/wiedervorlagen`, {
                params: { path: { forderung_id: id } },
                body,
              }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {eintrag?.nicht_lesbar && <Unlesbar />}
      <Textfeld
        id="fw-betreff"
        label="Woran erinnern?"
        wert={betreff}
        setWert={setBetreff}
        maxLength={LAENGE.name}
      />
      <Textfeld id="fw-tag" label="Am" type="date" wert={tag} setWert={setTag} />
      <Mehrzeilig
        id="fw-notiz"
        label="Notiz"
        optional
        wert={notiz}
        setWert={setNotiz}
        maxLength={LAENGE.notiz}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function DokumentFormular({
  id,
  dokument,
  fertig,
}: {
  id: string;
  dokument: Dokument;
  fertig: () => void;
}) {
  const [bezeichnung, setBezeichnung] = useState(dokument.bezeichnung ?? "");
  const [datum, setDatum] = useState(dokument.datum_schreiben ?? "");
  const [versendet, setVersendet] = useState(dokument.versendet_am ?? "");
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        void sende(
          api.PUT(`${BASIS}/dokumente/{dokument_id}/schriftstueck`, {
            params: { path: { forderung_id: id, dokument_id: dokument.id } },
            body: {
              bezeichnung: oderNichts(bezeichnung),
              datum_schreiben: oderNichts(datum),
              versendet_am: oderNichts(versendet),
            },
          }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {dokument.nicht_lesbar && <Unlesbar />}
      <Textfeld
        id="fd-bezeichnung"
        label="Bezeichnung"
        optional
        wert={bezeichnung}
        setWert={setBezeichnung}
        maxLength={LAENGE.name}
      />
      <Textfeld
        id="fd-datum"
        label="Datum des Schreibens"
        optional
        type="date"
        wert={datum}
        setWert={setDatum}
      />
      <Textfeld
        id="fd-versendet"
        label="Versendet am"
        optional
        type="date"
        bisHeute
        wert={versendet}
        setWert={setVersendet}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

function Hochladen({ id, fertig }: { id: string; fertig: () => void }) {
  const [datei, setDatei] = useState<File | null>(null);
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!datei) return;
        // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
        void sende(
          api.POST(`${BASIS}/dokumente`, {
            params: {
              path: { forderung_id: id },
              header: { [DATEINAME_KOPF]: kodiereDateiname(datei.name) },
            },
            body: datei as unknown as string,
            bodySerializer: (inhalt: string) => inhalt as unknown as Blob,
            headers: { "Content-Type": "application/octet-stream" },
          }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="fd-datei">
          Datei
        </label>
        <div className="kern-hint" id="fd-datei-hinweis">
          PDF, JPEG oder PNG bis 20 MiB. Sie wird verschlüsselt abgelegt.
        </div>
        <input
          id="fd-datei"
          type="file"
          className="kern-form-input__input"
          accept=".pdf,.jpg,.jpeg,.png"
          required
          aria-describedby="fd-datei-hinweis"
          onChange={(e) => setDatei(e.target.files?.[0] ?? null)}
        />
      </div>
      <Absenden laeuft={laeuft}>Hinzufügen</Absenden>
    </form>
  );
}

export function Unterlagen({
  daten,
  tue,
  neuLaden,
}: {
  daten: Forderung;
  tue: Tue;
  neuLaden: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const id = daten.id;
  const pfad = { forderung_id: id };
  const danach = (schliessen: () => void) => () => {
    schliessen();
    neuLaden();
  };

  async function ladeHerunter(d: Dokument) {
    const { data, error } = await api.GET(`${BASIS}/dokumente/{dokument_id}/inhalt`, {
      params: { path: { ...pfad, dokument_id: d.id } },
      parseAs: "blob",
    });
    if (data instanceof Blob) {
      setFehler(null);
      bieteAn(data, d.dateiname);
    } else {
      setFehler(fehlertext(error));
    }
  }

  const erledige = (w: Wiedervorlage) =>
    tue(
      api.PUT(`${BASIS}/wiedervorlagen/{wiedervorlage_id}`, {
        params: { path: { ...pfad, wiedervorlage_id: w.id } },
        body: {
          betreff: w.betreff ?? "",
          faellig_am: w.faellig_am,
          notiz: w.notiz,
          erledigt_am: w.erledigt_am ? null : heute(),
        },
      }),
    );

  return (
    <>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <section aria-labelledby="u-wiedervorlagen" className="kern-stack">
        <h2 className="kern-heading-medium" id="u-wiedervorlagen">
          Wiedervorlagen
        </h2>
        {daten.wiedervorlagen.length === 0 && (
          <p className="kern-body">Trage ein, woran dich das Programm wann erinnern soll.</p>
        )}
        <ul className="fm-eintraege">
          {daten.wiedervorlagen.map((w) => (
            <li key={w.id} className="fm-stapel-eng">
              <span className="fm-fett fm-umbruch">{w.betreff ?? NICHT_LESBAR}</span>
              <p className="fm-klein fm-leise fm-umbruch">
                {[
                  formatiereDatum(w.faellig_am),
                  w.erledigt_am && `Erledigt am ${formatiereDatum(w.erledigt_am)}`,
                  w.notiz,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {!w.erledigt_am && w.faellig_am <= heute() && (
                <p>
                  <span className="fm-etikett fm-etikett--frist">
                    {w.faellig_am < heute() ? "Überfällig" : "Heute"}
                  </span>
                </p>
              )}
              <div className="fm-aktionen">
                {!w.nicht_lesbar && (
                  <Knopf onClick={() => void erledige(w)}>
                    {w.erledigt_am ? "Wieder öffnen" : "Erledigt"}
                  </Knopf>
                )}
                <Dialogknopf text="Wiedervorlage ändern" klein>
                  {(schliessen) => (
                    <WiedervorlageFormular id={id} eintrag={w} fertig={danach(schliessen)} />
                  )}
                </Dialogknopf>
                <Rueckfrage
                  text="Wiedervorlage löschen"
                  frage="Die Wiedervorlage ist danach weg."
                  ja="Ja, löschen"
                  tue={() =>
                    tue(
                      api.DELETE(`${BASIS}/wiedervorlagen/{wiedervorlage_id}`, {
                        params: { path: { ...pfad, wiedervorlage_id: w.id } },
                      }),
                    )
                  }
                />
              </div>
            </li>
          ))}
        </ul>
        <div className="fm-aktionsleiste">
          <Dialogknopf text="Wiedervorlage anlegen">
            {(schliessen) => (
              <WiedervorlageFormular id={id} eintrag={null} fertig={danach(schliessen)} />
            )}
          </Dialogknopf>
        </div>
      </section>

      <section aria-labelledby="u-titel" className="kern-stack">
        <h2 className="kern-heading-medium" id="u-titel">
          Titel
        </h2>
        {daten.titel.length === 0 && (
          <p className="kern-body">
            Hast du etwa ein Urteil oder einen Vollstreckungsbescheid, trage den Titel hier ein.
          </p>
        )}
        <ul className="fm-eintraege">
          {daten.titel.map((t) => (
            <li key={t.id} className="fm-stapel-eng">
              <span className="fm-fett fm-umbruch">{titelname(t)}</span>
              <p className="fm-klein fm-leise">
                {[
                  t.erlassen_am && `Vom ${formatiereDatum(t.erlassen_am)}`,
                  t.nicht_lesbar && NICHT_LESBAR,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <div className="fm-aktionen">
                <Dialogknopf text="Titel ändern" klein>
                  {(schliessen) => <TitelFormular id={id} titel={t} fertig={danach(schliessen)} />}
                </Dialogknopf>
                <Rueckfrage
                  text="Titel löschen"
                  frage="Der Titel ist danach weg. Verweist ein Ereignis auf ihn, geht das nicht."
                  ja="Ja, löschen"
                  tue={() =>
                    tue(
                      api.DELETE(`${BASIS}/titel/{titel_id}`, {
                        params: { path: { ...pfad, titel_id: t.id } },
                      }),
                    )
                  }
                />
              </div>
            </li>
          ))}
        </ul>
        <div className="fm-aktionsleiste">
          <Dialogknopf text="Titel eintragen">
            {(schliessen) => <TitelFormular id={id} titel={null} fertig={danach(schliessen)} />}
          </Dialogknopf>
        </div>
      </section>

      <section aria-labelledby="u-dokumente" className="kern-stack">
        <h2 className="kern-heading-medium" id="u-dokumente">
          Dokumente
        </h2>
        {daten.dokumente.length === 0 && (
          <p className="kern-body">Lege hier Vertrag, Belege und Schreiben ab.</p>
        )}
        <ul className="fm-eintraege">
          {daten.dokumente.map((d) => (
            <li key={d.id} className="fm-stapel-eng">
              <span className="fm-fett fm-umbruch">{d.bezeichnung ?? d.dateiname}</span>
              <p className="fm-klein fm-leise fm-umbruch">
                {[
                  d.bezeichnung && d.dateiname,
                  d.datum_schreiben && `Vom ${formatiereDatum(d.datum_schreiben)}`,
                  d.versendet_am && `Versendet am ${formatiereDatum(d.versendet_am)}`,
                  d.entwurf && "Entwurf",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <div className="fm-aktionen">
                <Knopf onClick={() => void ladeHerunter(d)}>
                  Herunterladen
                  <span className="kern-sr-only">: {d.bezeichnung ?? d.dateiname}</span>
                </Knopf>
                <Dialogknopf text="Angaben ändern" klein>
                  {(schliessen) => (
                    <DokumentFormular id={id} dokument={d} fertig={danach(schliessen)} />
                  )}
                </Dialogknopf>
                <Rueckfrage
                  text="Dokument löschen"
                  frage="Das Dokument ist danach weg; ältere Sicherungen enthalten es noch."
                  ja="Ja, löschen"
                  tue={() =>
                    tue(
                      api.DELETE(`${BASIS}/dokumente/{dokument_id}`, {
                        params: { path: { ...pfad, dokument_id: d.id } },
                      }),
                    )
                  }
                />
              </div>
            </li>
          ))}
        </ul>
        <div className="fm-aktionsleiste">
          <Dialogknopf text="Dokument hinzufügen">
            {(schliessen) => <Hochladen id={id} fertig={danach(schliessen)} />}
          </Dialogknopf>
        </div>
      </section>
    </>
  );
}
