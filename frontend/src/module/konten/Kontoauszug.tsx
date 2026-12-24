// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontoauszug in ein eigenes Konto einlesen (Fachkonzept Kap. 8, E-68): Alle Zeilen werden Umsätze,
// die Datei wird nicht aufbewahrt. Mögliche Dubletten zählen erst nach einer Entscheidung, und der
// Schlusssaldo der Datei steht neben dem berechneten Stand.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { Absenden, Auswahl } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { FORMAT } from "../../kern/import/texte";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { Kontenkopf } from "./Kontenkopf";
import { kontoname, paare } from "./texte";
import { useKonten } from "./useKonten";

type Import = Schemas["KontoimportAusgabe"];

const umsaetze = (anzahl: number) =>
  anzahl === 1 ? "1 Umsatz" : `${anzahl} Umsätze`;

function Saldo({ i }: { i: Import }) {
  if (i.schlusssaldo === null) {
    return (
      <p className="fm-klein fm-leise">Die Datei nennt keinen Schlusssaldo.</p>
    );
  }
  const laut = `Schlusssaldo der Datei am ${formatiereDatum(i.schlusssaldo_am)}: ${formatiereBetrag(i.schlusssaldo)}.`;
  if (i.berechnet === null) return <p className="fm-klein">{laut}</p>;
  return i.berechnet === i.schlusssaldo ? (
    <p className="fm-klein">
      {laut} Der berechnete Stand stimmt damit überein.
    </p>
  ) : (
    <Meldung art="warning">
      {laut} Berechnet sind {formatiereBetrag(i.berechnet)}. Prüfe den
      Anfangsbestand, mögliche Dubletten und ob ein Auszug dazwischen fehlt.
    </Meldung>
  );
}

function Importzeile({ i, geaendert }: { i: Import; geaendert: () => void }) {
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
  return (
    <li className="fm-stapel-eng">
      <p className="fm-fett">
        {umsaetze(i.zeilen)} vom {formatiereDatum(i.von)} bis{" "}
        {formatiereDatum(i.bis)}
      </p>
      <p className="fm-klein fm-leise">
        Eingelesen am {formatiereZeitpunkt(i.angelegt_am)} · {stand.join(" · ")}
      </p>
      <Saldo i={i} />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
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
  const { konten, fehler: ladefehler } = useKonten();
  const [importe, setImporte] = useState<Import[] | null>(null);
  const [profile, setProfile] = useState<Schemas["CsvProfilAusgabe"][]>([]);
  const [datei, setDatei] = useState<File | null>(null);
  const [format, setFormat] = useState<Schemas["Format"]>("camt053");
  const [profilId, setProfilId] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [fertig, setFertig] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const konto = konten?.find((k) => k.id === kontoId && k.eigen);

  const lade = useCallback(async () => {
    const { data, error } = await api.GET(
      "/api/konten/bankkonten/{konto_id}/importe",
      {
        params: { path: { konto_id: kontoId } },
      },
    );
    if (data) setImporte(data);
    else setFehler(fehlertext(error));
  }, [kontoId]);
  useEffect(() => {
    void lade();
    void api
      .GET("/api/import/csv-profile")
      .then(({ data }) => setProfile(data ?? []));
  }, [lade]);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const formular = ereignis.target as HTMLFormElement;
    setFertig(false);
    if (datei === null) return setFehler("Wähle eine Datei.");
    if (format === "csv" && profilId === "")
      return setFehler("Wähle ein CSV-Profil.");
    setFehler(null);
    setLaeuft(true);
    const { error } = await api.POST(
      "/api/konten/bankkonten/{konto_id}/importe",
      {
        params: {
          path: { konto_id: kontoId },
          query: {
            dateiformat: format,
            ...(format === "csv" ? { profil_id: profilId } : {}),
          },
        },
        // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
        body: datei as unknown as string,
        bodySerializer: (inhalt) => inhalt as unknown as Blob,
        headers: { "Content-Type": "application/octet-stream" },
      },
    );
    setLaeuft(false);
    if (error) return setFehler(fehlertext(error));
    formular.reset();
    setDatei(null);
    setFertig(true);
    await lade();
  }

  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten" />
      <h2 className="kern-heading-medium">
        Kontoauszug einlesen{konto && `: ${kontoname(konto)}`}
      </h2>
      <p className="kern-body">
        Alle Umsätze der Datei kommen in dieses Konto. Die Datei selbst wird
        nicht aufbewahrt.
      </p>
      {(fehler ?? ladefehler) && (
        <Meldung art="danger">{fehler ?? ladefehler}</Meldung>
      )}
      {konten !== null && !konto && (
        <Meldung art="danger">
          Dieses Konto gibt es nicht, oder es gehört dir nicht.
        </Meldung>
      )}
      {fertig && (
        <Meldung art="success">
          Der Auszug ist eingelesen.{" "}
          <a className="kern-link" href={`#/konten/umsaetze/${kontoId}`}>
            Umsätze ansehen
          </a>
        </Meldung>
      )}
      {konto && (
        <form
          className="fm-formular"
          onSubmit={(e) => void absenden(e)}
          aria-label="Datei wählen"
        >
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
          <Absenden laeuft={laeuft}>Einlesen</Absenden>
        </form>
      )}
      {konto && format === "csv" && (
        <p className="kern-body">
          Ein CSV-Profil sagt, welche Spalte was enthält. Du legst es auf der
          Seite{" "}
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
                <Importzeile key={i.id} i={i} geaendert={() => void lade()} />
              ))}
            </ul>
          )}
        </section>
      )}
    </article>
  );
}
