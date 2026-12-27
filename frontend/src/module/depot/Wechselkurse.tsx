// SPDX-License-Identifier: AGPL-3.0-or-later
// Hinweis, bevor das erste Mal Wechselkurse bei der EZB geladen werden (Fachkonzept Kap. 11.1,
// E-75). Bis zur Zustimmung geht nichts dorthin.
import { api } from "../../kern/api/client";
import { Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { useSenden } from "../../kern/senden";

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
          Kurse in fremder Währung umrechnen
        </span>
      </div>
      <div className="kern-alert__body">
        <p className="kern-body">
          Dafür braucht das Programm Wechselkurse. Es lädt die Euro-Referenzkurse der Europäischen
          Zentralbank (EZB) von <strong className="fm-adresse">{adresse}</strong>, höchstens einmal
          am Tag von selbst und dazu, wenn du Kurse testest, abrufst oder nachlädst.
        </p>
        <p className="kern-body">
          Die EZB erfährt dabei nur deine IP-Adresse, keine Wertpapiere und keine Währung. Bis du
          zustimmst, geht nichts dorthin.
        </p>
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <div>
          <Knopf
            art="secondary"
            gesperrt={laeuft}
            onClick={() => void sende(api.PUT("/api/depot/kursabruf/wechselkurse"))}
          >
            Einverstanden
          </Knopf>
        </div>
      </div>
    </div>
  );
}
