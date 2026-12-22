// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import { api, setzeCsrfToken } from "./kern/api/client";
import { WARTEN_HOECHSTENS } from "./kern/dashboard/bausteine";
import { NACH_DEM_UPDATE } from "./kern/Wiederherstellung";
import { DETAIL, ID } from "./module/verbindlichkeiten/testakte";
import { anfragen, bildeApiNach } from "./testhilfen";

afterEach(() => {
  cleanup();
  setzeCsrfToken(null);
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.location.hash = "";
});

const ANGEMELDET = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "erika",
  csrf_token: "c".repeat(64),
};
const SCHLUESSEL = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567";
const AUFTRAG = "0b5f3c2e-6a1d-4c8e-9f7a-2d4e6b8a0c1f";
const STAND = `/api/sicherungsauftraege/${AUFTRAG}`;
const DATEI = "finanzmanager-20261208T213000Z.sicherung";
const ALTE_SICHERUNGEN =
  "Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige Wiederherstellungsschlüssel.";

function sicherungsHinweis(): HTMLElement | null {
  return screen.queryByText((_, element) =>
    Boolean(
      element?.matches(".kern-alert__body p") && element.textContent?.includes(ALTE_SICHERUNGEN),
    ),
  );
}

describe("App", () => {
  it("öffnet jeden Reiter der Akte unter seiner Adresse (Entwurf vom 21.12.2026)", async () => {
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
    });
    window.location.hash = `#/akten/${ID}/forderung`;
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bestandteile" })).toBeTruthy();
    const aktuell = () =>
      screen
        .getByRole("navigation", { name: "Bereiche der Akte" })
        .querySelector('[aria-current="page"]')?.textContent;
    expect(aktuell()).toBe("Forderung");
    window.location.hash = `#/akten/${ID}/einstellungen`;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByRole("heading", { name: "Akte löschen" })).toBeTruthy();
    expect(aktuell()).toBe("Einstellungen");
    // Der Überblick behält die bisherige Adresse der Akte.
    window.location.hash = `#/akten/${ID}`;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await waitFor(() => expect(aktuell()).toBe("Überblick"));
    expect(screen.queryByRole("heading", { name: "Akte löschen" })).toBeNull();
  });

  it("leitet die alte Adresse der Chronik auf den Verlauf, ohne Eintrag zum Zurückgehen", async () => {
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`POST /api/verbindlichkeiten/akten/${ID}/chronik`]: [],
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const ersetze = vi.spyOn(window.location, "replace").mockImplementation((ziel) => {
      window.location.hash = String(ziel);
    });
    window.location.hash = `#/akten/${ID}/chronik`;
    render(<App />);
    await waitFor(() => expect(ersetze).toHaveBeenCalledWith(`#/akten/${ID}/verlauf`));
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByRole("heading", { name: "Verlauf", level: 2 })).toBeTruthy();
  });

  it("richtet vor allem anderen den Haushalt ein", async () => {
    bildeApiNach({ "/api/sitzung": { eingerichtet: false, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Willkommen" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Akten" })).toBeNull();
  });

  it("löscht beim ersten Laden den im Browser gemerkten Absender (E-47)", async () => {
    window.localStorage.setItem("finanzmanager.schreiben.absender", '{"name":"Erika"}');
    bildeApiNach({ "/api/sitzung": { eingerichtet: true, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    expect(window.localStorage.getItem("finanzmanager.schreiben.absender")).toBeNull();
  });

  it("verlangt die Anmeldung, wenn keine Sitzung besteht", async () => {
    bildeApiNach({ "/api/sitzung": { eingerichtet: true, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Abmelden" })).toBeNull();
  });

  it("zeigt die Lizenzen auch ohne Anmeldung", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: true, angemeldet: false },
      "/api/lizenzen": [],
    });
    window.location.hash = "#/lizenzen";
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Lizenzen" })).toBeTruthy();
  });

  it("meldet ab und zeigt wieder die Anmeldung", async () => {
    const attrappe = bildeApiNach({
      "/api/sitzung": ANGEMELDET,
      "POST /api/abmeldung": new Response(null, { status: 204 }),
    });
    render(<App />);
    expect(await screen.findByText("Angemeldet als erika")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Abmelden" }));
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    const abmeldung = anfragen(attrappe).find((a) => a.method === "POST");
    expect(abmeldung!.headers.get("X-CSRF-Token")).toBe(ANGEMELDET.csrf_token);
  });

  it("zeigt nach der Einrichtung nur den Wiederherstellungsschlüssel, bis er bestätigt ist", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: false, angemeldet: false },
      "POST /api/haushalt": {
        ...ANGEMELDET,
        wiederherstellung_bestaetigt: false,
        wiederherstellungsschluessel: SCHLUESSEL,
      },
      "POST /api/zugang/wiederherstellungsschluessel/bestaetigung": { sicherungsauftrag: AUFTRAG },
      [STAND]: { id: AUFTRAG, status: "laeuft", datei: null, fehler: null },
      "/api/dashboard": [],
    });
    window.location.hash = "#/akten";
    render(<App />);
    await screen.findByRole("heading", { name: "Willkommen" });
    fireEvent.change(screen.getByLabelText("Einmalcode"), { target: { value: "KXRT-4M9P-ZW7Q" } });
    fireEvent.change(screen.getByLabelText("Bundesland"), { target: { value: "SH" } });
    fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
    for (const feld of ["Passwort", "Passwort wiederholen"]) {
      fireEvent.change(screen.getByLabelText(feld), { target: { value: "Kartoffelsalat-42" } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Haushalt einrichten" }));
    expect(await screen.findByText(SCHLUESSEL)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Akten" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Schlüssel zur Bestätigung eingeben"), {
      target: { value: SCHLUESSEL },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sicherung bestätigen" }));
    await waitFor(() => expect(screen.queryByText(SCHLUESSEL)).toBeNull());
    // Vor der ersten Sicherung gibt es keine ältere, die nur das damalige Geheimnis öffnet.
    expect(sicherungsHinweis()).toBeNull();
  });

  it("verlangt einen neuen Schlüssel, wenn die Sicherung nach dem Neuladen offen ist", async () => {
    bildeApiNach({ "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: false } });
    render(<App />);
    expect(
      await screen.findByRole("button", { name: "Neuen Wiederherstellungsschlüssel erzeugen" }),
    ).toBeTruthy();
    // Ohne bestätigten Schlüssel kein normales Arbeiten: in der Navigation nur „Abmelden“.
    for (const name of ["Übersicht", "Akten", "Import", "Haushalt", "Zugang"]) {
      expect(screen.queryByRole("link", { name })).toBeNull();
    }
    expect(screen.getByRole("button", { name: "Abmelden" })).toBeTruthy();
  });

  it("ersetzt bei der ersten Anmeldung nach dem Update den Schlüssel und erzwingt die Bestätigung", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: true, angemeldet: false },
      "POST /api/anmeldung": {
        ...ANGEMELDET,
        wiederherstellung_bestaetigt: false,
        wiederherstellungsschluessel: SCHLUESSEL,
        schluessel_umgestellt: true,
      },
      "POST /api/zugang/wiederherstellungsschluessel/bestaetigung": { sicherungsauftrag: AUFTRAG },
      [STAND]: { id: AUFTRAG, status: "laeuft", datei: null, fehler: null },
      "/api/dashboard": [],
    });
    render(<App />);
    await screen.findByRole("heading", { name: "Anmelden" });
    fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
    fireEvent.change(screen.getByLabelText("Passwort"), { target: { value: "Kartoffelsalat-42" } });
    fireEvent.click(screen.getByRole("button", { name: "Anmelden" }));
    expect(await screen.findByText(SCHLUESSEL)).toBeTruthy();
    expect(screen.getByText(NACH_DEM_UPDATE)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Akten" })).toBeNull();
    // Auch eine andere Adresse führt bis zur Bestätigung nur hierher.
    window.location.hash = "#/akten";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await waitFor(() => expect(screen.getByText(SCHLUESSEL)).toBeTruthy());
    expect(screen.queryByRole("heading", { name: "Akten" })).toBeNull();
    window.location.hash = "#/";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    fireEvent.change(screen.getByLabelText("Schlüssel zur Bestätigung eingeben"), {
      target: { value: SCHLUESSEL },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sicherung bestätigen" }));
    // Danach entsteht sofort eine Sicherung, die der neue Schlüssel öffnet (E-56).
    await waitFor(() =>
      expect(sicherungsHinweis()?.textContent).toContain(
        "Der Finanzmanager legt jetzt eine neue Sicherung an.",
      ),
    );
    expect(screen.queryByText(NACH_DEM_UPDATE)).toBeNull();
    expect(screen.getByRole("link", { name: "Akten" })).toBeTruthy();
  });

  it("nimmt eine Einladung an und zeigt danach nur den Wiederherstellungsschlüssel", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: true, angemeldet: false },
      "POST /api/einladung/annahme": {
        ...ANGEMELDET,
        anmeldename: "jonas",
        wiederherstellung_bestaetigt: false,
        wiederherstellungsschluessel: SCHLUESSEL,
        sicherungsauftrag: AUFTRAG,
      },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "Einladung annehmen" }));
    expect(await screen.findByRole("heading", { name: "Einladung annehmen" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Einladungscode"), {
      target: { value: "QW7R-T2ZK-9PXM" },
    });
    fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "jonas" } });
    for (const feld of ["Passwort", "Passwort wiederholen"]) {
      fireEvent.change(screen.getByLabelText(feld), { target: { value: "Bratkartoffeln-mit-Ei" } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Zugang anlegen" }));
    expect(await screen.findByText(SCHLUESSEL)).toBeTruthy();
    expect(screen.getByText("Angemeldet als jonas")).toBeTruthy();
    // Der erste Schlüssel ersetzt keinen bisherigen.
    expect(screen.queryByText(NACH_DEM_UPDATE)).toBeNull();
    expect(window.location.hash).toBe("#/");
  });

  it("zeigt den Haushalt über die Navigation", async () => {
    const erika = {
      id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
      anmeldename: "erika",
      verwalter: true,
      ich: true,
    };
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "/api/dashboard": [],
      "/api/haushalt": { betriebsart: "einzel", bundesland: "SH" },
      "/api/benutzer": [erika],
      "/api/einladungen": [],
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "Haushalt" }));
    expect(await screen.findByRole("heading", { name: "Betriebsart: Eine Person" })).toBeTruthy();
  });

  it("setzt einen offenen Schlüsselwechsel fort und legt danach eine Sicherung an (E-52)", async () => {
    const attrappe = bildeApiNach({
      "/api/sitzung": {
        ...ANGEMELDET,
        wiederherstellung_bestaetigt: true,
        schluesselwechsel_laeuft: true,
      },
      "/api/dashboard": [],
      "POST /api/schluesselwechsel/abschnitt": {
        laeuft: false,
        offene_dokumente: 0,
        offene_texte: 0,
        sicherungsauftrag: AUFTRAG,
      },
      [STAND]: { id: AUFTRAG, status: "fertig", datei: DATEI, fehler: null },
    });
    render(<App />);
    await waitFor(() => expect(sicherungsHinweis()?.textContent).toContain(DATEI));
    expect(screen.queryByRole("region", { name: "Schlüsselwechsel" })).toBeNull();
    const abschnitte = anfragen(attrappe).filter(
      (a) => new URL(a.url).pathname === "/api/schluesselwechsel/abschnitt",
    );
    expect(abschnitte).toHaveLength(1);
  });

  it("treibt nach dem Entfernen einer Person den Schlüsselwechsel über jeder Seite an", async () => {
    const erika = {
      id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
      anmeldename: "erika",
      verwalter: true,
      ich: true,
    };
    const jonas = { ...erika, id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c", anmeldename: "jonas" };
    const attrappe = bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "/api/dashboard": [],
      "/api/haushalt": { betriebsart: "haushalt_getrennt", bundesland: "SH" },
      "/api/benutzer": [erika, { ...jonas, ich: false, verwalter: false }],
      "/api/einladungen": [],
      "/api/verbindlichkeiten/entfernte-akten": [],
      [`POST /api/benutzer/${jonas.id}/entfernung`]: {
        laeuft: true,
        offene_dokumente: 2,
        offene_texte: 0,
        sicherungsauftrag: null,
      },
      "POST /api/schluesselwechsel/abschnitt": {
        laeuft: true,
        offene_dokumente: 2,
        offene_texte: 0,
        sicherungsauftrag: null,
      },
    });
    window.location.hash = "#/haushalt";
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas entfernen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig entfernen" }));
    const anzeige = await screen.findByRole("region", { name: "Schlüsselwechsel" });
    await waitFor(() => expect(anzeige.textContent).toContain("Noch 2 Dokumente."));
    window.location.hash = "#/";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByRole("heading", { name: "Übersicht" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Schlüsselwechsel" })).toBeTruthy();
    expect(
      anfragen(attrappe).some(
        (a) => new URL(a.url).pathname === "/api/schluesselwechsel/abschnitt",
      ),
    ).toBe(true);
  });

  it("nimmt das Banner zur Rückkehr sofort weg, wenn der Verwalter die Person behält", async () => {
    const erika = {
      id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
      anmeldename: "erika",
      verwalter: true,
      ich: true,
      zurueckgekehrt: false,
    };
    const jonas = { ...erika, id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c", anmeldename: "jonas" };
    let behalten = false;
    const attrappe = bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "/api/dashboard": [],
      "/api/haushalt": { betriebsart: "haushalt_gemeinsam", bundesland: "SH" },
      get "/api/benutzer"() {
        return [erika, { ...jonas, ich: false, verwalter: false, zurueckgekehrt: !behalten }];
      },
      "/api/einladungen": [],
      "/api/verbindlichkeiten/entfernte-akten": [],
      get [`POST /api/benutzer/${jonas.id}/behalten`]() {
        behalten = true;
        return new Response(null, { status: 204 });
      },
    });
    window.location.hash = "#/haushalt";
    render(<App />);
    expect(await screen.findByRole("region", { name: "Zurückgekehrte Personen" })).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "jonas behalten" }));
    fireEvent.click(screen.getByRole("button", { name: "Behalten" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Zurückgekehrte Personen" })).toBeNull(),
    );
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toHaveLength(1);
  });

  it("setzt das Passwort mit dem Wiederherstellungsschlüssel zurück", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: true, angemeldet: false },
      "POST /api/passwort-vergessen": {
        ...ANGEMELDET,
        wiederherstellung_bestaetigt: true,
        sicherungsauftrag: AUFTRAG,
      },
      [STAND]: {
        id: AUFTRAG,
        status: "fehlgeschlagen",
        datei: null,
        fehler: "Das Ziel ist kein Verzeichnis.",
      },
      "/api/dashboard": [],
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "Passwort vergessen?" }));
    expect(await screen.findByRole("heading", { name: "Passwort vergessen" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
    fireEvent.change(screen.getByLabelText("Wiederherstellungsschlüssel"), {
      target: { value: SCHLUESSEL },
    });
    for (const feld of ["Neues Passwort", "Neues Passwort wiederholen"]) {
      fireEvent.change(screen.getByLabelText(feld), { target: { value: "Bratkartoffeln-mit-Ei" } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Passwort neu setzen" }));
    expect(await screen.findByText("Angemeldet als erika")).toBeTruthy();
    expect(window.location.hash).toBe("#/");
    await waitFor(() => expect(sicherungsHinweis()?.textContent).toContain("./sichern.sh"));
    expect(sicherungsHinweis()?.textContent).toContain("Das Ziel ist kein Verzeichnis.");
  });

  it("legt nach einem neuen Passwort eine neue Sicherung an und zeigt sie, bis der Hinweis geschlossen ist", async () => {
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "POST /api/zugang/passwort": {
        ...ANGEMELDET,
        csrf_token: "e".repeat(64),
        wiederherstellung_bestaetigt: true,
        sicherungsauftrag: AUFTRAG,
      },
      [STAND]: { id: AUFTRAG, status: "fertig", datei: DATEI, fehler: null },
      "/api/dashboard": [],
    });
    window.location.hash = "#/zugang";
    render(<App />);
    await screen.findByRole("heading", { name: "Zugang" });
    expect(sicherungsHinweis()).toBeNull();
    fireEvent.change(screen.getByLabelText("Bisheriges Passwort"), {
      target: { value: "Kartoffelsalat-42" },
    });
    for (const feld of ["Neues Passwort", "Neues Passwort wiederholen"]) {
      fireEvent.change(screen.getByLabelText(feld), { target: { value: "Bratkartoffeln-mit-Ei" } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Passwort ändern" }));
    await waitFor(() => expect(sicherungsHinweis()?.textContent).toContain(DATEI));
    expect(sicherungsHinweis()?.textContent).not.toContain("./sichern.sh");
    window.location.hash = "#/";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByRole("heading", { name: "Übersicht" })).toBeTruthy();
    expect(sicherungsHinweis()).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Hinweis schließen" }));
    expect(sicherungsHinweis()).toBeNull();
  });

  it("legt nach einem neuen Wiederherstellungsschlüssel eine neue Sicherung an", async () => {
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "POST /api/zugang/wiederherstellungsschluessel": { wiederherstellungsschluessel: SCHLUESSEL },
      "POST /api/zugang/wiederherstellungsschluessel/bestaetigung": { sicherungsauftrag: AUFTRAG },
      [STAND]: { id: AUFTRAG, status: "laeuft", datei: null, fehler: null },
    });
    window.location.hash = "#/zugang";
    render(<App />);
    await screen.findByRole("heading", { name: "Zugang" });
    fireEvent.change(screen.getByLabelText("Dein Passwort"), {
      target: { value: "Kartoffelsalat-42" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Neuen Wiederherstellungsschlüssel erzeugen" }),
    );
    expect(await screen.findByText(SCHLUESSEL)).toBeTruthy();
    // Solange der neue Schlüssel nicht bestätigt ist, zählt nur er.
    expect(sicherungsHinweis()).toBeNull();
    fireEvent.change(screen.getByLabelText("Schlüssel zur Bestätigung eingeben"), {
      target: { value: SCHLUESSEL },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sicherung bestätigen" }));
    await waitFor(() =>
      expect(sicherungsHinweis()?.textContent).toContain(
        "Der Finanzmanager legt jetzt eine neue Sicherung an.",
      ),
    );
  });

  it("warnt angemeldet auf jeder Seite, wenn die Sicherung ausbleibt", async () => {
    bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "/api/sicherungsstand": {
        letzte_sicherung: "2026-12-09T20:30:00Z",
        letzter_versuch: "2026-12-09T20:30:00Z",
        ergebnis: "erfolg",
        warnung: "veraltet",
      },
      "/api/dashboard": [],
    });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Übersicht" })).toBeTruthy();
    const warnung = await screen.findByRole("region", { name: "Warnung zur Sicherung" });
    expect(warnung.textContent).toContain("älter als 36 Stunden");
    window.location.hash = "#/importe";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByRole("heading", { name: "Import von Zahlungen" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Warnung zur Sicherung" })).toBeTruthy();
  });

  it("zeigt die Übersicht erst, wenn der Stand der Sicherung feststeht, unter der Warnung", async () => {
    const api = bildeApiNach({
      "/api/sitzung": { ...ANGEMELDET, wiederherstellung_bestaetigt: true },
      "/api/dashboard": [
        {
          kennung: "kern.sicherung",
          titel: "Sicherung",
          pfad: "/api/sicherungsstand",
          bereich: "system",
          modulname: null,
        },
      ],
    });
    const antworte = api.getMockImplementation()!;
    let gib = (_: Response) => undefined as void;
    const stand = new Promise<Response>((fertig) => {
      gib = fertig;
    });
    api.mockImplementation((anfrage) =>
      new URL(anfrage.url).pathname === "/api/sicherungsstand"
        ? stand.then((antwort) => antwort.clone())
        : antworte(anfrage),
    );
    render(<App />);
    await screen.findByText("Angemeldet als erika");
    expect(screen.queryByRole("heading", { name: "Übersicht" })).toBeNull();
    gib(
      new Response(
        JSON.stringify({
          letzte_sicherung: null,
          letzter_versuch: null,
          ergebnis: null,
          warnung: "keine",
        }),
        { headers: { "Content-Type": "application/json" } },
      ),
    );
    const kachel = await screen.findByText("Letzte Sicherung: noch keine");
    const warnung = screen.getByRole("region", { name: "Warnung zur Sicherung" });
    const spalten = kachel.closest(".fm-uebersicht__spalten")!;
    // Die Warnung steht außerhalb der Spalten und vor ihnen.
    expect(spalten.contains(warnung)).toBe(false);
    expect(warnung.compareDocumentPosition(spalten)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("wartet nicht endlos auf den Stand der Sicherung", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const uebrige = bildeApiNach({ "/api/sitzung": ANGEMELDET, "/api/dashboard": [] });
    let gefragt = false;
    vi.stubGlobal("fetch", (anfrage: Request) => {
      if (new URL(anfrage.url).pathname !== "/api/sicherungsstand") {
        return uebrige(anfrage);
      }
      gefragt = true;
      return new Promise<Response>(() => undefined);
    });
    render(<App />);
    await screen.findByText("Angemeldet als erika");
    // Die Höchstwartezeit läuft ab der Frage nach dem Stand, nicht schon ab der Kopfzeile.
    await waitFor(() => expect(gefragt).toBe(true));
    act(() => vi.advanceTimersByTime(WARTEN_HOECHSTENS - 2_000));
    expect(screen.queryByRole("heading", { name: "Übersicht" })).toBeNull();
    act(() => vi.advanceTimersByTime(2_000));
    expect(await screen.findByRole("heading", { name: "Übersicht" })).toBeTruthy();
  });

  it("warnt nicht ohne Anmeldung", async () => {
    const attrappe = bildeApiNach({ "/api/sitzung": { eingerichtet: true, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Warnung zur Sicherung" })).toBeNull();
    const pfade = anfragen(attrappe).map((a) => new URL(a.url).pathname);
    expect(pfade).not.toContain("/api/sicherungsstand");
  });

  it("zeigt die Anmeldung, sobald der Server eine Anfrage mit 401 ablehnt", async () => {
    bildeApiNach({
      "/api/sitzung": ANGEMELDET,
      "/api/haushalt": new Response(JSON.stringify({ detail: "Nicht angemeldet." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<App />);
    expect(await screen.findByText("Angemeldet als erika")).toBeTruthy();
    await api.GET("/api/haushalt");
    await waitFor(() => expect(screen.getByRole("heading", { name: "Anmelden" })).toBeTruthy());
  });
});
