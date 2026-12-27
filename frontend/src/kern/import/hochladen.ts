// SPDX-License-Identifier: AGPL-3.0-or-later
// Datei hochladen: roher Inhalt als application/octet-stream (Fachkonzept Kap. 8). Die Datei
// wird nur gesendet, nie im Browser gespeichert.
import { api, type Schemas } from "../api/client";

type Abfrage = {
  dateiformat: Schemas["Format"];
  wertstellung_aus: Schemas["WertstellungAus"];
  profil_id?: string;
  blatt?: number;
};

export function ladeHoch(datei: Blob, abfrage: Abfrage) {
  return api.POST("/api/import/laeufe", {
    params: { query: abfrage },
    // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
    body: datei as unknown as string,
    bodySerializer: (inhalt) => inhalt as unknown as Blob,
    headers: { "Content-Type": "application/octet-stream" },
  });
}
