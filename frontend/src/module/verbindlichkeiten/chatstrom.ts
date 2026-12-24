// SPDX-License-Identifier: AGPL-3.0-or-later
// Datenstrom des Chats (Fachkonzept 11.1, E-66): eine Nachricht senden und die Ereignisse der
// Antwort lesen, so wie sie einlaufen. Wer die Anfrage abbricht, beendet damit auch die Anfrage
// beim Anbieter; das erledigt der Server, sobald die Verbindung zu ihm endet.
import { api, fehlertext, type Schemas } from "../../kern/api/client";

export type ChatEreignis = Schemas["ChatEreignis"];

export const UNTERBROCHEN =
  "Die Verbindung ist abgebrochen. Was bis dahin ankam, steht im Verlauf.";

/** Ein Block des Datenstroms; Lebenszeichen und Leeres ergeben null. */
function ereignis(block: string): ChatEreignis | null {
  const daten = block
    .split("\n")
    .filter((zeile) => zeile.startsWith("data: "))
    .map((zeile) => zeile.slice("data: ".length))
    .join("\n");
  return daten === "" ? null : (JSON.parse(daten) as ChatEreignis);
}

/** Ereignisse aus dem Körper der Antwort, auch wenn ein Block oder Zeichen geteilt ankommt. */
export async function* lies(koerper: ReadableStream<Uint8Array>): AsyncGenerator<ChatEreignis> {
  const leser = koerper.getReader();
  const text = new TextDecoder();
  let rest = "";
  try {
    for (;;) {
      const { done, value } = await leser.read();
      rest += done ? text.decode() : text.decode(value, { stream: true });
      const bloecke = rest.split("\n\n");
      rest = bloecke.pop() ?? "";
      for (const block of bloecke) {
        const gelesen = ereignis(block);
        if (gelesen !== null) yield gelesen;
      }
      if (done) return;
    }
  } finally {
    leser.releaseLock();
  }
}

/**
 * Nachricht senden; ruft ``empfange`` je Ereignis auf.
 *
 * Gibt null, wenn die Antwort zu Ende ist oder abgebrochen wurde, sonst die Meldung, warum die
 * Nachricht nicht angenommen wurde oder die Verbindung endete.
 */
export async function sende(
  akteId: string,
  text: string,
  gespraechId: string | null,
  signal: AbortSignal,
  empfange: (ereignis: ChatEreignis) => void,
): Promise<string | null> {
  try {
    const { data, error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/chat/nachrichten",
      {
        params: { path: { akte_id: akteId } },
        body: { text, gespraech_id: gespraechId },
        parseAs: "stream",
        signal,
      },
    );
    if (error || !data) {
      return fehlertext(error);
    }
    for await (const gelesen of lies(data as ReadableStream<Uint8Array>)) {
      empfange(gelesen);
      if (gelesen.art === "ende") return null;
    }
    return UNTERBROCHEN;
  } catch {
    return signal.aborted ? null : UNTERBROCHEN;
  }
}
