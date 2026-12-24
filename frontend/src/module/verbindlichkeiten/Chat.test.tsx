// SPDX-License-Identifier: AGPL-3.0-or-later
// Chat in der Akte: Die Antworten des Servers sind nachgebildet, alle Texte erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Akte } from "./Akte";
import { Chat } from "./Chat";
import { lies, UNTERBROCHEN, type ChatEreignis } from "./chatstrom";
import { SprachmodellErlaubnis } from "./SprachmodellErlaubnis";
import { DETAIL, ID } from "./testakte";

const PFAD = `/api/verbindlichkeiten/akten/${ID}/chat`;
const GESPRAECH = "11111111-2222-4333-8444-555555555555";
const FRAGE = "Wie hoch ist die Restschuld?";
const STAND: Schemas["ChatStand"] = {
  eingerichtet: true,
  modell: "modell-x",
  erlaubt: true,
  abgrenzung: "Keine Rechtsberatung.",
  gespraeche: [],
};
const MIT_GESPRAECH: Schemas["ChatStand"] = {
  ...STAND,
  gespraeche: [{ id: GESPRAECH, begonnen_am: "2026-12-24T10:00:00Z", titel: FRAGE }],
};
const NACHRICHTEN: Schemas["NachrichtAusgabe"][] = [
  {
    id: "a1111111-2222-4333-8444-555555555555",
    rolle: "person",
    stand: "vollstaendig",
    angelegt_am: "2026-12-24T10:00:00Z",
    text: FRAGE,
    werkzeuge: [],
    vorschlaege: [],
    eingabe_token: null,
    ausgabe_token: null,
  },
  {
    id: "b1111111-2222-4333-8444-555555555555",
    rolle: "modell",
    stand: "abgebrochen",
    angelegt_am: "2026-12-24T10:00:05Z",
    text: "Sie beträgt **862,34 €**.",
    werkzeuge: ["berechnung", "vorschlag_zahlung"],
    vorschlaege: ["c1111111-2222-4333-8444-555555555555"],
    eingabe_token: 1200,
    ausgabe_token: 34,
  },
];
const BEGINN: ChatEreignis = { art: "beginn", gespraech_id: GESPRAECH, nachricht_id: ID };
const ENDE: ChatEreignis = {
  art: "ende",
  stand: "vollstaendig",
  nachricht_id: ID,
  eingabe_token: 1500,
  ausgabe_token: 20,
  meldung: null,
};

const kodiert = new TextEncoder();
const block = (e: ChatEreignis) => `data: ${JSON.stringify(e)}\n\n`;

/** Datenstrom, den der Test Stück für Stück füllt; ``abgebrochen`` meldet das Schließen. */
function strom() {
  let steuerung!: ReadableStreamDefaultController<Uint8Array>;
  const abgebrochen = vi.fn();
  const koerper = new ReadableStream<Uint8Array>({
    start: (c) => {
      steuerung = c;
    },
    cancel: abgebrochen,
  });
  return {
    antwort: new Response(koerper, { headers: { "Content-Type": "text/event-stream" } }),
    schreibe: (...ereignisse: ChatEreignis[]) =>
      steuerung.enqueue(kodiert.encode(ereignisse.map(block).join(""))),
    schliesse: () => steuerung.close(),
  };
}

/** Wie bildeApiNach, aber der Datenstrom geht unkopiert zurück und endet mit dem Abbruch. */
function mitStrom(antwort: Response, stand: Schemas["ChatStand"] = STAND) {
  const attrappe = bildeApiNach({ [PFAD]: stand, [`${PFAD}/${GESPRAECH}`]: NACHRICHTEN });
  const sonst = attrappe.getMockImplementation()!;
  let signal: AbortSignal | null = null;
  attrappe.mockImplementation((anfrage: Request) => {
    if (anfrage.method !== "POST") return sonst(anfrage);
    signal = anfrage.signal;
    return Promise.resolve(antwort);
  });
  return { attrappe, abgebrochen: () => signal?.aborted ?? false };
}

