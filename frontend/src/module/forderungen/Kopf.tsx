// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf der Seiten zu den eigenen Forderungen und Kopf einer einzelnen Forderung.
import { Reiterkopf } from "../../kern/Reiterkopf";
import { NICHT_LESBAR, type Forderung } from "./texte";

const BEREICHE = [
  ["#/forderungen", "Forderungen"],
  ["#/forderungen/schuldner", "Schuldner"],
] as const;

export function Forderungskopf({ aktiv }: { aktiv: (typeof BEREICHE)[number][0] }) {
  return (
    <Reiterkopf
      titel="Eigene Forderungen"
      name="Bereiche der Forderungen"
      bereiche={BEREICHE}
      aktiv={aktiv}
    />
  );
}

export const REITER = {
  ueberblick: "Überblick",
  rechenweg: "Rechenweg",
  unterlagen: "Titel und Dokumente",
  schreiben: "Schreiben",
} as const;
export type Reiter = keyof typeof REITER;

export const istForderungsreiter = (wert: string): wert is Reiter => Object.hasOwn(REITER, wert);

const adresse = (id: string, reiter: Reiter) =>
  reiter === "ueberblick" ? `#/forderungen/${id}` : `#/forderungen/${id}/${reiter}`;

export function KopfDerForderung({ daten, aktiv }: { daten: Forderung; aktiv: Reiter }) {
  return (
    <>
      <p className="kern-body">
        <a className="kern-link" href="#/forderungen">
          Alle Forderungen
        </a>
      </p>
      <Reiterkopf
        titel={daten.bezeichnung ?? NICHT_LESBAR}
        name="Bereiche der Forderung"
        bereiche={(Object.keys(REITER) as Reiter[]).map(
          (r) => [adresse(daten.id, r), REITER[r]] as const,
        )}
        aktiv={adresse(daten.id, aktiv)}
      />
    </>
  );
}
