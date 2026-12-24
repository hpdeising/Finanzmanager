// SPDX-License-Identifier: AGPL-3.0-or-later
// Antwort eines Sprachmodells als Text mit begrenzter Formatierung (Fachkonzept 11.1, E-66):
// Absätze, Listen, Überschriften, Hervorhebungen, Tabellen und Code. Alles andere bleibt Text,
// wie es kam: HTML, Bilder und Adressen werden nicht geladen, nicht ausgeführt und nicht
// verlinkt. Es entstehen nur React-Elemente aus der Liste unten, nie HTML aus der Antwort.
import { Fragment, memo, type ReactNode } from "react";

type Block =
  | { art: "absatz" | "titel" | "code"; text: string }
  | { art: "liste"; geordnet: boolean; beginn: number; punkte: string[][] }
  | { art: "tabelle"; kopf: string[]; zeilen: string[][] };

const PUNKT = /^(\s*)(?:([-*+•])|(\d{1,9})[.)])\s+(.*)$/;
const TITEL = /^\s{0,3}#{1,6}\s+(.*)$/;
const ZAUN = /^\s*```/;
const TRENNZEILE = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/;

function zellen(zeile: string): string[] {
  return zeile
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((zelle) => zelle.trim());
}

function istTabelle(zeilen: string[], i: number): boolean {
  const naechste = zeilen[i + 1];
  return (
    (zeilen[i] ?? "").includes("|") && naechste?.includes("|") === true && TRENNZEILE.test(naechste)
  );
}

/** Text in Blöcke zerlegen; unvollständige Blöcke am Ende gelten, wie sie sind. */
export function bloecke(text: string): Block[] {
  const zeilen = text.replaceAll("\r\n", "\n").split("\n");
  const ergebnis: Block[] = [];
  let i = 0;
  const zeile = () => zeilen[i] ?? "";
  while (i < zeilen.length) {
    if (zeile().trim() === "") {
      i += 1;
    } else if (ZAUN.test(zeile())) {
      const code: string[] = [];
      for (i += 1; i < zeilen.length && !ZAUN.test(zeile()); i += 1) code.push(zeile());
      i += 1;
      ergebnis.push({ art: "code", text: code.join("\n") });
    } else if (TITEL.test(zeile())) {
      ergebnis.push({ art: "titel", text: TITEL.exec(zeile())?.[1] ?? "" });
      i += 1;
    } else if (istTabelle(zeilen, i)) {
      const kopf = zellen(zeile());
      const inhalt: string[][] = [];
      for (i += 2; i < zeilen.length && zeile().includes("|"); i += 1) {
        const werte = zellen(zeile());
        inhalt.push(kopf.map((_, spalte) => werte[spalte] ?? ""));
      }
      ergebnis.push({ art: "tabelle", kopf, zeilen: inhalt });
    } else if (PUNKT.test(zeile())) {
      const erster = PUNKT.exec(zeile());
      const tiefe = erster?.[1]?.length ?? 0;
      const geordnet = erster?.[3] !== undefined;
      const punkte: string[][] = [];
      for (; i < zeilen.length; i += 1) {
        const punkt = PUNKT.exec(zeile());
        const eigener =
          punkt !== null && (punkt[1]?.length ?? 0) <= tiefe && (punkt[3] !== undefined) === geordnet;
        if (eigener) {
          punkte.push([punkt[4] ?? ""]);
        } else if (/^\s+\S/.test(zeile()) && punkte.length > 0) {
          // Eingerückt: gehört zum letzten Punkt, auch eine Liste darin.
          punkte.at(-1)?.push(zeile());
        } else if (zeile().trim() === "" && PUNKT.test(zeilen[i + 1] ?? "")) {
          continue;
        } else {
          break;
        }
      }
      ergebnis.push({ art: "liste", geordnet, beginn: Number(erster?.[3] ?? 1), punkte });
    } else {
      const absatz: string[] = [];
      while (
        i < zeilen.length &&
        zeile().trim() !== "" &&
        !ZAUN.test(zeile()) &&
        !TITEL.test(zeile()) &&
        !PUNKT.test(zeile()) &&
        !istTabelle(zeilen, i)
      ) {
        absatz.push(zeile());
        i += 1;
      }
      ergebnis.push({ art: "absatz", text: absatz.join("\n") });
    }
  }
  return ergebnis;
}

// Code zuerst: Sterne darin sind keine Hervorhebung. Unterstriche nur an Wortgrenzen, damit
// Namen wie „inhalte_dritter“ bleiben.
const HERVORHEBUNG =
  /(`[^`\n]+`|\*\*[^*\n]+\*\*|(?<!\w)__[^_\n]+__(?!\w)|\*[^\s*][^*\n]*\*|(?<!\w)_[^\s_][^_\n]*_(?!\w))/;

function Zeichen({ text }: { text: string }): ReactNode {
  return text.split(HERVORHEBUNG).map((teil, i) => {
    // split mit einer Gruppe: An ungerader Stelle steht der Treffer.
    if (i % 2 === 0) return <Fragment key={i}>{teil}</Fragment>;
    if (teil.startsWith("`")) return <code key={i}>{teil.slice(1, -1)}</code>;
    if (teil.startsWith("**") || teil.startsWith("__")) {
      return <strong key={i}>{teil.slice(2, -2)}</strong>;
    }
    return <em key={i}>{teil.slice(1, -1)}</em>;
  });
}

function Listenpunkt({ zeilen }: { zeilen: string[] }) {
  const [erste = "", ...rest] = zeilen;
  return (
    <li>
      <Zeichen text={erste} />
      {rest.length > 0 && <Bloecke text={rest.map((z) => z.trimStart()).join("\n")} />}
    </li>
  );
}

function Bloecke({ text }: { text: string }): ReactNode {
  return bloecke(text).map((block, i) => {
    switch (block.art) {
      case "titel":
        return (
          <h4 key={i} className="fm-titel-klein">
            <Zeichen text={block.text} />
          </h4>
        );
      case "code":
        return (
          <pre key={i} tabIndex={0}>
            <code>{block.text}</code>
          </pre>
        );
      case "liste": {
        const punkte = block.punkte.map((zeilen, j) => <Listenpunkt key={j} zeilen={zeilen} />);
        return block.geordnet ? (
          <ol key={i} start={block.beginn}>
            {punkte}
          </ol>
        ) : (
          <ul key={i}>{punkte}</ul>
        );
      }
      case "tabelle":
        return (
          <div key={i} className="kern-table-responsive" tabIndex={0} role="group" aria-label="Tabelle">
            <table className="kern-table kern-table--small">
              <thead className="kern-table__header">
                <tr>
                  {block.kopf.map((zelle, j) => (
                    <th key={j} scope="col">
                      <Zeichen text={zelle} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {block.zeilen.map((zeile, j) => (
                  <tr key={j}>
                    {zeile.map((zelle, k) => (
                      <td key={k} className="kern-table__cell">
                        <Zeichen text={zelle} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      default:
        return (
          <p key={i} className="fm-mehrzeilig">
            <Zeichen text={block.text} />
          </p>
        );
    }
  });
}

export const Antworttext = memo(function Antworttext({ text }: { text: string }) {
  return (
    <div className="fm-antwort">
      <Bloecke text={text} />
    </div>
  );
});
