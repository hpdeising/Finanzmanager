// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine Eingabe absenden: Meldung des Servers zeigen, sonst fertig.
import { useState } from "react";

import { fehlertext } from "../../kern/api/client";

export function useSenden(fertig: () => void) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function sende(anfrage: Promise<{ error?: unknown }>): Promise<void> {
    setLaeuft(true);
    const { error } = await anfrage;
    setLaeuft(false);
    if (error) {
      setFehler(fehlertext(error));
    } else {
      setFehler(null);
      fertig();
    }
  }
  return { fehler, setFehler, laeuft, sende };
}
