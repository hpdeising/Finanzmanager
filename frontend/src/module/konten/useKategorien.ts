// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Kategorien laden (Fachkonzept E-68).
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import type { Kategorie } from "./texte";

export function useKategorien() {
  const [kategorien, setKategorien] = useState<Kategorie[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/konten/kategorien").then(({ data, error }) => {
      if (data) {
        setKategorien(data);
        setFehler(null);
      } else {
        setFehler(fehlertext(error));
      }
    });
  }, []);
  useEffect(lade, [lade]);
  return { kategorien, fehler, lade };
}
