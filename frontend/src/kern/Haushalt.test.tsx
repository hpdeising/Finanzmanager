// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import {
  ALTE_SICHERUNGEN_ENTFERNTER,
  ENDGUELTIG_GETRENNT,
  FOLGEN_DES_BEHALTENS,
  FOLGEN_DES_WECHSELS,
  GRENZE_DER_TRENNUNG,
  Haushalt,
  ZURUECKGEKEHRT,
} from "./Haushalt";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Erfundene Personen und Kennungen.
const ERIKA = {
  id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
  anmeldename: "erika",
  verwalter: true,
  ich: true,
  zurueckgekehrt: false,
};
const JONAS = {
  id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c",
  anmeldename: "jonas",
  verwalter: false,
  ich: false,
  zurueckgekehrt: false,
};
const EINLADUNG = {
  id: "8b3e4d5c-6f70-4b82-9cad-1e2f3a4b5c6d",
  eingeladen_von: ERIKA.id,
  betriebsart: null,
  gueltig_bis: "2026-12-15T20:30:00Z",
  angelegt_am: "2026-12-14T20:30:00Z",
};
const CODE = "QW7R-T2ZK-9PXM";

function haushalt(betriebsart: string) {
  return { betriebsart, bundesland: "SH" };
}

function fehler(status: number, detail: string) {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Haushalt", () => {
  it("zeigt Betriebsart und Personen; ohne Verwalterrolle keine Einladungen", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [
        { ...ERIKA, verwalter: false },
        { ...JONAS, verwalter: true },
      ],
    });
    render(<Haushalt />);
    expect(await screen.findByRole("heading", { name: "Betriebsart: Gemeinsam" })).toBeTruthy();
    expect(screen.getByText("Alle Personen sehen und bearbeiten alle Akten.")).toBeTruthy();
    expect(screen.getByText("erika (du)")).toBeTruthy();
    expect(screen.getByText("jonas – Verwalter")).toBeTruthy();
    expect(screen.getByText("Einladen kann nur ein Verwalter des Haushalts.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Einladung erzeugen" })).toBeNull();
    const pfade = anfragen(attrappe).map((a) => new URL(a.url).pathname);
    expect(pfade).not.toContain("/api/einladungen");
  });

  it("sagt im getrennten Haushalt, wer trotzdem alles sehen kann (P-21)", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_getrennt"),
      "/api/benutzer": [{ ...ERIKA, verwalter: false }],
    });
    render(<Haushalt />);
    expect(await screen.findByRole("heading", { name: "Betriebsart: Getrennt" })).toBeTruthy();
    expect(screen.getByText(GRENZE_DER_TRENNUNG)).toBeTruthy();
  });

  it("verlangt beim Einladen der zweiten Person die Wahl der Betriebsart", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("einzel"),
      "/api/benutzer": [ERIKA],
      "GET /api/einladungen": [],
      "POST /api/einladungen": {
        ...EINLADUNG,
        betriebsart: "haushalt_getrennt",
        einladungscode: CODE,
      },
    });
    render(<Haushalt />);
    fireEvent.click(await screen.findByRole("button", { name: "Einladung erzeugen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Bitte wähle, wie ihr den Haushalt nutzen wollt.",
    );
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toEqual([]);
    expect(screen.queryByText(GRENZE_DER_TRENNUNG)).toBeNull();
    fireEvent.click(screen.getByLabelText(/^Getrennt:/));
    expect(screen.getByText(GRENZE_DER_TRENNUNG)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Einladung erzeugen" }));
    expect(await screen.findByText(CODE)).toBeTruthy();
    expect(screen.getByText(/gilt einmal und bis 15\.12\.2026, 21:30 Uhr/)).toBeTruthy();
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(JSON.parse(await post.text())).toEqual({
      betriebsart: "haushalt_getrennt",
    });
    // Der Code verschwindet, sobald er weitergegeben ist; danach kommt er nicht wieder.
    fireEvent.click(screen.getByRole("button", { name: "Code ist weitergegeben" }));
    expect(screen.queryByText(CODE)).toBeNull();
  });

  it("lädt in einem Haushalt mit Betriebsart ohne Wahl ein", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
      "POST /api/einladungen": { ...EINLADUNG, einladungscode: CODE },
    });
    render(<Haushalt />);
    fireEvent.click(await screen.findByRole("button", { name: "Einladung erzeugen" }));
    expect(await screen.findByText(CODE)).toBeTruthy();
    expect(screen.queryByRole("radio")).toBeNull();
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(JSON.parse(await post.text())).toEqual({});
  });

  it("zeigt die Meldung des Servers, wenn das Einladen scheitert", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA],
      "GET /api/einladungen": [],
      "POST /api/einladungen": fehler(403, "Nur ein Verwalter lädt ein."),
    });
    render(<Haushalt />);
    fireEvent.click(await screen.findByRole("button", { name: "Einladung erzeugen" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Nur ein Verwalter lädt ein.");
  });

  it("zieht eine offene Einladung zurück", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [EINLADUNG],
      [`DELETE /api/einladungen/${EINLADUNG.id}`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Haushalt />);
    expect(await screen.findByText("14.12.2026, 21:30 Uhr")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Zurückziehen/ }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
    const loeschen = anfragen(attrappe).find((a) => a.method === "DELETE")!;
    expect(new URL(loeschen.url).pathname).toBe(`/api/einladungen/${EINLADUNG.id}`);
    // Danach lädt die Seite neu.
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => new URL(a.url).pathname === "/api/einladungen").length,
      ).toBe(2),
    );
  });

  it("entfernt eine Person erst nach der Rückfrage und meldet den Schlüsselwechsel", async () => {
    const wechsel = { laeuft: true, offene_dokumente: 4, offene_texte: 0, sicherungsauftrag: null };
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_getrennt"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
      [`POST /api/benutzer/${JONAS.id}/entfernung`]: wechsel,
    });
    const entfernt = vi.fn();
    const { container } = render(<Haushalt entfernt={entfernt} />);
    // Sich selbst entfernt niemand.
    expect(await screen.findByRole("button", { name: "jonas entfernen" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "erika entfernen" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "jonas entfernen" }));
    const frage = screen.getByRole("group", { name: "jonas entfernen?" });
    expect(frage.textContent).toContain(ALTE_SICHERUNGEN_ENTFERNTER);
    // Wortlaut entschieden am 15.12.2026.
    expect(ALTE_SICHERUNGEN_ENTFERNTER).toBe(
      "Ältere Sicherungen öffnet das bisherige Passwort dieser Person weiter, bis sie ablaufen. " +
        "Wer an das Sicherungsziel kommt und dieses Passwort kennt, kann sie lesen. Vorher löschen " +
        "lassen sie sich nur von Hand im Sicherungsziel.",
    );
    expect(frage.textContent).toContain("Der Zugang ist sofort gesperrt");
    expect(await barrieren(container)).toEqual([]);
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Endgültig entfernen" }));
    await waitFor(() => expect(entfernt).toHaveBeenCalledWith(wechsel));
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(new URL(post.url).pathname).toBe(`/api/benutzer/${JONAS.id}/entfernung`);
    expect(screen.queryByRole("group", { name: "jonas entfernen?" })).toBeNull();
  });

  it("bricht das Entfernen ab und zeigt Fehler des Servers", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
      [`POST /api/benutzer/${JONAS.id}/entfernung`]: fehler(409, "Ein Schlüsselwechsel läuft."),
    });
    const entfernt = vi.fn();
    render(<Haushalt entfernt={entfernt} />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas entfernen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig entfernen" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Ein Schlüsselwechsel läuft.");
    expect(entfernt).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: "jonas entfernen?" })).toBeNull();
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toHaveLength(1);
  });

  it("markiert eine Person, die eine Wiederherstellung zurückgebracht hat (E-56)", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, { ...JONAS, zurueckgekehrt: true }],
      "GET /api/einladungen": [],
    });
    const { container } = render(<Haushalt />);
    expect(await screen.findByText(`jonas${ZURUECKGEKEHRT}`)).toBeTruthy();
    // Wortlaut entschieden am 15.12.2026.
    expect(ZURUECKGEKEHRT).toBe(
      " – nach einer Wiederherstellung zurück, bitte entfernen oder behalten",
    );
    expect(screen.getByText("erika (du) – Verwalter")).toBeTruthy();
    expect(screen.getByRole("button", { name: "jonas entfernen" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("behält eine zurückgekehrte Person erst nach der Rückfrage (E-56)", async () => {
    let behalten = false;
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      get "/api/benutzer"() {
        return [ERIKA, { ...JONAS, zurueckgekehrt: !behalten }];
      },
      "GET /api/einladungen": [],
      get [`POST /api/benutzer/${JONAS.id}/behalten`]() {
        behalten = true;
        return new Response(null, { status: 204 });
      },
    });
    const gemeldet = vi.fn();
    const { container } = render(<Haushalt behalten={gemeldet} />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas behalten" }));
    const frage = screen.getByRole("group", { name: "jonas behalten?" });
    expect(frage.textContent).toBe(`jonas behalten?${FOLGEN_DES_BEHALTENS}BehaltenAbbrechen`);
    expect(FOLGEN_DES_BEHALTENS).toBe(
      "Die Person kann sich weiter mit ihrem Passwort aus der Zeit der Sicherung anmelden und " +
        "sieht wieder, was sie vor dem Entfernen sehen durfte. Der Hinweis zur Wiederherstellung " +
        "verschwindet.",
    );
    expect(await barrieren(container)).toEqual([]);
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Behalten" }));
    await waitFor(() => expect(gemeldet).toHaveBeenCalledTimes(1));
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(new URL(post.url).pathname).toBe(`/api/benutzer/${JONAS.id}/behalten`);
    // Danach lädt die Seite neu; Markierung, Knopf und Rückfrage sind fort.
    expect(await screen.findByText("jonas")).toBeTruthy();
    expect(screen.queryByText(`jonas${ZURUECKGEKEHRT}`)).toBeNull();
    expect(screen.queryByRole("button", { name: "jonas behalten" })).toBeNull();
    expect(screen.queryByRole("group", { name: "jonas behalten?" })).toBeNull();
    expect(screen.getByRole("button", { name: "jonas entfernen" })).toBeTruthy();
  });

  it("bricht das Behalten ab und zeigt Fehler des Servers", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, { ...JONAS, zurueckgekehrt: true }],
      "GET /api/einladungen": [],
      [`POST /api/benutzer/${JONAS.id}/behalten`]: fehler(
        409,
        "Diese Person hat keine Wiederherstellung zurückgebracht.",
      ),
    });
    const gemeldet = vi.fn();
    render(<Haushalt behalten={gemeldet} />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas behalten" }));
    fireEvent.click(screen.getByRole("button", { name: "Behalten" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Diese Person hat keine Wiederherstellung zurückgebracht.",
    );
    expect(gemeldet).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: "jonas behalten?" })).toBeNull();
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toHaveLength(1);
  });

  it("zeigt immer nur eine Rückfrage, zum Entfernen oder zum Behalten", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, { ...JONAS, zurueckgekehrt: true }],
      "GET /api/einladungen": [],
    });
    render(<Haushalt />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas entfernen" }));
    fireEvent.click(screen.getByRole("button", { name: "jonas behalten" }));
    expect(screen.getByRole("group", { name: "jonas behalten?" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "jonas entfernen?" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "jonas entfernen" }));
    expect(screen.getByRole("group", { name: "jonas entfernen?" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "jonas behalten?" })).toBeNull();
  });

  it("bietet Behalten nur für zurückgekehrte Personen und nur dem Verwalter an", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
    });
    render(<Haushalt />);
    expect(await screen.findByRole("button", { name: "jonas entfernen" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /behalten$/ })).toBeNull();
    cleanup();
    // Ohne Verwalterrolle meldet der Server keine Rückkehr; die Oberfläche verlässt sich nicht darauf.
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [
        { ...ERIKA, verwalter: false },
        { ...JONAS, verwalter: true, zurueckgekehrt: true },
      ],
    });
    render(<Haushalt />);
    await screen.findByText("erika (du)");
    expect(screen.queryByRole("button", { name: /behalten$/ })).toBeNull();
  });

  it("bietet ohne Verwalterrolle weder Entfernen noch Umstellen noch Verwaltung an", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [
        { ...ERIKA, verwalter: false },
        { ...JONAS, verwalter: true },
      ],
    });
    render(<Haushalt verwaltung={<p>Beitrag eines Moduls</p>} />);
    await screen.findByText("erika (du)");
    expect(screen.queryByRole("button", { name: /entfernen$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Auf „getrennt“ umstellen" })).toBeNull();
    expect(screen.queryByText("Beitrag eines Moduls")).toBeNull();
  });

  it("zeigt Verwaltern den Beitrag der Module", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_getrennt"),
      "/api/benutzer": [ERIKA],
      "GET /api/einladungen": [],
    });
    render(<Haushalt verwaltung={<p>Beitrag eines Moduls</p>} />);
    expect(await screen.findByText("Beitrag eines Moduls")).toBeTruthy();
    // Von „getrennt“ geht es nicht zurück.
    expect(screen.queryByRole("button", { name: "Auf „getrennt“ umstellen" })).toBeNull();
  });

  it("lädt den Beitrag der Module nach dem Entfernen neu", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("haushalt_getrennt"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
      [`POST /api/benutzer/${JONAS.id}/entfernung`]: {
        laeuft: false,
        offene_dokumente: 0,
        offene_texte: 0,
        sicherungsauftrag: null,
      },
    });
    const geladen = vi.fn();
    function Beitrag() {
      useEffect(() => geladen(), []);
      return <p>Beitrag eines Moduls</p>;
    }
    render(<Haushalt verwaltung={<Beitrag />} />);
    fireEvent.click(await screen.findByRole("button", { name: "jonas entfernen" }));
    expect(geladen).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Endgültig entfernen" }));
    await waitFor(() => expect(geladen).toHaveBeenCalledTimes(2));
  });

  it("stellt den gemeinsamen Haushalt nach der Rückfrage auf „getrennt“ um", async () => {
    const attrappe = bildeApiNach({
      "/api/haushalt": haushalt("haushalt_gemeinsam"),
      "/api/benutzer": [ERIKA, JONAS],
      "GET /api/einladungen": [],
      "PUT /api/haushalt/betriebsart": haushalt("haushalt_getrennt"),
    });
    const { container } = render(<Haushalt />);
    fireEvent.click(await screen.findByRole("button", { name: "Auf „getrennt“ umstellen" }));
    const frage = screen.getByRole("group", { name: "Haushalt auf „getrennt“ umstellen?" });
    expect(frage.textContent).toContain(FOLGEN_DES_WECHSELS);
    expect(frage.textContent).toContain(GRENZE_DER_TRENNUNG);
    expect(await barrieren(container)).toEqual([]);
    // Ohne ausdrückliche Bestätigung geht nichts hinaus.
    fireEvent.click(screen.getByRole("button", { name: "Endgültig umstellen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Bitte bestätige, dass es nicht zurück auf „gemeinsam“ geht.",
    );
    expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toEqual([]);
    fireEvent.click(screen.getByLabelText(ENDGUELTIG_GETRENNT));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig umstellen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(true));
    const put = anfragen(attrappe).find((a) => a.method === "PUT")!;
    expect(JSON.parse(await put.text())).toEqual({ betriebsart: "haushalt_getrennt" });
    // Danach lädt die Seite den Haushalt neu.
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => new URL(a.url).pathname === "/api/haushalt").length,
      ).toBe(2),
    );
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({
      "/api/haushalt": haushalt("einzel"),
      "/api/benutzer": [ERIKA],
      "GET /api/einladungen": [EINLADUNG],
    });
    const { container } = render(<Haushalt />);
    await screen.findByRole("button", { name: "Einladung erzeugen" });
    fireEvent.click(screen.getByLabelText(/^Getrennt:/));
    expect(await barrieren(container)).toEqual([]);
  });
});