async function frage(text = FRAGE) {
  fireEvent.change(await screen.findByLabelText("Nachricht"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Senden" }));
}

function stelleBreiteNach(breit: boolean) {
  vi.stubGlobal("matchMedia", () => ({
    matches: breit,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("lies", () => {
  it("setzt geteilte Blöcke und Zeichen zusammen und überspringt Lebenszeichen", async () => {
    const bytes = kodiert.encode(
      `${block(BEGINN)}: wartet\n\n${block({ art: "text", text: "Größe 5 €" })}`,
    );
    const koerper = new ReadableStream<Uint8Array>({
      start(c) {
        for (const byte of bytes) c.enqueue(new Uint8Array([byte]));
        c.close();
      },
    });
    const gelesen: ChatEreignis[] = [];
    for await (const e of lies<ChatEreignis>(koerper)) gelesen.push(e);
    expect(gelesen).toEqual([BEGINN, { art: "text", text: "Größe 5 €" }]);
  });
});

describe("Chat", () => {
  it("verbindet beim Öffnen nur mit dem eigenen Server und setzt den Fokus in den Chat", async () => {
    const attrappe = bildeApiNach({ [PFAD]: STAND });
    const { container } = render(<Chat akteId={ID} schliessen={() => undefined} />);
    await screen.findByLabelText("Nachricht");
    expect(anfragen(attrappe).map((a) => a.method)).toEqual(["GET"]);
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Chat zur Akte" }));
    expect(screen.getByText("Modell: modell-x")).toBeDefined();
    expect(screen.getByText("Keine Rechtsberatung.")).toBeDefined();
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt ohne Einrichtung einen Hinweis mit Link zu „Zugang“ und kein Feld", async () => {
    bildeApiNach({ [PFAD]: { ...STAND, eingerichtet: false, modell: null } });
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    const link = await screen.findByRole("link", { name: "Zugang" });
    expect(link.getAttribute("href")).toBe("#/zugang");
    expect(screen.queryByLabelText("Nachricht")).toBeNull();
  });

  it("zeigt ohne Erlaubnis den Verlauf, aber kein Feld", async () => {
    bildeApiNach({
      [PFAD]: { ...MIT_GESPRAECH, erlaubt: false },
      [`${PFAD}/${GESPRAECH}`]: NACHRICHTEN,
    });
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    expect(await screen.findByText("862,34 €")).toBeDefined();
    expect(screen.getByText(/hat nicht erlaubt, dass andere/)).toBeDefined();
    expect(screen.queryByLabelText("Nachricht")).toBeNull();
  });

  it("zeigt das jüngste Gespräch mit Abfragen, Vorschlägen und Verbrauch", async () => {
    bildeApiNach({ [PFAD]: MIT_GESPRAECH, [`${PFAD}/${GESPRAECH}`]: NACHRICHTEN });
    const { container } = render(<Chat akteId={ID} schliessen={() => undefined} />);
    expect((await screen.findByText("862,34 €")).tagName).toBe("STRONG");
    expect(screen.getByText("Abgebrochen.")).toBeDefined();
    expect(screen.getByText(/Abgefragt: Berechnung/).textContent).toBe(
      "Abgefragt: BerechnungToken laut Anbieter: 1.200 Eingabe, 34 Ausgabe",
    );
    expect(screen.getByRole("link", { name: "Vorschlag ansehen" }).getAttribute("href")).toBe(
      "#/vorschlaege",
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt die Antwort, so wie sie einläuft", async () => {
    const s = strom();
    const { attrappe } = mitStrom(s.antwort);
    const { container } = render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    expect(await screen.findByText("Das Modell arbeitet …")).toBeDefined();
    s.schreibe(BEGINN, { art: "werkzeug", name: "berechnung" }, { art: "text", text: "Sie " });
    expect(await screen.findByText("Sie")).toBeDefined();
    expect(screen.getByRole("status").textContent).toBe("Abgefragt: Berechnung.");
    expect(screen.queryByRole("button", { name: "Senden" })).toBeNull();
    s.schreibe(
      { art: "text", text: "beträgt 862,34 €." },
      { art: "vorschlag", vorschlag_id: ID },
      ENDE,
    );
    expect(await screen.findByText("Sie beträgt 862,34 €.")).toBeDefined();
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe("Die Antwort ist fertig."),
    );
    expect(screen.getByText(/1\.500 Eingabe, 20 Ausgabe/)).toBeDefined();
    expect(screen.getByRole("link", { name: "Vorschlag ansehen" })).toBeDefined();
    expect(document.activeElement).toBe(screen.getByLabelText("Nachricht"));
    const gesendet = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(new URL(gesendet.url).pathname).toBe(`${PFAD}/nachrichten`);
    expect(await gesendet.json()).toEqual({ text: FRAGE, gespraech_id: null });
    expect(await barrieren(container)).toEqual([]);
  });

  it("sendet mit Strg und Eingabetaste, nicht mit der Eingabetaste allein", async () => {
    const s = strom();
    const { attrappe } = mitStrom(s.antwort);
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    const feld = await screen.findByLabelText("Nachricht");
    const gesendet = () => anfragen(attrappe).filter((a) => a.method === "POST").length;
    fireEvent.keyDown(feld, { key: "Enter", ctrlKey: true });
    fireEvent.change(feld, { target: { value: FRAGE } });
    fireEvent.keyDown(feld, { key: "Enter" });
    expect(gesendet()).toBe(0);
    fireEvent.keyDown(feld, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(gesendet()).toBe(1));
  });

  it("bricht auf Knopfdruck ab und behält, was schon da ist", async () => {
    const s = strom();
    const { abgebrochen } = mitStrom(s.antwort);
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    s.schreibe(BEGINN, { art: "text", text: "Halb" });
    await screen.findByText("Halb");
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(abgebrochen()).toBe(true);
    // Der Browser beendet den Körper mit einem Fehler; hier schließt ihn der Test.
    s.schliesse();
    expect(await screen.findByText(/^Abgebrochen/)).toBeDefined();
    expect(screen.getByText("Halb")).toBeDefined();
    expect(screen.getByRole("button", { name: "Senden" })).toBeDefined();
  });

  it("beendet die laufende Antwort beim Schließen des Chats", async () => {
    const s = strom();
    const { abgebrochen } = mitStrom(s.antwort);
    const { unmount } = render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    await screen.findByText("Das Modell arbeitet …");
    unmount();
    expect(abgebrochen()).toBe(true);
  });

  it("sagt, wenn die Verbindung mitten in der Antwort endet", async () => {
    const s = strom();
    mitStrom(s.antwort);
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    s.schreibe(BEGINN);
    s.schliesse();
    expect(await screen.findByText(`Abgebrochen: ${UNTERBROCHEN}`)).toBeDefined();
  });

  it("zeigt Fehler des Anbieters an der Antwort", async () => {
    const s = strom();
    mitStrom(s.antwort);
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    s.schreibe(BEGINN, {
      ...ENDE,
      stand: "fehlgeschlagen",
      nachricht_id: null,
      meldung: "Der Anbieter nimmt den API-Schlüssel nicht an.",
    });
    const meldung = await screen.findByText(/^Fehlgeschlagen: Der Anbieter nimmt/);
    expect(meldung.textContent).toContain("Diese Antwort steht nicht im Verlauf.");
  });

  it("gibt den Text zurück, wenn der Server die Nachricht nicht annimmt", async () => {
    const abgelehnt = new Response(JSON.stringify({ detail: "Es läuft noch eine Antwort." }), {
      status: 409,
      headers: { "Content-Type": "application/json" },
    });
    mitStrom(abgelehnt);
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    await frage();
    expect((await screen.findByRole("alert")).textContent).toContain("Es läuft noch eine Antwort.");
    expect((screen.getByLabelText("Nachricht") as HTMLTextAreaElement).value).toBe(FRAGE);
    expect(screen.queryByRole("listitem")).toBeNull();
  });

  it("löscht ein Gespräch erst nach Rückfrage und beginnt ein neues", async () => {
    const attrappe = bildeApiNach({
      [PFAD]: MIT_GESPRAECH,
      [`${PFAD}/${GESPRAECH}`]: NACHRICHTEN,
      [`DELETE ${PFAD}/${GESPRAECH}`]: new Response(null, { status: 204 }),
    });
    render(<Chat akteId={ID} schliessen={() => undefined} />);
    await screen.findByText("862,34 €");
    fireEvent.click(screen.getByRole("button", { name: "Gespräch löschen" }));
    const geloescht = () => anfragen(attrappe).some((a) => a.method === "DELETE");
    expect(geloescht()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() => expect(geloescht()).toBe(true));
    await waitFor(() => expect(screen.queryByText("862,34 €")).toBeNull());
    expect((screen.getByLabelText("Gespräch") as HTMLSelectElement).value).toBe("");
  });
});

describe("Chat an der Akte", () => {
  const akte = `/api/verbindlichkeiten/akten/${ID}`;

  it("öffnet auf breiten Fenstern neben der Akte und bleibt beim Wechsel der Reiter offen", async () => {
    stelleBreiteNach(true);
    bildeApiNach({ [akte]: DETAIL, [PFAD]: STAND });
    const { container, rerender } = render(<Akte id={ID} />);
    const knopf = await screen.findByRole("button", { name: "Chat zur Akte" });
    expect(knopf.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(knopf);
    const chat = await screen.findByRole("region", { name: "Chat zur Akte" });
    expect(knopf.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("heading", { level: 1, name: "Muster Inkasso" })).toBeDefined();
    rerender(<Akte id={ID} reiter="notizen" />);
    expect(screen.getByRole("region", { name: "Chat zur Akte" })).toBe(chat);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(chat).getByRole("button", { name: "Schließen" }));
    expect(screen.queryByRole("region", { name: "Chat zur Akte" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(knopf));
  });

  it("ist auf schmalen Fenstern eine eigene Ansicht mit eigener Adresse", async () => {
    stelleBreiteNach(false);
    bildeApiNach({ [akte]: DETAIL, [PFAD]: STAND });
    const { container, rerender } = render(<Akte id={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Chat zur Akte" }));
    expect(window.location.hash).toBe(`#/akten/${ID}/chat`);
    rerender(<Akte id={ID} chat />);
    const chat = await screen.findByRole("region", { name: "Chat zur Akte" });
    // Statt der Akte steht nur ihr Name da, als Überschrift und Weg zurück.
    expect(container.querySelector(".fm-aktenkopf")).toBeNull();
    const name = screen.getByRole("heading", { level: 1, name: "Muster Inkasso" });
    expect(within(name).getByRole("link").getAttribute("href")).toBe(`#/akten/${ID}`);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(chat).getByRole("button", { name: "Schließen" }));
    expect(window.location.hash).toBe(`#/akten/${ID}`);
    rerender(<Akte id={ID} />);
    expect(screen.queryByRole("region", { name: "Chat zur Akte" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1 })).toBeDefined();
  });
});

describe("SprachmodellErlaubnis", () => {
  const person = (name: string) => ({ id: name, anmeldename: name, ich: name === "erika" });
  const NAME = "Andere dürfen diese Akte mit einem Sprachmodell besprechen";

  it("erscheint nur bei mehreren Personen", async () => {
    const attrappe = bildeApiNach({ "/api/benutzer": [person("erika")] });
    render(<SprachmodellErlaubnis akteId={ID} wert={false} fertig={() => undefined} />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    expect(screen.queryByLabelText(NAME)).toBeNull();
  });

  it("schaltet die Erlaubnis um", async () => {
    const attrappe = bildeApiNach({
      "/api/benutzer": [person("erika"), person("jonas")],
      [`PUT /api/verbindlichkeiten/akten/${ID}/sprachmodell`]: new Response(null, { status: 204 }),
    });
    const fertig = vi.fn();
    const { container } = render(<SprachmodellErlaubnis akteId={ID} wert={false} fertig={fertig} />);
    const feld = await screen.findByLabelText(NAME);
    expect((feld as HTMLInputElement).checked).toBe(false);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(feld);
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    expect(await anfragen(attrappe).at(-1)!.json()).toEqual({ andere: true });
  });
});
