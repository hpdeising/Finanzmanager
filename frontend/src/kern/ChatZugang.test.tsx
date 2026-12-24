// SPDX-License-Identifier: AGPL-3.0-or-later
// Einrichtung des Chats auf der Seite „Zugang“ (E-66, M9d). Schlüssel und Modelle sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { ChatZugang } from "./ChatZugang";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AUS = {
  eingerichtet: false,
  feste_adressen: [
    { anbieter: "anthropic", adresse: "https://api.anthropic.example" },
    { anbieter: "google", adresse: "https://google.example/v1" },
    { anbieter: "mistral", adresse: "https://mistral.example/v1" },
    { anbieter: "openai", adresse: "https://openai.example/v1" },
  ],
};
const AN = {
  ...AUS,
  eingerichtet: true,
  anbieter: "openai",
  schluessel_gespeichert: true,
  modell: null,
  denkaufwand: null,
  seit: "2026-12-24T08:30:00Z",
};
const MODELLE = [
  { kennung: "modell-a", name: "Modell A", stufen: ["low", "high"], standard: "low" },
  { kennung: "modell-b", name: "modell-b", stufen: [], standard: null },
  { kennung: "modell-c", name: "modell-c", stufen: null, standard: null },
];
const STAND = "GET /api/zugang/chat";

function setze(beschriftung: string, wert: string) {
  fireEvent.change(screen.getByLabelText(beschriftung), { target: { value: wert } });
}

function knopf(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name });
}

function gesendet(attrappe: ReturnType<typeof bildeApiNach>, methode: string) {
  return anfragen(attrappe).filter((a) => a.method === methode);
}

async function mitModellen(antworten: Record<string, unknown> = {}) {
  const attrappe = bildeApiNach({
    [STAND]: AN,
    "POST /api/zugang/chat/modelle": MODELLE,
    ...antworten,
  });
  render(<ChatZugang />);
  await screen.findByText("noch keines gewählt");
  fireEvent.click(knopf("Modelle beim Anbieter laden"));
  await screen.findByLabelText("Modell");
  return attrappe;
}

