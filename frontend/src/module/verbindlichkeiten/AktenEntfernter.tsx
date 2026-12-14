// SPDX-License-Identifier: AGPL-3.0-or-later
// Akten entfernter Personen (Fachkonzept 11.1, Rechte; E-54, P-23): Sie bleiben bei der Person und
// sind für niemanden sichtbar, außer über bestehende Freigaben. Ein Verwalter sieht hier nur, wem
// wie viele Akten gehören, nicht die Akten selbst, und überträgt sie ausdrücklich an eine aktive
// Person; das steht im Audit-Log. Für alle anderen antwortet der Server mit 403; dann zeigt die
// Seite nichts. Die App setzt diesen Teil in die Seite „Haushalt“ des Kerns.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";

type Entfernt = Schemas["AktenEntfernterAusgabe"];

function Uebertragen({
  entfernt,
  personen,
  fertig,
}: {
  entfernt: Entfernt;
  personen: Schemas["BenutzerAusgabe"][];
  fertig: (meldung: string) => void;
}) {
  const [an, setAn] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);
  const id = `ae-an-${entfernt.benutzer_id}`;

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setSendet(true);
    const { data, error } = await api.POST(
      "/api/verbindlichkeiten/entfernte-akten/{benutzer_id}/uebertragung",
      { params: { path: { benutzer_id: entfernt.benutzer_id } }, body: { an } },
    );
    setSendet(false);
    if (!data) {
      setFehler(fehlertext(error));
      return;
    }
    const empfaenger = personen.find((p) => p.id === an)?.anmeldename ?? "";
    fertig(
      `${data.anzahl} ${data.anzahl === 1 ? "Akte" : "Akten"} von ${entfernt.anmeldename} ` +
        `gehören jetzt ${empfaenger}.`,
    );
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-form-input">
        <label className="kern-label" htmlFor={id}>
          Akten von {entfernt.anmeldename} ({entfernt.anzahl}) übertragen an
        </label>
        <div className="kern-form-input__select-wrapper">
          <select
            id={id}
            className="kern-form-input__select"
            required
            value={an}
            onChange={(e) => setAn(e.target.value)}
          >
            <option value="">Bitte wählen</option>
            {personen.map((p) => (
              <option key={p.id} value={p.id}>
                {p.anmeldename}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div>
        <button type="submit" className="kern-btn kern-btn--secondary" disabled={sendet}>
          <span className="kern-label">Übertragen</span>
        </button>
      </div>
    </form>
  );
}

export function AktenEntfernter() {
  const [entfernte, setEntfernte] = useState<Entfernt[] | null>(null);
  const [personen, setPersonen] = useState<Schemas["BenutzerAusgabe"][]>([]);
  const [erledigt, setErledigt] = useState<string | null>(null);

  const lade = useCallback(async () => {
    const [liste, aktive] = await Promise.all([
      api.GET("/api/verbindlichkeiten/entfernte-akten"),
      api.GET("/api/benutzer"),
    ]);
    setEntfernte(liste.data ?? null);
    setPersonen(aktive.data ?? []);
  }, []);

  useEffect(() => {
    void lade();
  }, [lade]);

  if (entfernte === null || (entfernte.length === 0 && erledigt === null)) {
    return null;
  }
  return (
    <section className="kern-stack" aria-labelledby="akten-entfernter">
      <h2 className="kern-heading-medium" id="akten-entfernter">
        Akten entfernter Personen
      </h2>
      <p className="kern-body">
        Diese Akten sieht niemand, außer über Freigaben, die schon bestanden. Übertragen geht nur
        ausdrücklich und steht im Änderungsprotokoll. Die Akten selbst siehst du hier nicht.
      </p>
      {erledigt && <Meldung art="success">{erledigt}</Meldung>}
      {entfernte.map((e) => (
        <Uebertragen
          key={e.benutzer_id}
          entfernt={e}
          personen={personen}
          fertig={(meldung) => {
            setErledigt(meldung);
            void lade();
          }}
        />
      ))}
    </section>
  );
}
