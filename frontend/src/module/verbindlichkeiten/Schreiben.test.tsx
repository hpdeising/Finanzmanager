// SPDX-License-Identifier: AGPL-3.0-or-later
// Schreiben entwerfen (Fachkonzept Kap. 9). Alle Namen und Anschriften sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { ALTER_ABSENDER_SCHLUESSEL, vergissAbsenderImBrowser } from "../../kern/Anschrift";
import { Schreiben } from "./Schreiben";

const ID = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const V = "/api/verbindlichkeiten";
const HINWEIS = "Dieses Schreiben ist ein Entwurf. Lassen Sie ihn prüfen.";

const KATALOG: Schemas["SchreibenAusgabe"][] = [
  {
    nummer: "V-01",
    titel: "Anforderung einer Forderungsaufstellung",
    empfaenger: "glaeubiger",
    grundlage: null,
    felder: [],
    mindestens_eins: [],
    bestaetigung: null,
  },
  {
    nummer: "V-02",
    titel: "Ratenzahlungsangebot mit Tilgungsbestimmung",
    empfaenger: "glaeubiger",
    grundlage: "§ 366 Abs. 1 BGB",
    felder: [
      { name: "rate", beschriftung: "Monatliche Rate", typ: "betrag", pflicht: true },
      { name: "beginn", beschriftung: "Erste Rate am", typ: "datum", pflicht: true },
    ],
    mindestens_eins: [],
    bestaetigung: null,
  },
  {
    nummer: "V-04",
    titel: "Antrag auf vorzeitige Löschung aus dem Schuldnerverzeichnis",
    empfaenger: "vollstreckungsgericht",
    grundlage: "§ 882e Abs. 3 Nr. 1 ZPO",
    felder: [
      { name: "dr_aktenzeichen", beschriftung: "DR-Aktenzeichen", typ: "text", pflicht: true },
      { name: "nachweis_quittung", beschriftung: "Quittung liegt bei", typ: "ja_nein", pflicht: false },
    ],
    mindestens_eins: ["nachweis_quittung"],
    bestaetigung: null,
  },
  {
    nummer: "V-06",
    titel: "Erhebung der Einrede der Verjährung",
    empfaenger: "glaeubiger",
    grundlage: "§ 214 Abs. 1 BGB",
    felder: [],
    mindestens_eins: [],
    bestaetigung: HINWEIS,
  },
];

const GLAEUBIGER = {
  kennung: "glaeubiger",
  anschrift: { name: "Muster Inkasso GmbH", zeilen: ["Postfach 1"], plz: "54321", ort: "Musterort" },
  vorausgewaehlt: true,
  zeichen: "AZ-7",
};
const VERTRETER = {
  kennung: "vertreter",
  anschrift: { name: "Beispiel Forderungsdienst", zeilen: ["Hauptstraße 9"], plz: "11111", ort: "Musterhausen" },
  vorausgewaehlt: true,
  zeichen: "INK-99/25",
};
const NUR_GLAEUBIGER = { empfaenger: [GLAEUBIGER], felder: {} };
const ABSENDER = { name: "Erika Beispiel", zeilen: ["Testweg 1"], plz: "12345", ort: "Beispielstadt" };
const GEMERKT = { [`GET /api/absender`]: { absender: ABSENDER } };

function pdf(): Response {
  return new Response(new Blob(["%PDF-1.7"], { type: "application/pdf" }), {
    status: 200,
    headers: { "Content-Type": "application/pdf" },
  });
}

function leer(): Response {
  return new Response(null, { status: 204 });
}

function nachbilden(weitere: Record<string, unknown> = {}) {
  return bildeApiNach({
    [`GET /api/absender`]: { absender: null },
    [`PUT /api/absender`]: leer(),
    [`DELETE /api/absender`]: leer(),
    [`${V}/schreiben`]: KATALOG,
    [`${V}/akten/${ID}/schreiben/V-01`]: NUR_GLAEUBIGER,
    [`${V}/akten/${ID}/schreiben/V-06`]: NUR_GLAEUBIGER,
    [`POST ${V}/akten/${ID}/schreiben/V-01`]: pdf(),
    [`POST ${V}/akten/${ID}/schreiben/V-06`]: pdf(),
    ...weitere,
  });
}

