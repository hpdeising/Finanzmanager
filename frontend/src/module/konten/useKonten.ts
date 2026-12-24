// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene und mitgelesene Konten laden (Fachkonzept E-68).
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import type { Konto } from "./texte";

export function useKonten() {
  const [konten, setKonten] = useState<Konto[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/konten/bankkonten").then(({ data, error }) => {
      if (data) {
        setKonten(data);
        setFehler(null);
      } else {
        setFehler(fehlertext(error));
      }
    });
  }, []);
  useEffect(lade, [lade]);
  return { konten, fehler, lade };
}
