// SPDX-License-Identifier: AGPL-3.0-or-later
// Blatt einer Excel-Datei wählen (Fachkonzept Kap. 8, E-79). Die Auswahl erscheint nur, wenn die
// Datei mehrere Blätter mit Inhalt hat.
import { useEffect, useState } from "react";

import { api, type Schemas } from "../api/client";
import { Auswahl } from "../formular";

type Blatt = Schemas["BlattAusgabe"];

/** Eine Excel-Datei ist ein ZIP-Archiv und beginnt mit „PK“, auch unter anderer Endung. */
const istArchiv = async (datei: File) => (await datei.slice(0, 2).text()) === "PK";

async function liesBlaetter(datei: File): Promise<Blatt[]> {
  if (!(await istArchiv(datei).catch(() => false))) return [];
  const { data } = await api.POST("/api/import/blaetter", {
    // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
    body: datei as unknown as string,
    bodySerializer: (inhalt) => inhalt as unknown as Blob,
    headers: { "Content-Type": "application/octet-stream" },
  });
  // Warum sich eine Datei nicht lesen lässt, sagt schon die Seite, die sie einliest.
  return data ?? [];
}

export function Blattwahl({
  id,
  datei,
  blatt,
  setBlatt,
}: {
  id: string;
  datei: File | null;
  /** Nummer des Blatts; `null` sucht das passende. */
  blatt: number | null;
  setBlatt: (blatt: number | null) => void;
}) {
  const [gelesen, setGelesen] = useState<{ datei: File; blaetter: Blatt[] } | null>(null);

  useEffect(() => {
    if (datei === null) return;
    let gilt = true;
    void liesBlaetter(datei).then((blaetter) => {
      if (gilt) setGelesen({ datei, blaetter });
    });
    return () => {
      gilt = false;
    };
  }, [datei]);

  if (datei === null || gelesen?.datei !== datei || gelesen.blaetter.length < 2) return null;
  return (
    <Auswahl
      id={id}
      label="Blatt"
      hinweis="Die Excel-Datei hat mehrere Blätter. Ohne Auswahl nimmt das Programm das mit den passenden Überschriften."
      leer="Passendes Blatt suchen"
      werte={gelesen.blaetter.map((b) => [String(b.nummer), b.name] as const)}
      wert={blatt === null ? "" : String(blatt)}
      setWert={(neu) => setBlatt(neu === "" ? null : Number(neu))}
    />
  );
}
