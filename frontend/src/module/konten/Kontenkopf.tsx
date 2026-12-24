// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf aller Seiten zu den Konten: Überschrift und Reiter, jeder mit eigener Adresse.
export const BEREICHE = [
  ["#/konten", "Konten"],
  ["#/konten/umsaetze", "Umsätze"],
] as const;

export type Bereich = (typeof BEREICHE)[number][0];

export function Kontenkopf({ aktiv }: { aktiv: Bereich }) {
  return (
    <>
      <h1 className="kern-heading-large">Konten</h1>
      <nav className="fm-reiter" aria-label="Bereiche der Konten">
        {BEREICHE.map(([ziel, name]) => (
          <a
            key={ziel}
            className="fm-reiter__eintrag"
            href={ziel}
            aria-current={ziel === aktiv ? "page" : undefined}
          >
            {name}
          </a>
        ))}
      </nav>
    </>
  );
}
