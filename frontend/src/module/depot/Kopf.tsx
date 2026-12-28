// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf der Seiten zum Depot und Kopf eines einzelnen Depots.
import { Reiterkopf } from "../../kern/Reiterkopf";
import { NICHT_LESBAR, type DepotKurz } from "./texte";

const BEREICHE = [
  ["#/depot", "Depots"],
  ["#/depot/wertpapiere", "Wertpapiere und Kurse"],
  ["#/depot/kurse", "Kurse einlesen"],
  ["#/depot/kursabruf", "Kursabruf"],
] as const;

export function Depotkopf({ aktiv }: { aktiv: (typeof BEREICHE)[number][0] }) {
  return <Reiterkopf titel="Depot" name="Bereiche des Depots" bereiche={BEREICHE} aktiv={aktiv} />;
}

export const REITER = {
  bestand: "Bestand",
  ertrag: "Ertrag und Ziele",
  vorgaenge: "Vorgänge",
  ergebnis: "Gewinne und Ausschüttungen",
  sparplaene: "Sparpläne",
  einlesen: "Datei einlesen",
} as const;
export type Reiter = keyof typeof REITER;

export const istDepotreiter = (wert: string): wert is Reiter => Object.hasOwn(REITER, wert);

const adresse = (id: string, reiter: Reiter) =>
  reiter === "bestand" ? `#/depot/${id}` : `#/depot/${id}/${reiter}`;

export function KopfDesDepots({ depot, aktiv }: { depot: DepotKurz; aktiv: Reiter }) {
  return (
    <>
      <p className="kern-body">
        <a className="kern-link" href="#/depot">
          Alle Depots
        </a>
      </p>
      <Reiterkopf
        titel={depot.name ?? NICHT_LESBAR}
        name="Bereiche dieses Depots"
        bereiche={(Object.keys(REITER) as Reiter[]).map(
          (r) => [adresse(depot.id, r), REITER[r]] as const,
        )}
        aktiv={adresse(depot.id, aktiv)}
      />
    </>
  );
}
