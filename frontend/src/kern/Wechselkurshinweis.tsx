// SPDX-License-Identifier: AGPL-3.0-or-later
// Hinweis, bevor das erste Mal Wechselkurse bei der EZB geladen werden (Fachkonzept Kap. 11.1,
// E-75, E-77). Bis zur Zustimmung geht nichts dorthin; sie gilt für Konten und Depot.
import { api } from "./api/client";
import { Knopf } from "./formular";
import { Meldung } from "./Meldung";
import { useSenden } from "./senden";

export function Wechselkurshinweis({
  adresse,
  zugestimmt,
}: {
  adresse: string;
  zugestimmt: () => void;
}) {
  const { fehler, laeuft, sende } = useSenden(zugestimmt);
  return (
    <div className="kern-alert kern-alert--info" role="note" aria-labelledby="w-titel">
      <div className="kern-alert__header">
        <span className="kern-title" id="w-titel">
          Fremde Währungen in Euro umrechnen
        </span>
      </div>
      <div className="kern-alert__body">
        <p className="kern-body">
          Dafür braucht das Programm Wechselkurse. Es lädt die Euro-Referenzkurse der Europäischen
          Zentralbank (EZB) von <strong className="fm-adresse">{adresse}</strong>, höchstens einmal
          am Tag von selbst, wenn du deine Konten oder das Depot öffnest, und dazu, wenn du Kurse
          testest, abrufst oder lädst.
        </p>
        <p className="kern-body">
          Die EZB erfährt dabei nur deine IP-Adresse, keine Konten, keine Wertpapiere und keine
          Währung. Bis du zustimmst, geht nichts dorthin. Deine Zustimmung gilt für Konten und Depot.
        </p>
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <div>
          <Knopf
            art="secondary"
            gesperrt={laeuft}
            onClick={() => void sende(api.PUT("/api/wechselkurse/zustimmung"))}
          >
            Einverstanden
          </Knopf>
        </div>
      </div>
    </div>
  );
}
