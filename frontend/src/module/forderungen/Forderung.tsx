// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine eigene Forderung (Fachkonzept E-70): Überblick mit offenem Betrag zum Stichtag,
// Bestandteilen und Verlauf; Rechenweg mit Verjährung; Titel, Dokumente und Wiedervorlagen;
// Schreiben. Gerechnet wird im Backend.
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Mehrzeilig, Textfeld } from "../../kern/formular";
import { formatiereBetrag, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import {
  BestandteilFormular,
  EreignisFormular,
  LAENGE,
  oderNichts,
  VorgabenFelder,
  ZahlungFormular,
} from "./formulare";
import { KopfDerForderung, type Reiter } from "./Kopf";
import { Rechenweg } from "./Rechenweg";
import { Schreiben } from "./Schreiben";
import { useSenden } from "../../kern/senden";
import {
  BESTANDTEILART,
  ereignisangaben,
  ereignisname,
  NICHT_LESBAR,
  teilname,
  zinsregeltext,
  ZUSTAND,
  type Bestandteil,
  type Ereignis,
  type Forderung as Daten,
} from "./texte";
import { Unterlagen } from "./Unterlagen";

const BASIS = "/api/forderungen/forderungen/{forderung_id}";

function ForderungFormular({
  daten,
  schuldner,
  fertig,
}: {
  daten: Daten;
  schuldner: Schemas["SchuldnerAusgabe"][];
  fertig: () => void;
}) {
  const [wer, setWer] = useState(daten.schuldner.id);
  const [bezeichnung, setBezeichnung] = useState(daten.bezeichnung ?? "");
  const [rechtsgrund, setRechtsgrund] = useState(daten.rechtsgrund ?? "");
  const [notiz, setNotiz] = useState(daten.notiz ?? "");
  const [vorgaben, setVorgaben] = useState(daten.vorgaben);
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        void sende(
          api.PUT(BASIS, {
            params: { path: { forderung_id: daten.id } },
            body: {
              schuldner_id: wer,
              bezeichnung,
              rechtsgrund: oderNichts(rechtsgrund),
              notiz: oderNichts(notiz),
              vorgaben,
            },
          }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {daten.nicht_lesbar && (
        <Meldung art="warning">
          Ein Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn durch das, was
          im Feld steht.
        </Meldung>
      )}
      <Textfeld
        id="f-bezeichnung"
        label="Wofür?"
        wert={bezeichnung}
        setWert={setBezeichnung}
        maxLength={LAENGE.name}
      />
      <Auswahl
        id="f-schuldner"
        label="Schuldner"
        werte={schuldner.map((s) => [s.id, s.name ?? NICHT_LESBAR] as const)}
        wert={wer}
        setWert={setWer}
      />
      <Textfeld
        id="f-rechtsgrund"
        label="Grund der Forderung"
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

function Teil({
  daten,
  teil,
  bearbeitbar,
  tue,
  neuLaden,
}: {
  daten: Daten;
  teil: Bestandteil;
  bearbeitbar: boolean;
  tue: Tue;
  neuLaden: () => void;
}) {
  const storniert = teil.storniert_am !== null;
  const art = BESTANDTEILART[teil.art as keyof typeof BESTANDTEILART];
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <span className="fm-fett fm-umbruch">
          {teil.nicht_lesbar ? NICHT_LESBAR : teilname(teil)}
        </span>
        <span className="fm-fett fm-betrag">{formatiereBetrag(teil.betrag)}</span>
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {[
          !teilname(teil).includes(art) && art,
          teil.entstanden_am && `Entstanden am ${formatiereDatum(teil.entstanden_am)}`,
          teil.faellig_am && `Fällig am ${formatiereDatum(teil.faellig_am)}`,
          teil.kenntnis_am && `Davon erfahren am ${formatiereDatum(teil.kenntnis_am)}`,
          ...teil.zinsregeln.map(zinsregeltext),
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {storniert ? (
        <p>
          <span className="fm-etikett">Storniert am {formatiereDatum(teil.storniert_am)}</span>
        </p>
      ) : (
        bearbeitbar && (
          <div className="fm-aktionen">
            <Dialogknopf text="Teil ändern" klein>
              {(schliessen) => (
                <BestandteilFormular
                  forderungId={daten.id}
                  teil={teil}
                  fertig={() => {
                    schliessen();
                    neuLaden();
                  }}
                />
              )}
            </Dialogknopf>
            <Rueckfrage
              text="Teil stornieren"
              frage={`„${teil.kennung}“ gilt danach als nie entstanden. Das lässt sich nicht zurücknehmen.`}
              ja="Ja, stornieren"
              tue={() =>
                tue(
                  api.POST(`${BASIS}/bestandteile/{bestandteil_id}/storno`, {
                    params: { path: { forderung_id: daten.id, bestandteil_id: teil.id } },
                  }),
                )
              }
            />
          </div>
        )
      )}
    </li>
  );
}

function Verlaufszeile({
  daten,
  ereignis,
  bearbeitbar,
  tue,
}: {
  daten: Daten;
  ereignis: Ereignis;
  bearbeitbar: boolean;
  tue: Tue;
}) {
  const zahlung = ereignis.typ === "zahlung";
  const angaben = ereignisangaben(ereignis, daten.titel);
  const pfad = { forderung_id: daten.id };
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <span className="fm-fett">{ereignisname(ereignis.typ)}</span>
        {zahlung && ereignis.betrag && (
          <span className="fm-fett fm-betrag">{formatiereBetrag(ereignis.betrag)}</span>
        )}
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {[formatiereDatum(ereignis.datum), angaben].filter(Boolean).join(" · ")}
      </p>
      {ereignis.storniert ? (
        <p>
          <span className="fm-etikett">Storniert</span>
        </p>
      ) : (
        bearbeitbar && (
          <div className="fm-aktionen">
            {zahlung ? (
              <Rueckfrage
                text="Zahlung stornieren"
                frage="Nur, wenn es diese Zahlung nie gab. Sie gilt danach als nie geschehen, und das lässt sich nicht zurücknehmen. Eine Zahlung, die eingegangen und später zurückgegangen ist, kann das Programm noch nicht abbilden."
                ja="Ja, stornieren"
                tue={() =>
                  tue(
                    api.POST(`${BASIS}/zahlungen/{zahlung_id}/storno`, {
                      params: { path: { ...pfad, zahlung_id: ereignis.id } },
                    }),
                  )
                }
              />
            ) : (
              <Rueckfrage
                text="Eintrag löschen"
                frage="Der Eintrag ist danach weg, und die Rechnung ändert sich entsprechend."
                ja="Ja, löschen"
                tue={() =>
                  tue(
                    api.DELETE(`${BASIS}/ereignisse/{ereignis_id}`, {
                      params: { path: { ...pfad, ereignis_id: ereignis.id } },
                    }),
                  )
                }
              />
            )}
          </div>
        )
      )}
    </li>
  );
}

export type Tue = (anfrage: Promise<{ error?: unknown }>) => Promise<void>;

function Ueberblick({ daten, tue, neuLaden }: { daten: Daten; tue: Tue; neuLaden: () => void }) {
  const [schuldner, setSchuldner] = useState<Schemas["SchuldnerAusgabe"][]>([daten.schuldner]);
  useEffect(() => {
    void api.GET("/api/forderungen/schuldner").then(({ data }) => data && setSchuldner(data));
  }, []);
  const bearbeitbar = daten.irrtuemlich_am === null;
  const b = daten.berechnung;
  const mitSchluss = (schliessen: () => void) => () => {
    schliessen();
    neuLaden();
  };
  return (
    <>
      <section aria-labelledby="f-stand" className="kern-stack">
        <h2 className="kern-heading-medium" id="f-stand">
          Offen am {formatiereDatum(daten.stichtag)}
        </h2>
        <p className="fm-kennzahl">{b ? formatiereBetrag(b.offen) : ZUSTAND[daten.zustand]}</p>
        {b && (
          <p className="kern-body">
            Hauptforderung {formatiereBetrag(b.hauptforderung)}, Zinsen {formatiereBetrag(b.zinsen)}
            , Kosten {formatiereBetrag(b.kosten)}.
            {!istNull(b.ueberzahlung) && ` Zu viel gezahlt: ${formatiereBetrag(b.ueberzahlung)}.`}
            {daten.laufende_rate &&
              ` Vereinbart sind ${formatiereBetrag(daten.laufende_rate)} im Monat.`}
          </p>
        )}
        <p className="fm-klein fm-leise fm-umbruch">
          {[
            `Schuldner: ${daten.schuldner.name ?? NICHT_LESBAR}`,
            daten.rechtsgrund && `Grund: ${daten.rechtsgrund}`,
            ZUSTAND[daten.zustand],
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {daten.notiz && <p className="kern-body fm-umbruch">{daten.notiz}</p>}
        {bearbeitbar && (
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Zahlung erfassen" haupt>
              {(schliessen) => (
                <ZahlungFormular forderungId={daten.id} fertig={mitSchluss(schliessen)} />
              )}
            </Dialogknopf>
            <Dialogknopf text="Ereignis erfassen">
              {(schliessen) => <EreignisFormular daten={daten} fertig={mitSchluss(schliessen)} />}
            </Dialogknopf>
            <Dialogknopf text="Forderung ändern">
              {(schliessen) => (
                <ForderungFormular
                  daten={daten}
                  schuldner={schuldner}
                  fertig={mitSchluss(schliessen)}
                />
              )}
            </Dialogknopf>
          </div>
        )}
      </section>

      <section aria-labelledby="f-teile" className="kern-stack">
        <h2 className="kern-heading-medium" id="f-teile">
          Woraus sie besteht
        </h2>
        <ul className="fm-eintraege">
          {daten.bestandteile.map((teil) => (
            <Teil
              key={teil.id}
              daten={daten}
              teil={teil}
              bearbeitbar={bearbeitbar}
              tue={tue}
              neuLaden={neuLaden}
            />
          ))}
        </ul>
        {bearbeitbar && (
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Teil hinzufügen">
              {(schliessen) => (
                <BestandteilFormular
                  forderungId={daten.id}
                  teil={null}
                  fertig={mitSchluss(schliessen)}
                />
              )}
            </Dialogknopf>
          </div>
        )}
      </section>

      <section aria-labelledby="f-verlauf" className="kern-stack">
        <h2 className="kern-heading-medium" id="f-verlauf">
          Zahlungen und Ereignisse
        </h2>
        {daten.ereignisse.length === 0 ? (
          <p className="kern-body">Noch nichts erfasst.</p>
        ) : (
          <ul className="fm-eintraege">
            {[...daten.ereignisse].reverse().map((e) => (
              <Verlaufszeile
                key={e.id}
                daten={daten}
                ereignis={e}
                bearbeitbar={bearbeitbar}
                tue={tue}
              />
            ))}
          </ul>
        )}
      </section>

      {bearbeitbar && (
        <section aria-labelledby="f-irrtum" className="kern-stack">
          <h2 className="kern-heading-medium" id="f-irrtum">
            Irrtümlich angelegt?
          </h2>
          <p className="kern-body">
            Nur für eine Forderung, die es nie gab. Ist sie bezahlt oder verzichtest du darauf,
            erfasse stattdessen die Zahlung oder den Verzicht.
          </p>
          <div>
            <Rueckfrage
              text="Als irrtümlich schließen"
              frage="Das Programm storniert alles, was dazu gebucht ist. Das lässt sich nicht zurücknehmen."
              ja="Ja, schließen"
              tue={() =>
                tue(
                  api.POST(`${BASIS}/irrtuemlich`, {
                    params: { path: { forderung_id: daten.id } },
                  }),
                )
              }
            />
          </div>
        </section>
      )}
    </>
  );
}

export function Forderung({ id, reiter }: { id: string; reiter: Reiter }) {
  const [stichtag, setStichtag] = useState(heute());
  const [daten, setDaten] = useState<Daten | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(async () => {
    const { data, error } = await api.GET(BASIS, {
      params: { path: { forderung_id: id }, query: { stichtag } },
    });
    if (data) {
      setDaten(data);
      setFehler(null);
    } else {
      setFehler(fehlertext(error));
    }
  }, [id, stichtag]);
  useEffect(() => void lade(), [lade]);

  const tue: Tue = async (anfrage) => {
    const { error } = await anfrage;
    await lade();
    if (error) setFehler(fehlertext(error));
  };
  const neuLaden = () => void lade();

  return (
    <article className="kern-stack fm-reiterinhalt">
      {daten && <KopfDerForderung daten={daten} aktiv={reiter} />}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {daten === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          {daten.irrtuemlich_am && (
            <Meldung art="info">
              Am {formatiereDatum(daten.irrtuemlich_am)} als irrtümlich angelegt geschlossen.
            </Meldung>
          )}
          {daten.hinweise.map((h) => (
            <Meldung key={h} art="warning">
              {h}
            </Meldung>
          ))}
          {(reiter === "ueberblick" || reiter === "rechenweg") && daten.irrtuemlich_am === null && (
            <Textfeld
              id="f-stichtag"
              label="Gerechnet zum"
              type="date"
              wert={stichtag}
              setWert={(tag) => tag && setStichtag(tag)}
            />
          )}
          {reiter === "ueberblick" && <Ueberblick daten={daten} tue={tue} neuLaden={neuLaden} />}
          {reiter === "rechenweg" && <Rechenweg daten={daten} />}
          {reiter === "unterlagen" && <Unterlagen daten={daten} tue={tue} neuLaden={neuLaden} />}
          {reiter === "schreiben" && <Schreiben daten={daten} abgelegt={neuLaden} />}
        </>
      )}
    </article>
  );
}
