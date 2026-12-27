// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontoauszug in ein eigenes Konto einlesen (Fachkonzept Kap. 8, E-68, E-76): Zuerst zeigt die
// Vorschau, was sich ändert, dann werden alle Zeilen Umsätze. Die Datei wird nicht aufbewahrt.
// Mögliche Dubletten zählen erst nach einer Entscheidung, und der Schlusssaldo der Datei steht neben
// dem berechneten Stand. Passt die Währung der Datei nicht, führt der Weg zu einem passenden Konto
// (E-77).
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Knopf } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { FORMAT } from "../../kern/import/texte";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { inWaehrung } from "../../kern/waehrungen";
import {
  antwortFehlt,
  Importvorschau,
  OHNE_WAHL,
  type Vorschau,
  type Wahl,
} from "./Importvorschau";
import { Kontenkopf } from "./Kontenkopf";
import { KontoFormular } from "./KontoFormular";
import { beschreibbar, kontoname, paare, type Konto } from "./texte";
import { useKonten } from "./useKonten";

type Import = Schemas["KontoimportAusgabe"];

const umsaetze = (anzahl: number) => (anzahl === 1 ? "1 Umsatz" : `${anzahl} Umsätze`);

const zumAuszug = (id: string) => `#/konten/auszug/${id}`;

/** Wohin mit einer Datei in einer anderen Währung: zu einem Konto, das schon da ist, oder neu. */
function PassendesKonto({ waehrung, konten }: { waehrung: string; konten: Konto[] }) {
  const passende = beschreibbar(konten).filter((k) => k.waehrung === waehrung);
  return (
    <div className="kern-stack" role="group" aria-label={`Konto in ${waehrung}`}>
      {passende.length > 0 && (
        <ul className="kern-list">
          {passende.map((k) => (
            <li key={k.id}>
              <a className="kern-link" href={zumAuszug(k.id)}>
                In „{kontoname(k)}“ einlesen
              </a>
            </li>
          ))}
        </ul>
      )}
      <div className="fm-aktionen">
        <Dialogknopf text={`Konto in ${inWaehrung(waehrung)} anlegen`}>
          {(schliessen) => (
            <KontoFormular
              konto={null}
              vorgabe={waehrung}
              fertig={(id) => {
                schliessen();
                window.location.hash = zumAuszug(id);
              }}
            />
          )}
        </Dialogknopf>
      </div>
      <p className="fm-klein fm-leise">
        Dort wählst du die Datei noch einmal; hier wurde nichts gespeichert.
      </p>
    </div>
  );
}

function Saldo({ i, waehrung }: { i: Import; waehrung: string }) {
  if (i.schlusssaldo === null) {
    return <p className="fm-klein fm-leise">Die Datei nennt keinen Schlusssaldo.</p>;
  }
  const laut = `Schlusssaldo der Datei am ${formatiereDatum(i.schlusssaldo_am)}: ${formatiereBetrag(i.schlusssaldo, waehrung)}.`;
  if (i.berechnet === null) return <p className="fm-klein">{laut}</p>;
  return i.berechnet === i.schlusssaldo ? (
    <p className="fm-klein">{laut} Der berechnete Stand stimmt damit überein.</p>
  ) : (
    <Meldung art="warning">
      {laut} Berechnet sind {formatiereBetrag(i.berechnet, waehrung)}. Prüfe den angegebenen
      Kontostand, mögliche Dubletten und ob ein Auszug dazwischen fehlt.
    </Meldung>
  );
}

