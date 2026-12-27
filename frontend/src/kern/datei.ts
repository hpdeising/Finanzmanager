// SPDX-License-Identifier: AGPL-3.0-or-later

/** Inhalt der Datei als Base64; der Teil vor dem Komma nennt nur ihre Art. */
function alsBase64(datei: File): Promise<string> {
  return new Promise((fertig, fehler) => {
    const leser = new FileReader();
    leser.onload = () => fertig(String(leser.result).split(",")[1] ?? "");
    leser.onerror = () => fehler(leser.error);
    leser.readAsDataURL(datei);
  });
}

/** Gewählte Datei und bei Excel das Blatt; `null` sucht das passende (Fachkonzept E-79). */
export interface Dateiauswahl {
  datei: File;
  blatt: number | null;
}

/** Datei und Blatt für eine Anfrage in JSON. */
export interface Dateiinhalt {
  datei: string;
  blatt?: number;
}

export async function alsInhalt({ datei, blatt }: Dateiauswahl): Promise<Dateiinhalt> {
  const inhalt = await alsBase64(datei).catch(() => "");
  return { datei: inhalt, ...(blatt === null ? {} : { blatt }) };
}
