// SPDX-License-Identifier: AGPL-3.0-or-later
// Nach der Wahl einer Kategorie: dieselbe für jedes Mal vorschlagen lassen (Fachkonzept E-68).
// Auf vorhandene Umsätze wirkt die neue Regel erst nach einem weiteren Klick.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { RegelFormular } from "./RegelFormular";
import { UMSCHICHTUNG, umsatzzahl, type Kategorie, type Umsatz } from "./texte";

function Uebrige({ regelId, fertig }: { regelId: string; fertig: () => void }) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [regel, setRegel] = useState<Schemas["RegelAusgabe"] | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  useEffect(() => {
    void api.GET("/api/konten/regeln").then(({ data, error }) => {
      if (data) setRegel(data.find((r) => r.id === regelId) ?? null);
      else setFehler(fehlertext(error));
    });
  }, [regelId]);
  async function wendeAn() {
    setLaeuft(true);
    const { error } = await api.POST("/api/konten/regeln/anwendung", {
      body: { regel_id: regelId },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body" role="status">
        Die Regel ist gespeichert und schlägt ab jetzt{" "}
        {regel?.kategorie_id === null ? `„${UMSCHICHTUNG}“` : "die Kategorie"} vor.
        {regel !== null &&
          (regel.treffer > 0
            ? ` Sie passt auf ${umsatzzahl(regel.treffer)} ohne Kategorie.`
            : " Weitere Umsätze ohne Kategorie passen nicht dazu.")}
      </p>
      <div className="fm-aktionen">
        {regel !== null && regel.treffer > 0 && (
          <Knopf art="secondary" gesperrt={laeuft} onClick={() => void wendeAn()}>
            Auf {umsatzzahl(regel.treffer)} anwenden
          </Knopf>
        )}
        <Knopf onClick={fertig}>Fertig</Knopf>
      </div>
    </div>
  );
}

export function ImmerVerwenden({
  umsatz,
  kategorieId,
  kategorien,
  fertig,
  geaendert,
}: {
  umsatz: Umsatz;
  /** ``null`` heißt Umschichtung. */
  kategorieId: string | null;
  kategorien: Kategorie[];
  fertig: () => void;
  geaendert: () => void;
}) {
  const [regelId, setRegelId] = useState<string | null>(null);
  return (
    <div className="fm-zeile__frage">
      <Dialogknopf
        text={`Für „${umsatz.gegenueber}“ immer verwenden`}
        titel={kategorieId === null ? "Immer als Umschichtung" : "Kategorie immer verwenden"}
        klein
      >
        {(schliessen) =>
          regelId === null ? (
            <RegelFormular
              regel={null}
              vorgabe={{
                kategorie_id: kategorieId,
                suchtext: umsatz.gegenueber ?? "",
                sucht_in: "gegenueber",
              }}
              kategorien={kategorien}
              fertig={(neu) => setRegelId(neu ?? null)}
            />
          ) : (
            <Uebrige
              regelId={regelId}
              fertig={() => {
                schliessen();
                fertig();
                geaendert();
              }}
            />
          )
        }
      </Dialogknopf>
      <Knopf onClick={fertig}>Nur dieses Mal</Knopf>
    </div>
  );
}