function Importzeile({
  i,
  konto,
  geaendert,
}: {
  i: Import;
  konto: Konto;
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const stand = [
    `${i.gebucht} gebucht`,
    i.moegliche_dubletten > 0 && `${i.moegliche_dubletten} vielleicht doppelt`,
    i.storniert > 0 && `${i.storniert} storniert`,
  ].filter(Boolean);
  async function nimmZurueck() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/storno", {
      params: { path: { import_id: i.id } },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function bestaetige() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/dubletten", {
      params: { path: { import_id: i.id } },
      body: { anzahl: i.aus_frueherem_import },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function uebernimmStand() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/stand", {
      params: { path: { import_id: i.id } },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  const alle = i.aus_frueherem_import;
  const weichtAb = i.schlusssaldo !== null && i.berechnet !== i.schlusssaldo;
  return (
    <li className="fm-stapel-eng">
      <p className="fm-fett">
        {umsaetze(i.zeilen)} vom {formatiereDatum(i.von)} bis {formatiereDatum(i.bis)}
      </p>
      <p className="fm-klein fm-leise">
        Eingelesen am {formatiereZeitpunkt(i.angelegt_am)} · {stand.join(" · ")}
      </p>
      <Saldo i={i} waehrung={konto.waehrung} />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {weichtAb && i.storniert < i.zeilen && (
        <Rueckfrage
          text="Stand aus der Datei übernehmen"
          frage={`Der Kontostand vom ${formatiereDatum(i.schlusssaldo_am)} ist dann ${formatiereBetrag(i.schlusssaldo ?? "", konto.waehrung)}. Der Anfangsbestand und alle Tagesstände werden daraus neu berechnet.`}
          ja="Ja, übernehmen"
          tue={uebernimmStand}
        />
      )}
      {alle > 0 && (
        <Rueckfrage
          text={alle === 1 ? "Als doppelt bestätigen" : `Alle ${alle} als doppelt bestätigen`}
          frage={
            alle === 1
              ? "Ein Umsatz steht schon in einem früheren Auszug und zählt dann nicht noch einmal. Bei den Umsätzen kannst du das zurücknehmen."
              : `${alle} Umsätze stehen schon in einem früheren Auszug und zählen dann nicht noch einmal. Bei den Umsätzen kannst du jede Entscheidung zurücknehmen.`
          }
          ja="Ja, doppelt"
          tue={bestaetige}
        />
      )}
      {i.moegliche_dubletten > alle && (
        <p className="fm-klein">
          {i.moegliche_dubletten - alle === 1
            ? "Über einen Umsatz"
            : `Über ${i.moegliche_dubletten - alle} Umsätze`}{" "}
          entscheidest du{" "}
          <a className="kern-link" href={`#/konten/umsaetze/${konto.id}`}>
            einzeln
          </a>
          .
        </p>
      )}
      {i.storniert < i.zeilen && (
        <Rueckfrage
          text="Import zurücknehmen"
          frage="Alle Umsätze dieses Imports werden storniert. Danach kannst du die Datei neu einlesen."
          ja="Ja, zurücknehmen"
          tue={nimmZurueck}
        />
      )}
    </li>
  );
}

export function Kontoauszug({ kontoId }: { kontoId: string }) {
  const { konten, fehler: ladefehler, lade: ladeKonten } = useKonten();
  const [importe, setImporte] = useState<Import[] | null>(null);
  const [profile, setProfile] = useState<Schemas["CsvProfilAusgabe"][]>([]);
  const [datei, setDatei] = useState<File | null>(null);
  const [format, setFormat] = useState<Schemas["Format"]>("camt053");
  const [profilId, setProfilId] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [vorschau, setVorschau] = useState<Vorschau | null>(null);
  const [wahl, setWahl] = useState<Wahl>(OHNE_WAHL);
  /** Währung der Datei, wenn sie nicht zum Konto passt. */
  const [andere, setAndere] = useState<string | null>(null);
  const [fertig, setFertig] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const konto = konten?.find((k) => k.id === kontoId && k.eigen);

  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/konten/bankkonten/{konto_id}/importe", {
      params: { path: { konto_id: kontoId } },
    });
    if (data) setImporte(data);
    else setFehler(fehlertext(error));
  }, [kontoId]);
  useEffect(() => {
    void lade();
    void api.GET("/api/import/csv-profile").then(({ data }) => setProfile(data ?? []));
  }, [lade]);

  const anfrage = (neu: Wahl) => ({
    params: {
      path: { konto_id: kontoId },
      query: {
        dateiformat: format,
        ...(format === "csv" ? { profil_id: profilId } : {}),
        ...(neu.enthalten ? { im_stand_enthalten: neu.enthalten === "ja" } : {}),
        ...(neu.standUebernehmen ? { stand_uebernehmen: true } : {}),
      },
    },
    // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
    body: datei as unknown as string,
    bodySerializer: (inhalt: string) => inhalt as unknown as Blob,
    headers: { "Content-Type": "application/octet-stream" },
  });

  /** Vorschau holen; schlägt es fehl, bleiben Vorschau und Wahl, wie sie waren. */
  async function zeige(neu: Wahl) {
    setFehler(null);
    setAndere(null);
    setLaeuft(true);
    const { data, error } = await api.POST(
      "/api/konten/bankkonten/{konto_id}/importe/vorschau",
      anfrage(neu),
    );
    setLaeuft(false);
    if (error) {
      setFehler(fehlertext(error));
      const waehrungen = "waehrungen" in error ? error.waehrungen : [];
      return setAndere(waehrungen.length === 1 ? waehrungen[0]! : null);
    }
    setVorschau(data);
    setWahl(neu);
  }

  async function pruefen(ereignis: FormEvent) {
    ereignis.preventDefault();
    setFertig(false);
    if (datei === null) return setFehler("Wähle eine Datei.");
    if (format === "csv" && profilId === "") return setFehler("Wähle ein CSV-Profil.");
    await zeige(OHNE_WAHL);
  }

  function zurueck() {
    setVorschau(null);
    setWahl(OHNE_WAHL);
    setDatei(null);
    setFehler(null);
  }

  async function einlesen(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (vorschau && antwortFehlt(vorschau)) {
      return setFehler("Beantworte zuerst die Frage zum angegebenen Kontostand.");
    }
    setFehler(null);
    setLaeuft(true);
    const { error } = await api.POST(
      "/api/konten/bankkonten/{konto_id}/importe",
      anfrage(wahl),
    );
    setLaeuft(false);
    if (error) return setFehler(fehlertext(error));
    zurueck();
    setFertig(true);
    ladeKonten();
    await lade();
  }

  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten" />
      <h2 className="kern-heading-medium">
        Kontoauszug einlesen{konto && `: ${kontoname(konto)}`}
      </h2>
      <p className="kern-body">
        Alle Umsätze der Datei kommen in dieses Konto, auch ältere als die bisherigen. Die Datei
        selbst wird nicht aufbewahrt.
      </p>
      {(fehler ?? ladefehler) && <Meldung art="danger">{fehler ?? ladefehler}</Meldung>}
      {andere && konto && <PassendesKonto waehrung={andere} konten={konten ?? []} />}
      {konten !== null && !konto && (
        <Meldung art="danger">Dieses Konto gibt es nicht, oder es gehört dir nicht.</Meldung>
      )}
      {fertig && (
        <Meldung art="success">
          Der Auszug ist eingelesen.{" "}
          <a className="kern-link" href={`#/konten/umsaetze/${kontoId}`}>
            Umsätze ansehen
          </a>
        </Meldung>
      )}
      {konto && vorschau && (
        <form
          className="kern-stack"
          onSubmit={(e) => void einlesen(e)}
          aria-labelledby="vorschau"
          noValidate
        >
          <h3 className="kern-heading-small" id="vorschau">
            Vorschau
          </h3>
          <p className="kern-body">Noch ist nichts gespeichert. So ist es nach dem Einlesen:</p>
          <Importvorschau
            vorschau={vorschau}
            konto={konto}
            wahl={wahl}
            setWahl={(neu) => void zeige(neu)}
          />
          <Absenden laeuft={laeuft}>Einlesen</Absenden>
          <div className="fm-aktionen">
            <Knopf onClick={zurueck}>Andere Datei wählen</Knopf>
          </div>
        </form>
      )}
      {konto && !vorschau && (
        <form className="fm-formular" onSubmit={(e) => void pruefen(e)} aria-label="Datei wählen">
          <div className="kern-form-input fm-feld-datei">
            <label className="kern-label" htmlFor="a-datei">
              Datei
            </label>
            <input
              id="a-datei"
              type="file"
              className="kern-form-input__input"
              accept=".xml,.csv,.txt"
              onChange={(e) => setDatei(e.target.files?.[0] ?? null)}
            />
          </div>
          <Auswahl
            id="a-format"
            label="Format"
            werte={paare(FORMAT)}
            wert={format}
            setWert={setFormat}
          />
          {format === "csv" && (
            <Auswahl
              id="a-profil"
              label="CSV-Profil"
              leer="Bitte wählen"
              werte={profile.map((p) => [p.id, p.name] as const)}
              wert={profilId}
              setWert={setProfilId}
            />
          )}
          <Absenden laeuft={laeuft}>Weiter zur Vorschau</Absenden>
        </form>
      )}
      {konto && !vorschau && format === "csv" && (
        <p className="kern-body">
          Ein CSV-Profil sagt, welche Spalte was enthält. Du legst es auf der Seite{" "}
          <a className="kern-link" href="#/importe">
            Import
          </a>{" "}
          an.
        </p>
      )}
      {importe !== null && konto && (
        <section aria-labelledby="importe">
          <h3 className="kern-heading-small" id="importe">
            Bisher eingelesen
          </h3>
          {importe.length === 0 ? (
            <p className="kern-body">Noch kein Auszug in diesem Konto.</p>
          ) : (
            <ul className="fm-eintraege">
              {importe.map((i) => (
                <Importzeile
                  key={i.id}
                  i={i}
                  konto={konto}
                  geaendert={() => {
                    ladeKonten();
                    void lade();
                  }}
                />
              ))}
            </ul>
          )}
        </section>
      )}
    </article>
  );
}