describe("ChatZugang", () => {
  it("ist aus und nennt vor dem Einschalten Daten, Adresse und Alternative", async () => {
    const attrappe = bildeApiNach({ [STAND]: AUS });
    const { container } = render(<ChatZugang />);
    expect(await screen.findByText("Der Chat ist aus.")).toBeTruthy();
    const auswahl = screen.getByLabelText("Anbieter") as HTMLSelectElement;
    expect(auswahl.value).toBe("");
    expect([...auswahl.options].map((o) => o.text)).toEqual([
      "Bitte wählen",
      "Anthropic",
      "Google",
      "Mistral",
      "OpenAI",
      "Anderer Anbieter oder eigener Rechner",
    ]);
    setze("Anbieter", "mistral");
    const hinweis = screen.getByRole("note").textContent ?? "";
    expect(hinweis).toContain("deine Nachrichten");
    expect(hinweis).toContain("https://mistral.example/v1");
    expect(hinweis).toContain("Es gelten seine Bedingungen");
    expect(hinweis).toContain("auf deinem eigenen Rechner");
    expect(anfragen(attrappe)).toHaveLength(1); // nur der Stand, keine Verbindung zum Anbieter
    expect(await barrieren(container)).toEqual([]);
  });

  it("schaltet mit dem Passwort ein und behält den Schlüssel nicht", async () => {
    const attrappe = bildeApiNach({ [STAND]: AUS, "PUT /api/zugang/chat": AN });
    render(<ChatZugang />);
    await screen.findByText("Der Chat ist aus.");
    setze("Anbieter", "openai");
    setze("API-Schlüssel", "erfundener-schluessel");
    setze("Dein Passwort für den Finanzmanager", "Kartoffelsalat-42");
    fireEvent.click(knopf("Chat einschalten"));
    await screen.findByText("Der Chat ist eingeschaltet. Wähle jetzt ein Modell.");
    expect(JSON.parse(await gesendet(attrappe, "PUT")[0]!.text())).toEqual({
      passwort: "Kartoffelsalat-42",
      anbieter: "openai",
      adresse: null,
      schluessel: "erfundener-schluessel",
    });
    fireEvent.click(knopf("Anbieter oder Schlüssel ändern"));
    expect((screen.getByLabelText("API-Schlüssel") as HTMLInputElement).value).toBe("");
    expect(knopf("Verbindung prüfen").disabled).toBe(true); // noch kein Modell
  });

  it("verlangt beim eigenen Rechner die Adresse, aber keinen Schlüssel", async () => {
    const attrappe = bildeApiNach({ [STAND]: AUS, "PUT /api/zugang/chat": AN });
    const { container } = render(<ChatZugang />);
    await screen.findByText("Der Chat ist aus.");
    setze("Anbieter", "anderer");
    setze("Adresse", "http://host.docker.internal:11434/v1");
    expect(screen.getByRole("note").textContent).toContain("host.docker.internal");
    expect((screen.getByLabelText("API-Schlüssel (optional)") as HTMLInputElement).required).toBe(
      false,
    );
    expect(await barrieren(container)).toEqual([]);
    setze("Dein Passwort für den Finanzmanager", "Kartoffelsalat-42");
    fireEvent.click(knopf("Chat einschalten"));
    await waitFor(() => expect(gesendet(attrappe, "PUT")).toHaveLength(1));
    expect(JSON.parse(await gesendet(attrappe, "PUT")[0]!.text())).toMatchObject({
      anbieter: "anderer",
      adresse: "http://host.docker.internal:11434/v1",
      schluessel: null,
    });
  });

  it("zeigt ein falsches Passwort als Fehler und bleibt aus", async () => {
    bildeApiNach({
      [STAND]: AUS,
      "PUT /api/zugang/chat": new Response(
        JSON.stringify({ detail: "Das Passwort ist nicht richtig." }),
        { status: 403, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<ChatZugang />);
    await screen.findByText("Der Chat ist aus.");
    setze("Anbieter", "openai");
    setze("API-Schlüssel", "erfundener-schluessel");
    setze("Dein Passwort für den Finanzmanager", "falsch");
    fireEvent.click(knopf("Chat einschalten"));
    expect((await screen.findByRole("alert")).textContent).toContain("nicht richtig");
    expect(screen.getByText("Der Chat ist aus.")).toBeTruthy();
  });

  it("lädt Modelle auf Knopfdruck und bietet die Stufen des Anbieters an", async () => {
    const neu = { ...AN, modell: "modell-a", denkaufwand: "high" };
    const attrappe = await mitModellen({ "PUT /api/zugang/chat/modell": neu });
    setze("Modell", "modell-a");
    const stufen = screen.getByLabelText("Denkaufwand") as HTMLSelectElement;
    expect([...stufen.options].map((o) => o.text)).toEqual([
      "Standard des Anbieters (low)",
      "low",
      "high",
    ]);
    setze("Denkaufwand", "high");
    expect(await barrieren(document.body.firstElementChild!)).toEqual([]);
    fireEvent.click(knopf("Modell speichern"));
    await screen.findByText("Modell und Denkaufwand sind gespeichert.");
    expect(JSON.parse(await gesendet(attrappe, "PUT")[0]!.text())).toEqual({
      modell: "modell-a",
      denkaufwand: "high",
      antwort_hoechstens: null,
    });
    expect(knopf("Verbindung prüfen").disabled).toBe(false);
  });

  it("unterscheidet nicht einstellbaren und unbekannten Denkaufwand", async () => {
    await mitModellen();
    setze("Modell", "modell-b");
    expect(screen.getByText(/lässt sich der Denkaufwand nicht einstellen/)).toBeTruthy();
    setze("Modell", "modell-c");
    expect((screen.getByLabelText("Denkaufwand (optional)") as HTMLInputElement).type).toBe("text");
  });

  it("nimmt ohne Liste den Namen des Modells an", async () => {
    const attrappe = bildeApiNach({
      [STAND]: AN,
      "POST /api/zugang/chat/modelle": [],
      "PUT /api/zugang/chat/modell": { ...AN, modell: "eigenes-modell" },
    });
    render(<ChatZugang />);
    await screen.findByText("noch keines gewählt");
    fireEvent.click(knopf("Modelle beim Anbieter laden"));
    expect((await screen.findByRole("alert")).textContent).toContain("nennt keine Modelle");
    setze("Name des Modells", "eigenes-modell");
    fireEvent.click(knopf("Modell speichern"));
    await waitFor(() => expect(gesendet(attrappe, "PUT")).toHaveLength(1));
    expect(JSON.parse(await gesendet(attrappe, "PUT")[0]!.text())).toMatchObject({
      modell: "eigenes-modell",
      denkaufwand: null,
    });
  });

  it("prüft die Verbindung und zeigt Fehler in Worten", async () => {
    bildeApiNach({
      [STAND]: { ...AN, modell: "modell-a" },
      "POST /api/zugang/chat/pruefung": new Response(
        JSON.stringify({ detail: "Der Anbieter nimmt den API-Schlüssel nicht an." }),
        { status: 502, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<ChatZugang />);
    await screen.findByText("modell-a");
    fireEvent.click(knopf("Verbindung prüfen"));
    expect((await screen.findByRole("alert")).textContent).toContain("nimmt den API-Schlüssel nicht");
  });

  it("meldet eine gelungene Prüfung", async () => {
    bildeApiNach({
      [STAND]: { ...AN, modell: "modell-a" },
      "POST /api/zugang/chat/pruefung": new Response(null, { status: 204 }),
    });
    render(<ChatZugang />);
    await screen.findByText("modell-a");
    fireEvent.click(knopf("Verbindung prüfen"));
    expect(await screen.findByText(/Die Verbindung steht/)).toBeTruthy();
  });

  it("entfernt Schlüssel und Einstellungen", async () => {
    bildeApiNach({
      [STAND]: AN,
      "DELETE /api/zugang/chat": new Response(null, { status: 204 }),
    });
    render(<ChatZugang />);
    await screen.findByText("noch keines gewählt");
    fireEvent.click(knopf("Chat ausschalten und Schlüssel entfernen"));
    expect(await screen.findByText("Der Chat ist aus.")).toBeTruthy();
    expect((screen.getByLabelText("Anbieter") as HTMLSelectElement).value).toBe("");
  });
});