async function waehle(nummer: string) {
  const auswahl = await screen.findByLabelText("Schreiben");
  fireEvent.change(auswahl, { target: { value: nummer } });
  await screen.findByRole("button", { name: "Entwurf herunterladen" });
}

function posts(attrappe: ReturnType<typeof bildeApiNach>, endung: string): Request[] {
  return anfragen(attrappe).filter((a) => a.method === "POST" && a.url.includes(endung));
}

function zumAbsender(attrappe: ReturnType<typeof bildeApiNach>, methode: string): Request[] {
  return anfragen(attrappe).filter((a) => a.method === methode && a.url.endsWith(`/api/absender`));
}

const MERKEN = /Absender für die nächsten Schreiben merken/;

let angeboten: MockInstance<typeof URL.createObjectURL>;

beforeEach(() => {
  angeboten = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:schreiben");
  vi.spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Schreiben", () => {
  it("lädt V-01 als PDF herunter; Absender und Empfänger aus dem Formular", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    expect((screen.getByLabelText("Empfänger") as HTMLSelectElement).value).toBe("glaeubiger");
    expect((screen.getAllByLabelText("Name")[0] as HTMLInputElement).value).toBe("Erika Beispiel");
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/V-01.pdf ist heruntergeladen/)).toBeTruthy();
    const [post] = posts(attrappe, "/schreiben/V-01");
    expect(new URL(post!.url).searchParams.get("format")).toBe("pdf");
    expect(JSON.parse(await post!.text())).toEqual({
      absender: { name: "Erika Beispiel", zeilen: ["Testweg 1"], plz: "12345", ort: "Beispielstadt" },
      empfaenger: GLAEUBIGER.anschrift,
      felder: {},
      bestaetigt: false,
      zeichen: "AZ-7",
    });
    expect(angeboten).toHaveBeenCalledOnce();
    // Kein Ereignis beim Erzeugen (Kap. 9).
    expect(posts(attrappe, "/ereignisse")).toEqual([]);
  });

  it("schlägt den Vertreter vor und setzt „Ihr Zeichen“ nach dem gewählten Empfänger", async () => {
    const attrappe = nachbilden({
      ...GEMERKT,
      [`${V}/akten/${ID}/schreiben/V-01`]: {
        empfaenger: [VERTRETER, { ...GLAEUBIGER, vorausgewaehlt: false }],
        felder: {},
      },
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    const empfaenger = screen.getByLabelText("Empfänger") as HTMLSelectElement;
    expect(empfaenger.value).toBe("vertreter");
    expect(
      screen.getByRole("option", { name: "Vertreter: Beispiel Forderungsdienst" }),
    ).toBeTruthy();
    const zeichen = screen.getByLabelText(/Ihr Zeichen/) as HTMLInputElement;
    expect(zeichen.value).toBe("INK-99/25");
    fireEvent.change(empfaenger, { target: { value: "glaeubiger" } });
    expect(zeichen.value).toBe("AZ-7");
    fireEvent.change(zeichen, { target: { value: "  Eigenes 1 " } });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/V-01.pdf ist heruntergeladen/)).toBeTruthy();
    const [post] = posts(attrappe, "/schreiben/V-01");
    const koerper = JSON.parse(await post!.text()) as { empfaenger: unknown; zeichen: string };
    expect(koerper.empfaenger).toEqual(GLAEUBIGER.anschrift);
    expect(koerper.zeichen).toBe("Eigenes 1");
  });

  it("fragt „Ihr Zeichen“ nur bei Schreiben an den Gläubiger ab", async () => {
    nachbilden({
      ...GEMERKT,
      [`${V}/akten/${ID}/schreiben/V-04`]: { empfaenger: [], felder: {} },
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-04");
    expect(screen.queryByLabelText(/Ihr Zeichen/)).toBeNull();
  });

  it("legt nichts ab, solange das Kästchen aus ist", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    const kaestchen = screen.getByLabelText(/Als Entwurf bei den Dokumenten der Akte ablegen/);
    expect((kaestchen as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/V-01.pdf ist heruntergeladen/)).toBeTruthy();
    const [post] = posts(attrappe, "/schreiben/V-01");
    expect(new URL(post!.url).searchParams.get("ablegen")).toBe("false");
    expect(screen.queryByText(/liegt als Entwurf bei den Dokumenten/)).toBeNull();
  });

  it("legt das PDF auf Wunsch als Entwurf ab, ohne Ereignis", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    fireEvent.click(screen.getByLabelText(/Als Entwurf bei den Dokumenten der Akte ablegen/));
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/liegt als Entwurf bei den Dokumenten der Akte/)).toBeTruthy();
    const [post] = posts(attrappe, "/schreiben/V-01");
    expect(new URL(post!.url).searchParams.get("ablegen")).toBe("true");
    expect(new URL(post!.url).searchParams.get("format")).toBe("pdf");
    expect(posts(attrappe, "/ereignisse")).toEqual([]);
  });

  it("legt ein Word-Dokument nicht ab", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    const kaestchen = screen.getByLabelText(/Als Entwurf bei den Dokumenten der Akte ablegen/);
    fireEvent.click(kaestchen);
    fireEvent.click(screen.getByLabelText("Word (zum Bearbeiten)"));
    expect((kaestchen as HTMLInputElement).disabled).toBe(true);
    expect((kaestchen as HTMLInputElement).checked).toBe(false);
    expect(screen.getByText(/Abgelegt wird nur das PDF/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/V-01.docx ist heruntergeladen/)).toBeTruthy();
    const [post] = posts(attrappe, "/schreiben/V-01");
    expect(new URL(post!.url).searchParams.get("ablegen")).toBe("false");
  });

  it("übernimmt den gemerkten Absender vom Server und merkt ihn neu", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    expect((screen.getAllByLabelText("Name")[0] as HTMLInputElement).value).toBe("Erika Beispiel");
    expect((screen.getByLabelText(MERKEN) as HTMLInputElement).checked).toBe(true);
    fireEvent.change(screen.getByLabelText(/Straße, Postfach/, { selector: "#s-absender-zeilen" }), {
      target: { value: "Neuer Weg 2\nHinterhaus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await screen.findByText(/ist heruntergeladen/);
    await waitFor(() => expect(zumAbsender(attrappe, "PUT")).toHaveLength(1));
    expect(JSON.parse(await zumAbsender(attrappe, "PUT")[0]!.text())).toEqual({
      ...ABSENDER,
      zeilen: ["Neuer Weg 2", "Hinterhaus"],
    });
    expect(zumAbsender(attrappe, "DELETE")).toEqual([]);
  });

  it("merkt den Absender nur auf Wunsch", async () => {
    const attrappe = nachbilden();
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    // Opt-in: ohne gemerkten Absender ist das Kästchen aus (Entscheidung vom 08.12.2026).
    expect((screen.getByLabelText(MERKEN) as HTMLInputElement).checked).toBe(false);
    fireEvent.change(screen.getAllByLabelText("Name")[0]!, { target: { value: "Erika Beispiel" } });
    fireEvent.change(screen.getByLabelText("PLZ"), { target: { value: "12345" } });
    fireEvent.change(screen.getByLabelText("Ort"), { target: { value: "Beispielstadt" } });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await screen.findByText(/ist heruntergeladen/);
    expect(zumAbsender(attrappe, "PUT")).toEqual([]);
    expect(zumAbsender(attrappe, "DELETE")).toEqual([]);

    fireEvent.click(screen.getByLabelText(MERKEN));
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await waitFor(() => expect(zumAbsender(attrappe, "PUT")).toHaveLength(1));
    expect(JSON.parse(await zumAbsender(attrappe, "PUT")[0]!.text())).toEqual({
      name: "Erika Beispiel",
      zeilen: [],
      plz: "12345",
      ort: "Beispielstadt",
    });
    // Im Browser bleibt nichts (E-47).
    expect(window.localStorage.length).toBe(0);
  });

  it("vergisst den gemerkten Absender, wenn das Kästchen aus ist", async () => {
    const attrappe = nachbilden(GEMERKT);
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    fireEvent.click(screen.getByLabelText(MERKEN));
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await waitFor(() => expect(zumAbsender(attrappe, "DELETE")).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await waitFor(() => expect(posts(attrappe, "/schreiben/V-01")).toHaveLength(2));
    await screen.findByText(/ist heruntergeladen/);
    // Einmal gelöscht genügt.
    expect(zumAbsender(attrappe, "DELETE")).toHaveLength(1);
    expect(zumAbsender(attrappe, "PUT")).toEqual([]);
  });

  it("meldet, wenn sich der Absender nicht merken lässt; das Schreiben ist trotzdem da", async () => {
    nachbilden({
      ...GEMERKT,
      [`PUT /api/absender`]: new Response(JSON.stringify({ detail: "Interner Fehler." }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/Der Absender ließ sich nicht merken/)).toBeTruthy();
    expect(screen.getByText(/V-01.pdf ist heruntergeladen/)).toBeTruthy();
    expect(angeboten).toHaveBeenCalledOnce();
  });

  it("löscht einen im Browser gemerkten Absender älterer Versionen", () => {
    window.localStorage.setItem(ALTER_ABSENDER_SCHLUESSEL, JSON.stringify({ name: "Erika" }));
    window.localStorage.setItem("anderes", "bleibt");
    vergissAbsenderImBrowser();
    expect(window.localStorage.getItem(ALTER_ABSENDER_SCHLUESSEL)).toBeNull();
    expect(window.localStorage.getItem("anderes")).toBe("bleibt");
    window.localStorage.clear();
  });

  it("verträgt einen gesperrten Speicher im Browser", () => {
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("gesperrt");
    });
    expect(() => vergissAbsenderImBrowser()).not.toThrow();
  });

  it("wählt das Gericht des Landes vor, ein anderer Empfänger ist möglich", async () => {
    const gericht = (land: string, ort: string, vorausgewaehlt: boolean) => ({
      kennung: `vollstreckungsgericht.${land}`,
      anschrift: { name: `Amtsgericht ${ort}`, zeilen: ["Gerichtsweg 1"], plz: "11111", ort },
      vorausgewaehlt,
    });
    const attrappe = nachbilden({
      ...GEMERKT,
      [`${V}/akten/${ID}/schreiben/V-04`]: {
        empfaenger: [gericht("BY", "Hof", false), gericht("SH", "Schleswig", true)],
        felder: { glaeubiger: "Muster Inkasso GmbH" },
      },
      [`POST ${V}/akten/${ID}/schreiben/V-04`]: pdf(),
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-04");
    const empfaenger = screen.getByLabelText("Empfänger") as HTMLSelectElement;
    expect(empfaenger.value).toBe("vollstreckungsgericht.SH");
    expect(screen.getByText("Mindestens einen Nachweis ankreuzen.")).toBeTruthy();

    fireEvent.change(empfaenger, { target: { value: "frei" } });
    const name = screen.getAllByLabelText("Name")[1] as HTMLInputElement;
    expect(name.value).toBe("");
    fireEvent.change(name, { target: { value: "Amtsgericht Beispielstadt" } });
    fireEvent.change(screen.getByLabelText("DR-Aktenzeichen"), { target: { value: "DR II 1/26" } });
    fireEvent.click(screen.getByLabelText("Quittung liegt bei"));
    fireEvent.click(screen.getByLabelText("Word (zum Bearbeiten)"));
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await screen.findByText(/V-04.docx ist heruntergeladen/);
    const [post] = posts(attrappe, "/schreiben/V-04");
    expect(new URL(post!.url).searchParams.get("format")).toBe("docx");
    const koerper = JSON.parse(await post!.text());
    expect(koerper.empfaenger).toEqual({ name: "Amtsgericht Beispielstadt", zeilen: [], plz: "", ort: "" });
    expect(koerper.felder).toEqual({ dr_aktenzeichen: "DR II 1/26", nachweis_quittung: true });
  });

  it("zeigt die Rate deutsch und sendet sie als Text", async () => {
    const attrappe = nachbilden({
      ...GEMERKT,
      [`${V}/akten/${ID}/schreiben/V-02`]: { empfaenger: [GLAEUBIGER], felder: { rate: "75.00" } },
      [`POST ${V}/akten/${ID}/schreiben/V-02`]: pdf(),
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-02");
    const rate = screen.getByLabelText("Monatliche Rate") as HTMLInputElement;
    expect(rate.value).toBe("75,00");
    fireEvent.change(screen.getByLabelText("Erste Rate am"), { target: { value: "2027-01-15" } });

    fireEvent.change(rate, { target: { value: "75 Euro" } });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/Monatliche Rate: Der Betrag ist ungültig/)).toBeTruthy();
    expect(posts(attrappe, "/schreiben/V-02")).toEqual([]);

    fireEvent.change(rate, { target: { value: "1.250,50" } });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await screen.findByText(/V-02.pdf ist heruntergeladen/);
    const [post] = posts(attrappe, "/schreiben/V-02");
    expect(JSON.parse(await post!.text()).felder).toEqual({ rate: "1250.50", beginn: "2027-01-15" });
  });

  it("warnt bei V-02 vor einer schon verjährten Forderung, erzeugt aber auf Wunsch", async () => {
    const gegenstand = (name: string, ende: string | null) => ({
      gegenstand: name,
      bestandteil: "hauptforderung",
      fall: "titel",
      norm: "§ 197 Abs. 1 Nr. 3 BGB",
      beginn: null,
      ende,
      hemmungstage: 0,
      neubeginn: null,
      warnstufen: [],
      hinweise: [],
    });
    const attrappe = nachbilden({
      ...GEMERKT,
      [`${V}/akten/${ID}/schreiben/V-02`]: { empfaenger: [GLAEUBIGER], felder: { rate: "75.00" } },
      [`POST ${V}/akten/${ID}/schreiben/V-02`]: pdf(),
      [`${V}/akten/${ID}`]: {
        stichtag: "2026-12-08",
        verjaehrung: [
          gegenstand("Zinsen 2021", "2024-12-31"),
          gegenstand("Hauptforderung", "2054-06-03"),
          gegenstand("Kosten", null),
          gegenstand("Zinsen 2023", "2026-12-08"),
        ],
      },
    });
    const { container } = render(<Schreiben akteId={ID} />);
    await waehle("V-02");
    // Am letzten Tag der Frist ist noch nichts verjährt.
    expect(
      await screen.findByText(/Verjährung schon eingetreten für: Zinsen 2021\. Ein Ratenangebot/),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Erste Rate am"), { target: { value: "2027-01-15" } });
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    await screen.findByText(/V-02.pdf ist heruntergeladen/);
    expect(posts(attrappe, "/schreiben/V-02")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Stattdessen V-06 entwerfen" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Schreiben") as HTMLSelectElement).value).toBe("V-06"),
    );
    expect(screen.queryByText(/Verjährung schon eingetreten/)).toBeNull();
  });

  it("warnt bei V-02 nach dem früheren Ende, wenn ein Titel nur behauptet ist", async () => {
    const gegenstand = (name: string, ende: string) => ({
      gegenstand: name,
      bestandteil: "hauptforderung",
      fall: "nicht_tituliert",
      norm: "§§ 195, 199 Abs. 1 BGB",
      beginn: null,
      ende,
      hemmungstage: 0,
      neubeginn: null,
      warnstufen: [],
      hinweise: [],
    });
    nachbilden({
      [`${V}/akten/${ID}/schreiben/V-02`]: { empfaenger: [GLAEUBIGER], felder: {} },
      [`${V}/akten/${ID}`]: {
        stichtag: "2026-12-08",
        verjaehrung: [
          gegenstand("Hauptforderung", "2052-05-17"),
          gegenstand("Kosten", "2025-12-31"),
        ],
        verjaehrung_ohne_behauptete_titel: [
          gegenstand("Hauptforderung", "2024-12-31"),
          gegenstand("Kosten", "2025-12-31"),
        ],
      },
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-02");
    expect(
      await screen.findByText(/Verjährung schon eingetreten für: Kosten, Hauptforderung\. Ein/),
    ).toBeTruthy();
  });

  it("warnt bei V-02 nicht, solange nichts verjährt ist", async () => {
    const attrappe = nachbilden({
      [`${V}/akten/${ID}/schreiben/V-02`]: { empfaenger: [GLAEUBIGER], felder: {} },
      [`${V}/akten/${ID}`]: { stichtag: "2026-12-08", verjaehrung: null },
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-02");
    await waitFor(() =>
      expect(anfragen(attrappe).some((a) => new URL(a.url).pathname === `${V}/akten/${ID}`)).toBe(
        true,
      ),
    );
    expect(screen.queryByText(/Verjährung schon eingetreten/)).toBeNull();
  });

  it("V-06 entsteht erst nach der Bestätigung des Hinweises im Wortlaut", async () => {
    const attrappe = nachbilden({ ...GEMERKT, [`POST ${V}/akten/${ID}/ereignisse`]: { id: "e1" } });
    render(<Schreiben akteId={ID} />);
    await waehle("V-06");
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain(HINWEIS);
    expect(posts(attrappe, "/schreiben/V-06")).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(posts(attrappe, "/schreiben/V-06")).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    fireEvent.click(await screen.findByRole("button", { name: "Gelesen, Entwurf erzeugen" }));
    await screen.findByText(/V-06.pdf ist heruntergeladen/);
    const [post] = posts(attrappe, "/schreiben/V-06");
    expect(JSON.parse(await post!.text()).bestaetigt).toBe(true);
    expect(posts(attrappe, "/ereignisse")).toEqual([]);

    // Nach dem Versand bietet die Oberfläche das Ereignis an; erfasst wird es nur auf Klick.
    fireEvent.change(screen.getByLabelText("Abgeschickt am"), { target: { value: "2026-12-09" } });
    fireEvent.click(screen.getByRole("button", { name: "Als Ereignis erfassen" }));
    expect(await screen.findByText(/„Verjährung eingewandt“ ist in der Akte erfasst/)).toBeTruthy();
    const [ereignis] = posts(attrappe, "/ereignisse");
    expect(JSON.parse(await ereignis!.text())).toEqual({
      typ: "verjaehrung_eingewandt",
      datum: "2026-12-09",
    });
  });

  it("bietet mit der Stufe „lesen“ nur den Entwurf zum Herunterladen an (E-54)", async () => {
    const attrappe = nachbilden({ ...GEMERKT, [`GET ${V}/akten/${ID}`]: { stufe: "lesen" } });
    render(<Schreiben akteId={ID} />);
    await waehle("V-06");
    await waitFor(() =>
      expect(screen.queryByLabelText(/Als Entwurf bei den Dokumenten der Akte ablegen/)).toBeNull(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    fireEvent.click(await screen.findByRole("button", { name: "Gelesen, Entwurf erzeugen" }));
    await screen.findByText(/V-06.pdf ist heruntergeladen/);
    const [post] = posts(attrappe, "/schreiben/V-06");
    expect(new URL(post!.url).searchParams.get("ablegen")).toBe("false");
    expect(screen.queryByRole("button", { name: "Als Ereignis erfassen" })).toBeNull();
  });

  it("zeigt die Meldung der Schnittstelle", async () => {
    nachbilden({
      ...GEMERKT,
      [`POST ${V}/akten/${ID}/schreiben/V-01`]: new Response(
        JSON.stringify({ detail: "PDF ist nicht eingerichtet; das Schreiben gibt es als Word-Dokument." }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Schreiben akteId={ID} />);
    await waehle("V-01");
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/PDF ist nicht eingerichtet/)).toBeTruthy();
    expect(screen.getByText(/„Word“ ist jetzt ausgewählt/)).toBeTruthy();
    expect((screen.getByLabelText("Word (zum Bearbeiten)") as HTMLInputElement).checked).toBe(true);
    expect(angeboten).not.toHaveBeenCalled();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    nachbilden({
      [`${V}/akten/${ID}/schreiben/V-04`]: { empfaenger: [GLAEUBIGER], felder: {} },
    });
    const { container } = render(<Schreiben akteId={ID} />);
    await waehle("V-04");
    expect(await barrieren(container)).toEqual([]);
  });
});
