// SPDX-License-Identifier: AGPL-3.0-or-later
// Schriftverkehr am Gläubiger (Fachkonzept Kap. 4.5, E-57): Einträge, die keine Akte betreffen,
// etwa eine Auskunft nach Art. 15 DSGVO oder ein Brief zu allen Forderungen zugleich. Sie
// gehören dem, der sie anlegt; in einem getrennten Haushalt sieht nur er sie. Filter und Suche
// wie in der Chronik einer Akte; die Dokumente dazu liegen am Gläubiger, nie an einer Akte.
// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): alle neuen Texte dieses Abschnitts,
// auch Leertexte, Spalte und Meldungen.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { Dokumente } from "./Dokumente";
import {
  eingabe,
  entwurfAus,
  Formular,
  istGefiltert,
  Korrektur,
  leererEntwurf,
  OHNE_FILTER,
  Suche,
  zeitpunkt,
  type Abfrage,
  type Eintrag,
  type Entwurf,
} from "./Schriftverkehr";
import { SCHRIFTRICHTUNG } from "./texte";

type Bearbeitung = { id: string | null; entwurf: Entwurf; nichtLesbar: boolean };

function beschreibung(e: Eintrag): string {
  return [e.richtung ? SCHRIFTRICHTUNG[e.richtung] : null, e.art].filter(Boolean).join(" · ");
}

export function GlaeubigerEintraege({ glaeubigerId }: { glaeubigerId: string }) {
  const [eintraege, setEintraege] = useState<Eintrag[] | null>(null);
  // Alle Einträge ohne Filter: Die Dokumente zeigen ihre Belege auch bei aktivem Filter.
  const [alle, setAlle] = useState<Eintrag[]>([]);
  const [abfrage, setAbfrage] = useState<Abfrage>(OHNE_FILTER);
  const [fehler, setFehler] = useState<string | null>(null);
  const [bearbeitung, setBearbeitung] = useState<Bearbeitung>({
    id: null,
    entwurf: leererEntwurf(),
    nichtLesbar: false,
  });
  const [gespeichert, setGespeichert] = useState(false);
  const [loeschen, setLoeschen] = useState<string | null>(null);
  const erstesFeld = useRef<HTMLInputElement>(null);

  const lade = useCallback(() => {
    const chronik = (body: Abfrage) =>
      api.POST("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/chronik", {
        params: { path: { glaeubiger_id: glaeubigerId } },
        body,
      });
    const gefiltert = istGefiltert(abfrage);
    void Promise.all([chronik(abfrage), gefiltert ? chronik(OHNE_FILTER) : null]).then(
      ([auswahl, ohne]) => {
        const error = auswahl.error ?? ohne?.error;
        if (error || !auswahl.data) {
          setFehler(fehlertext(error));
          return;
        }
        setFehler(null);
        setEintraege(auswahl.data);
        setAlle(ohne?.data ?? auswahl.data);
      },
    );
  }, [glaeubigerId, abfrage]);
  useEffect(lade, [lade]);

  function aendere(e: Eintrag) {
    setGespeichert(false);
    setBearbeitung({ id: e.id, entwurf: entwurfAus(e), nichtLesbar: e.nicht_lesbar });
    erstesFeld.current?.focus();
  }

  function brichAb() {
    setBearbeitung({ id: null, entwurf: leererEntwurf(), nichtLesbar: false });
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { id, entwurf } = bearbeitung;
    const body = eingabe(entwurf);
    const { error } =
      id === null
        ? await api.POST("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/schriftverkehr", {
            params: { path: { glaeubiger_id: glaeubigerId } },
            body,
          })
        : await api.PUT(
            "/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}",
            { params: { path: { glaeubiger_id: glaeubigerId, ereignis_id: id } }, body },
          );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setGespeichert(true);
    brichAb();
    lade();
  }

  async function loesche(ereignisId: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}",
      { params: { path: { glaeubiger_id: glaeubigerId, ereignis_id: ereignisId } } },
    );
    setLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setGespeichert(false);
    if (bearbeitung.id === ereignisId) brichAb();
    lade();
  }

  return (
    <>
      <section aria-labelledby="glaeubiger-schriftverkehr" className="kern-stack">
        {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Überschrift und Hinweis. */}
        <h2 className="kern-heading-medium" id="glaeubiger-schriftverkehr">
          Schriftverkehr am Gläubiger
        </h2>
        <p className="kern-body">
          Für Schriftverkehr, der keine einzelne Akte betrifft, etwa eine Auskunft über gespeicherte
          Daten. Er wirkt auf keine Berechnung und keine Frist. Ein Eintrag gehört dir, wenn du ihn
          anlegst; in einem getrennten Haushalt sieht ihn sonst niemand.
        </p>
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <Suche
          abfrage={abfrage}
          onAbfrage={setAbfrage}
          legende="Nur Schriftverkehr dieser Richtung"
          ohneAuswahl="Ohne Auswahl erscheint aller Schriftverkehr am Gläubiger."
        />
        {eintraege === null ? (
          !fehler && <p className="kern-body">Lädt …</p>
        ) : eintraege.length === 0 ? (
          <p className="kern-body">
            {istGefiltert(abfrage)
              ? "Keine Einträge zu dieser Auswahl."
              : "Am Gläubiger steht noch kein Schriftverkehr."}
          </p>
        ) : (
          <div className="kern-table-responsive">
            <table className="kern-table">
              <thead className="kern-table__header">
                <tr>
                  <th scope="col">Datum</th>
                  <th scope="col">Schriftverkehr</th>
                  <th scope="col" className="kern-table__header--action">
                    Korrektur
                  </th>
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {eintraege.map((e) => (
                  <tr key={e.id}>
                    <td className="kern-table__cell">{zeitpunkt(e.datum, e.uhrzeit)}</td>
                    <td className="kern-table__cell">
                      {beschreibung(e)}
                      <span className="fm-zeile fm-mehrzeilig">
                        {e.nicht_lesbar ? <em>{NICHT_LESBAR}</em> : e.text}
                      </span>
                    </td>
                    <td className="kern-table__cell kern-table__cell--action">
                      <Korrektur
                        rueckfrage={loeschen === e.id}
                        onAendern={() => aendere(e)}
                        onLoeschen={() => void loesche(e.id)}
                        onRueckfrage={(offen) => setLoeschen(offen ? e.id : null)}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <h3 className="kern-heading-small">
          {bearbeitung.id === null ? "Schriftverkehr erfassen" : "Schriftverkehr ändern"}
        </h3>
        {gespeichert && <Meldung art="success">Gespeichert.</Meldung>}
        {bearbeitung.nichtLesbar && (
          <Meldung art="warning">
            {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
            Der bisherige Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn
            durch das, was im Feld steht.
          </Meldung>
        )}
        <Formular
          entwurf={bearbeitung.entwurf}
          onEntwurf={(entwurf) => setBearbeitung({ ...bearbeitung, entwurf })}
          onSpeichern={(e) => void speichere(e)}
          onAbbrechen={bearbeitung.id === null ? undefined : brichAb}
          erstesFeld={erstesFeld}
        />
      </section>
      <Dokumente
        glaeubigerId={glaeubigerId}
        ereignisse={alle}
        onVersand={(datum) => {
          // Nur vorbelegt, nicht gespeichert: Erfasst wird der Versand erst mit „Speichern“.
          setGespeichert(false);
          setBearbeitung({
            id: null,
            entwurf: { ...leererEntwurf(), datum, richtung: "ausgehend" },
            nichtLesbar: false,
          });
          erstesFeld.current?.focus();
        }}
      />
    </>
  );
}
