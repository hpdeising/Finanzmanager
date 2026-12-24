// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach as bildeApiNachRoh } from "../../testhilfen";
import { Akte } from "./Akte";
import { DETAIL, ID } from "./testakte";

type Ereignis = {
  id: string;
  typ: string;
  datum: string | null;
  uhrzeit?: string | null;
  richtung?: string | null;
  art?: string | null;
  betrag?: string | null;
  storniert?: boolean;
};

/**
 * Wie ``bildeApiNach``; dazu der Verlauf aus den Ereignissen der Akte, wie ihn der Server
 * liefert, und leere Listen für Dokumente und Wiedervorlagen, wo der Test nichts anderes sagt.
 */
function bildeApiNach(antworten: Parameters<typeof bildeApiNachRoh>[0]) {
  const basis = `/api/verbindlichkeiten/akten/${ID}`;
  const akte = antworten[basis] as { ereignisse?: Ereignis[] } | undefined;
  // Aufsteigend nach Datum und Uhrzeit, ohne Uhrzeit zuerst, wie der Server (E-57).
  const folge = (e: Ereignis) => `${e.datum ?? "9999-99-99"} ${e.uhrzeit ?? ""}`;
  const geordnet = [...(akte?.ereignisse ?? [])].sort((a, b) => (folge(a) < folge(b) ? -1 : 1));
  const verlauf = geordnet.map((e) => ({
    id: e.id,
    typ: e.typ,
    datum: e.datum,
    uhrzeit: e.uhrzeit ?? null,
    richtung: e.richtung ?? null,
    art: e.art ?? null,
    text: e.typ === "schriftverkehr" ? "Erfundener Text" : null,
    nicht_lesbar: false,
    betrag: e.betrag ?? null,
    storniert: e.storniert ?? false,
  }));
  return bildeApiNachRoh({
    [`POST ${basis}/chronik`]: verlauf,
    [`${basis}/dokumente`]: [],
    [`${basis}/wiedervorlagen`]: [],
    ...antworten,
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const OHNE_BUCHUNGEN = {
  ...DETAIL,
  bestandteile: [],
  ereignisse: [],
  berechnung: null,
  loeschung: { moeglich: true, ereignisse: 1, dokumente: 2, wiedervorlagen: 3, glaeubiger: true },
  irrtuemlich: {
    geschlossen: false,
    moeglich: false,
    stornos: 0,
    grund: "Die Akte hat keine Buchungen; sie lässt sich endgültig löschen.",
  },
};
const IRRTUEMLICH = {
  ...DETAIL,
  fristen: [],
  verjaehrung: [],
  berechnung: null,
  status: {
    status: "geschlossen",
    merkmale: [],
    aufgaben: [],
    ausgeglichen_am: null,
    hinweise: ["Als irrtümlich angelegt geschlossen; alle Buchungen sind storniert."],
    warnungen: [],
  },
  irrtuemlich: {
    geschlossen: true,
    moeglich: false,
    stornos: 0,
    grund: "Die Akte ist schon als irrtümlich angelegt geschlossen.",
  },
};

describe("Akte", () => {
  it("zeigt Restschuld, Status, Fristen und Zahlungen", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    const { rerender } = render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Muster Inkasso" })).toBeTruthy();
    expect(document.querySelector(".fm-kennzahl")?.textContent).toBe("862,34\u00a0€");
    expect(screen.getByText("Mahnverfahren")).toBeTruthy();
    // Die Frist der Testakte ist abgelaufen: im Überblick nicht mehr, in der Forderung schon.
    expect(screen.queryByText("Ende 17.03.2025")).toBeNull();
    expect(screen.getByText("Keine anstehenden Fristen.")).toBeTruthy();
    rerender(<Akte id={ID} reiter="forderung" />);
    const fristen = screen.getByRole("region", { name: "Fristen" });
    expect(within(fristen).getByText("Widerspruch gegen Mahnbescheid")).toBeTruthy();
    expect(within(fristen).getByText("17.03.2025")).toBeTruthy();
    rerender(<Akte id={ID} reiter="verlauf" />);
    expect(await screen.findByRole("button", { name: "Stornieren" })).toBeTruthy();
    rerender(<Akte id={ID} reiter="forderung" />);
    expect(screen.getByText("Verjährung tritt nicht von selbst ein.")).toBeTruthy();
  });

  it("zeigt die Bestandteile als Tabelle, die Kennung nur, wo sie mehr sagt als die Art", async () => {
    const mitBestandteilen = {
      ...DETAIL,
      bestandteile: [
        ...DETAIL.bestandteile,
        {
          kennung: "kosten-mahnung-2",
          art: "kosten_vorgerichtlich",
          betrag: "45.50",
          entstanden_am: null,
          faellig_am: "2024-03-01",
          kenntnis_am: null,
          zinsregeln: [{ typ: "fest", satz: "4.5", aufschlag: null, ab: "2024-03-02", bis: null }],
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitBestandteilen });
    render(<Akte id={ID} reiter="forderung" />);
    const tabelle = (await screen.findByText("Bestandteile der Akte")).closest("table");
    expect(tabelle).toBeTruthy();
    const kopf = [...(tabelle?.querySelectorAll("thead th") ?? [])].map((z) => z.textContent);
    expect(kopf).toEqual([
      "Bezeichnung",
      "Betrag",
      "Entstanden am",
      "Fällig am",
      "Zinsen",
      "Falsch erfasst?",
    ]);
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((zeile) =>
      [...zeile.children].map((z) => z.textContent),
    );
    expect(zeilen).toEqual([
      ["Hauptforderung", "1.000,00\u00a0€", "15.01.2024", "–", "–", "BerichtigenStornieren"],
      [
        "Vorgerichtliche Kostenkosten-mahnung-2",
        "45,50\u00a0€",
        "–",
        "01.03.2024",
        "Fester Jahreszins laut Titel oder Vertrag: 4,5 % ab 02.03.2024",
        "BerichtigenStornieren",
      ],
    ]);
  });

  it("zeigt einen stornierten Bestandteil ohne Aktionen und zählt ihn nicht mehr", async () => {
    const storniert = { ...DETAIL.bestandteile[0], storniert_am: "2026-12-24" };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: { ...DETAIL, bestandteile: [storniert] },
    });
    render(<Akte id={ID} reiter="forderung" />);
    const zelle = await screen.findByText(/storniert am 24\.12\.2026/);
    expect(within(zelle.closest("tr")!).queryByRole("button")).toBeNull();
  });

  it("zeigt bei einem behaupteten Titel beide Varianten als ungeklärt", async () => {
    const zeile = {
      gegenstand: "hauptforderung",
      bestandteil: "hauptforderung",
      beginn: "2022-05-18",
      hemmungstage: 0,
      neubeginn: null,
      hinweise: [],
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        verjaehrung: [
          {
            ...zeile,
            fall: "rechtskraeftig_festgestellt",
            ende: "2052-05-17",
            norm: "§ 197 Abs. 1 Nr. 3, § 201 BGB; § 700 Abs. 1 ZPO",
            warnstufen: ["2052-04-17"],
            ampel: "gruen",
            tage_bis: 9999,
          },
        ],
        verjaehrung_ohne_behauptete_titel: [
          {
            ...zeile,
            fall: "nicht_tituliert",
            ende: "2024-12-31",
            norm: "§§ 195, 199 Abs. 1 BGB",
            warnstufen: ["2024-12-01"],
            ampel: "gelb",
            tage_bis: 30,
          },
        ],
      },
    });
    render(<Akte id={ID} reiter="forderung" />);
    const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest("table");
    const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
    expect(mit?.textContent).toContain("17.05.2052");
    expect(ohne?.textContent).toContain("31.12.2024");
    expect(ohne?.textContent).not.toContain("17.05.2052");
    // Jede Variante hat ihre eigene Ampel.
    expect(mit?.querySelector("tbody td")?.textContent).toBe("Grün");
    expect(ohne?.querySelector("tbody td")?.textContent).toBe("Gelb");
    expect(ohne?.textContent).toContain("31.12.2024, noch 30 Tage");
    expect(screen.queryByText("Verjährung je Gegenstand")).toBeNull();
    const hinweis = screen.getByText(/Die Verjährung ist ungeklärt\./).textContent;
    expect(hinweis).toContain("Kopie des Titels");
    // Entscheidung vom 19.12.2026.
    expect(hinweis).toContain(
      "Bis dahin zählt bei der Warnung vor einem Ratenangebot schon das frühere Ende.",
    );
    expect(hinweis).not.toContain("rechne mit dem früheren Ende");
    expect(screen.getAllByText("ungeklärt")).toHaveLength(2);
    expect(
      screen.getByRole("heading", { name: "Ohne den behaupteten Titel ungeklärt" }),
    ).toBeTruthy();
    const verweise = screen.getAllByRole("link", { name: "Schreiben entwerfen" });
    expect(verweise.map((a) => a.getAttribute("href"))).toEqual([
      `#/akten/${ID}/schreiben`,
      `#/akten/${ID}/schreiben`,
    ]);
    const abschnitt = document.querySelector('section[aria-labelledby="verjaehrung"]');
    expect(await barrieren(abschnitt as HTMLElement)).toEqual([]);
  });

  describe("dasselbe Ende mit und ohne den behaupteten Titel (Entscheidung vom 18.12.2026)", () => {
    const zeile = {
      bestandteil: "hauptforderung",
      beginn: "2022-05-18",
      hemmungstage: 0,
      neubeginn: null,
      hinweise: [],
      fall: "nicht_tituliert",
      norm: "§§ 195, 199 Abs. 1 BGB",
    };
    const zinsen = {
      ...zeile,
      gegenstand: "hauptforderung: Zinsen 2022",
      ende: "2025-12-31",
      warnstufen: ["2025-12-01"],
      ampel: "gelb",
      tage_bis: 30,
    };

    /** Ampel, Gegenstand und Ende je Zeile. */
    function zeilen(tabelle: Element | null | undefined) {
      return [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((z) =>
        [...z.children].slice(0, 3).map((zelle) => zelle.textContent),
      );
    }

    it("zeigt ein gleiches Ende nur einmal, mit Zusatz, und ein verschiedenes in beiden", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [
            {
              ...zeile,
              gegenstand: "hauptforderung",
              fall: "rechtskraeftig_festgestellt",
              ende: "2052-05-17",
              warnstufen: ["2052-04-17"],
              ampel: "gruen",
              tage_bis: 9497,
            },
            zinsen,
          ],
          verjaehrung_ohne_behauptete_titel: [
            {
              ...zeile,
              gegenstand: "hauptforderung",
              ende: "2024-12-31",
              warnstufen: ["2024-12-01"],
              ampel: "rot",
              tage_bis: -335,
            },
            zinsen,
          ],
        },
      });
      render(<Akte id={ID} reiter="forderung" />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
      // Ein gleiches Ende hat eine Ampel, mit Zusatz; ein verschiedenes je Variante eine eigene.
      expect(zeilen(mit)).toEqual([
        ["Grün", "Hauptforderung", "17.05.2052, noch 9497 Tage"],
        [
          "Gelb",
          "Hauptforderung: Zinsen 2022",
          "31.12.2025, noch 30 Tagemit und ohne Titel gleich",
        ],
      ]);
      expect(zeilen(ohne)).toEqual([["Rot", "Hauptforderung", "31.12.2024, abgelaufen"]]);
      expect(screen.getAllByText("mit und ohne Titel gleich")).toHaveLength(1);
      const abschnitt = document.querySelector('section[aria-labelledby="verjaehrung"]');
      expect(await barrieren(abschnitt as HTMLElement)).toEqual([]);
    });

    it("lässt die Variante ohne den Titel weg, wenn alle Enden gleich sind", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [zinsen],
          verjaehrung_ohne_behauptete_titel: [zinsen],
        },
      });
      render(<Akte id={ID} reiter="forderung" />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      expect(zeilen(mit)).toEqual([
        [
          "Gelb",
          "Hauptforderung: Zinsen 2022",
          "31.12.2025, noch 30 Tagemit und ohne Titel gleich",
        ],
      ]);
      expect(screen.getAllByText("Gelb")).toHaveLength(1);
      expect(screen.queryByText("Verjährung ohne den behaupteten Titel")).toBeNull();
      expect(screen.queryByRole("heading", { name: /Ohne den behaupteten Titel/ })).toBeNull();
    });

    it("nennt ein offenes Ende in beiden Varianten", async () => {
      const offen = { ...zinsen, ende: null, warnstufen: [], ampel: null, tage_bis: null };
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [offen],
          verjaehrung_ohne_behauptete_titel: [offen],
        },
      });
      render(<Akte id={ID} reiter="forderung" />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
      expect(zeilen(mit)).toEqual([["–", "Hauptforderung: Zinsen 2022", "offen"]]);
      expect(zeilen(ohne)).toEqual([["–", "Hauptforderung: Zinsen 2022", "offen"]]);
    });
  });

  it("zeigt bei einer öffentlich-rechtlichen Forderung den Hinweis statt Fristen und Verjährung", async () => {
    const hinweis =
      "Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch" +
      " Rechtsbehelfsfristen. Trag Fristen als Wiedervorlage ein.";
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        oeffentlich_rechtlich: true,
        fristen: null,
        verjaehrung: null,
        hinweis_oeffentlich_rechtlich: hinweis,
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`PUT /api/verbindlichkeiten/akten/${ID}/oeffentlich-rechtlich`]: new Response(null, {
        status: 204,
      }),
    });
    const { container, rerender } = render(<Akte id={ID} />);
    // Im Überblick statt der Fristen, in der Forderung statt der Verjährung.
    expect(await screen.findAllByText(hinweis)).toHaveLength(1);
    expect(screen.getByText(/· öffentlich-rechtlich/)).toBeTruthy();
    expect(screen.queryByText("17.03.2025")).toBeNull();
    expect(screen.queryByText("Keine Fristen.")).toBeNull();
    // Restschuld und Status wie bei jeder Akte.
    expect(document.querySelector(".fm-kennzahl")?.textContent).toBe("862,34\u00a0€");
    expect(screen.getByText("Mahnverfahren")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    rerender(<Akte id={ID} reiter="forderung" />);
    // In der Forderung statt der Verjährung und statt der vollständigen Liste der Fristen.
    expect(screen.getAllByText(hinweis)).toHaveLength(2);
    expect(screen.queryByText("Verjährung tritt nicht von selbst ein.")).toBeNull();
    rerender(<Akte id={ID} reiter="einstellungen" />);
    fireEvent.click(
      screen.getByRole("button", { name: "Kennzeichen „öffentlich-rechtlich“ entfernen" }),
    );
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(true));
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(put!.url).toMatch(/\/oeffentlich-rechtlich$/);
    expect(JSON.parse(await put!.text())).toEqual({ oeffentlich_rechtlich: false });
  });

  it("kennzeichnet eine Akte als öffentlich-rechtlich, aber nicht mit der Stufe „lesen“", async () => {
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`PUT /api/verbindlichkeiten/akten/${ID}/oeffentlich-rechtlich`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Als öffentlich-rechtlich kennzeichnen" }),
    );
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(true));
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(JSON.parse(await put!.text())).toEqual({ oeffentlich_rechtlich: true });
    cleanup();
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: { ...DETAIL, stufe: "lesen" },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    expect(await screen.findByText(/Du darfst sie nur lesen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /öffentlich-rechtlich/ })).toBeNull();
  });

  it("zeigt an jedem Ende der Verjährung die Ampel, wie das Backend sie liefert", async () => {
    const zeile = {
      bestandteil: "hauptforderung",
      fall: "nicht_tituliert",
      beginn: "2022-01-01",
      hemmungstage: 0,
      neubeginn: null,
      norm: "§§ 195, 199 Abs. 1 BGB",
      hinweise: [],
    };
    const ende = (gegenstand: string, datum: string, ampel: string, tage_bis: number) => ({
      ...zeile,
      gegenstand: `hauptforderung: ${gegenstand}`,
      ende: datum,
      warnstufen: [],
      ampel,
      tage_bis,
    });
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        verjaehrung: [
          ende("ohne Warnung", "2026-12-31", "gruen", 31),
          ende("ab 30 Tagen", "2026-12-30", "gelb", 30),
          ende("am letzten Tag", "2026-11-30", "rot", 0),
          ende("abgelaufen", "2026-11-29", "rot", -1),
        ],
      },
    });
    render(<Akte id={ID} reiter="forderung" />);
    const tabelle = (await screen.findByText("Verjährung je Gegenstand")).closest("table");
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((z) =>
      [...z.children].slice(0, 3).map((zelle) => zelle.textContent),
    );
    expect(zeilen).toEqual([
      ["Grün", "Hauptforderung: ohne Warnung", "31.12.2026, noch 31 Tage"],
      ["Gelb", "Hauptforderung: ab 30 Tagen", "30.12.2026, noch 30 Tage"],
      ["Rot", "Hauptforderung: am letzten Tag", "30.11.2026, heute"],
      ["Rot", "Hauptforderung: abgelaufen", "29.11.2026, abgelaufen"],
    ]);
    // Dieselbe Darstellung wie im Fristen-Widget: Abzeichen mit Farbe und Wort.
    const abzeichen = [...(tabelle?.querySelectorAll("tbody .kern-badge") ?? [])];
    expect(abzeichen.map((a) => a.className)).toEqual([
      "kern-badge kern-badge--success",
      "kern-badge kern-badge--warning",
      "kern-badge kern-badge--danger",
      "kern-badge kern-badge--danger",
    ]);
    expect(await barrieren(tabelle as HTMLElement)).toEqual([]);
  });

  it("benennt den Gegenstand der Verjährung wie die Bestandteile", async () => {
    const zeile = {
      fall: "nicht_tituliert",
      beginn: "2025-01-01",
      ende: "2027-12-31",
      hemmungstage: 0,
      neubeginn: null,
      norm: "§§ 195, 199 Abs. 1 BGB",
      warnstufen: ["2027-12-01"],
      ampel: "gruen",
      tage_bis: 1000,
      hinweise: [],
    };
    const mitVerjaehrung = {
      ...DETAIL,
      bestandteile: [
        ...DETAIL.bestandteile,
        {
          kennung: "kosten-mahnung-2",
          art: "kosten_vorgerichtlich",
          betrag: "45.50",
          entstanden_am: null,
          faellig_am: "2024-03-01",
          kenntnis_am: null,
          zinsregeln: [],
        },
      ],
      verjaehrung: [
        { ...zeile, gegenstand: "hauptforderung", bestandteil: "hauptforderung" },
        {
          ...zeile,
          gegenstand: "hauptforderung: Zinsen 2024",
          bestandteil: "hauptforderung",
          hinweise: ["Neubeginn am 03.02.2025 (§ 212 Abs. 1 BGB)."],
        },
        { ...zeile, gegenstand: "kosten-mahnung-2", bestandteil: "kosten-mahnung-2" },
        {
          ...zeile,
          gegenstand: "kosten-mahnung-2: Zinsen bis Titulierung",
          bestandteil: "kosten-mahnung-2",
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitVerjaehrung });
    render(<Akte id={ID} reiter="forderung" />);
    const tabelle = (await screen.findByText("Verjährung je Gegenstand")).closest("table");
    expect(tabelle).toBeTruthy();
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((zeile) =>
      [...zeile.children].map((z) => z.textContent),
    );
    expect(zeilen.map((z) => z[1])).toEqual([
      "Hauptforderung",
      "Hauptforderung: Zinsen 2024",
      "Vorgerichtliche Kostenkosten-mahnung-2",
      "Vorgerichtliche Kosten: Zinsen bis Titulierungkosten-mahnung-2",
    ]);
    const kennungen = [...(tabelle?.querySelectorAll("tbody th .kern-body--small") ?? [])];
    expect(kennungen.map((k) => k.textContent)).toEqual(["kosten-mahnung-2", "kosten-mahnung-2"]);
    expect(zeilen[1]?.[4]).toBe("Neubeginn am 03.02.2025 (§ 212 Abs. 1 BGB).");
    expect(tabelle?.textContent).not.toContain("kosten_vorgerichtlich");
    expect(await barrieren(tabelle as HTMLElement)).toEqual([]);
  });

  it("nennt den Tag der Eröffnung und zeigt Rechtsgrund, Notiz und Einschätzung", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/texte`]: {
        rechtsgrund: "Werkvertrag",
        notiz: null,
        einschaetzung: null,
        nicht_lesbar: [],
      },
    });
    render(<Akte id={ID} reiter="notizen" />);
    expect(await screen.findByText(/eröffnet am 01\.03\.2024/)).toBeTruthy();
    expect(await screen.findByText("Werkvertrag")).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "Rechtsgrund, Notiz und Einschätzung" }),
    ).toBeTruthy();
  });

  it("verlinkt die Angaben zum Gläubiger", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    const link = await screen.findByRole("link", { name: "Angaben zum Gläubiger" });
    expect(link.getAttribute("href")).toBe(`#/glaeubiger/${DETAIL.glaeubiger_id}`);
  });

  it("verlinkt die Schreiben zur Akte", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    const link = await screen.findByRole("link", { name: "Schreiben entwerfen" });
    expect(link.getAttribute("href")).toBe(`#/akten/${ID}/schreiben`);
  });

  it("zeigt Schriftverkehr, Ereignisse und Zahlungen in einem Verlauf", async () => {
    const mitSchriftverkehr = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "3c2b1a0f-9e8d-4c7b-a6f5-e4d3c2b1a0f9",
          typ: "anerkenntnis",
          datum: "2025-03-04",
          uhrzeit: "14:05",
          storniert: false,
        },
        {
          id: "2b1a0f9e-8d7c-4b6a-95e4-d3c2b1a0f9e8",
          typ: "schriftverkehr",
          datum: "2025-03-04",
          uhrzeit: "09:30",
          richtung: "eingehend",
          art: "Brief",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitSchriftverkehr });
    render(<Akte id={ID} reiter="verlauf" />);
    // Ein Zeitstrahl für alles, das Neueste oben; keine eigene Seite „Chronik“ mehr.
    await screen.findByText("04.03.2025, 14:05 Uhr");
    const punkte = [...document.querySelectorAll(".fm-zeitstrahl__punkt")];
    expect(punkte.map((p) => p.querySelector("h3")?.textContent)).toEqual([
      "Anerkenntnis",
      "Schriftverkehr",
      "Zahlung",
    ]);
    expect(punkte[1]!.textContent).toContain("Eingehend · Brief");
    expect(screen.queryByRole("link", { name: "Chronik" })).toBeNull();
  });

  it("zeigt die Rate eines Ratenplans", async () => {
    const mitRatenplan = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "8b7a6c5d-4e3f-4a2b-9c1d-0e9f8a7b6c5d",
          typ: "ratenplan_vereinbart",
          datum: "2025-01-02",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: "50.00",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitRatenplan });
    render(<Akte id={ID} reiter="verlauf" />);
    expect(await screen.findByText("Rate 50,00 €")).toBeTruthy();
  });

  it("zeigt Umfang und Betrag am Merkmal und am Ereignis des Bestreitens (E-57)", async () => {
    const bestritten = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "6c5b4a39-2817-4f06-9e5d-4c3b2a190807",
          typ: "forderung_bestritten",
          datum: "2025-03-01",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: null,
          umfang: "teilweise",
          bestritten_betrag: "250.50",
          storniert: false,
        },
      ],
      status: {
        ...DETAIL.status,
        merkmale: ["bestritten"],
        bestreiten: { seit: "2025-03-01", umfang: "teilweise", betrag: "250.50" },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: bestritten });
    const { rerender } = render(<Akte id={ID} />);
    expect(
      await screen.findByText("Bestritten (teilweise bestritten: 250,50 €, seit 01.03.2025)"),
    ).toBeTruthy();
    rerender(<Akte id={ID} reiter="verlauf" />);
    // Angabe, keine Rechengröße: Vor den Angaben steht kein Betrag.
    const text = await screen.findByText("teilweise bestritten: 250,50 €", { selector: "p" });
    expect(text.closest("li")!.querySelector("h3")!.textContent).toBe("Forderung bestritten");
  });

  it("zeigt Angebot und Vereinbarung eines Vergleichs am Merkmal und am Ereignis (E-58)", async () => {
    const ereignis = {
      versaeumnisurteil: false,
      bekanntgabe_am: null,
      gericht_land: null,
      storniert: false,
    };
    const vergleich = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          ...ereignis,
          id: "5b4a3928-1706-4f95-8e4d-3b2a19080706",
          typ: "vergleich_angeboten",
          datum: "2025-03-01",
          betrag: "600.00",
          rate: null,
          von: "glaeubiger",
          gueltig_bis: "2025-07-31",
        },
        {
          ...ereignis,
          id: "4a392817-0605-4e84-9d3c-2a1908070605",
          typ: "vergleich_vereinbart",
          datum: "2025-04-01",
          betrag: "550.00",
          rate: "50.00",
          zahlbar_bis: "2025-12-31",
        },
      ],
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_offen", "vergleich_vereinbart"],
        vergleichsangebot: {
          seit: "2025-03-01",
          von: "glaeubiger",
          betrag: "600.00",
          gueltig_bis: "2025-07-31",
        },
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: "50.00",
        },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: vergleich });
    const { rerender } = render(<Akte id={ID} />);
    expect(
      await screen.findByText(
        "Vergleich angeboten (600,00 €, vom Gläubiger, gültig bis 31.07.2025, seit 01.03.2025), " +
          "Vergleich vereinbart (550,00 €, zahlbar bis 31.12.2025, Rate 50,00 €, seit 01.04.2025)",
      ),
    ).toBeTruthy();
    rerender(<Akte id={ID} reiter="verlauf" />);
    // Der Betrag des Vergleichs vor seinen Angaben.
    expect(
      await screen.findByText("600,00 € · vom Gläubiger, gültig bis 31.07.2025", { selector: "p" }),
    ).toBeTruthy();
    expect(
      screen.getByText("550,00 € · zahlbar bis 31.12.2025, Rate 50,00 €", { selector: "p" }),
    ).toBeTruthy();
  });

  it("zeigt Umfang und Bestandteile eines Erlasses am Ereignis (E-58)", async () => {
    const erlass = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "3928170a-0605-4e84-9d3c-2a1908070605",
          typ: "erlass",
          datum: "2025-05-20",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          storniert: false,
          betrag: "50.00",
          umfang: "betrag",
          bestandteile: ["hauptforderung"],
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: erlass });
    render(<Akte id={ID} reiter="verlauf" />);
    const text = await screen.findByText("50,00 € · ein Betrag, nur auf: Hauptforderung", {
      selector: "p",
    });
    expect(text.closest("li")!.querySelector("h3")!.textContent).toBe("Erlass");
  });

  it("schlägt nach bezahltem Vergleich den Erlass des Rests vor und bucht erst auf Klick", async () => {
    const bezahlt = {
      ...DETAIL,
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_vereinbart"],
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: null,
          rest_erlassen: true,
        },
      },
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: bezahlt,
      [`POST /api/verbindlichkeiten/akten/${ID}/ereignisse`]: { id: "e1" },
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Vorschlag: den Rest erlassen/)).toBeTruthy();
    // Den Verlauf fragt die Seite mit POST ab; gebucht ist noch nichts.
    const gebucht = () =>
      anfragen(attrappe).some((a) => a.method === "POST" && !a.url.endsWith("/chronik"));
    expect(gebucht()).toBe(false);
    const datum = screen.getByLabelText("Tag des Erlasses") as HTMLInputElement;
    expect(datum.value).toBe("2025-06-30");
    fireEvent.change(datum, { target: { value: "2025-06-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Rest erlassen" }));
    await waitFor(() => expect(gebucht()).toBe(true));
    const post = anfragen(attrappe).find(
      (a) => a.method === "POST" && !a.url.endsWith("/chronik"),
    );
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "erlass",
      datum: "2025-06-01",
      umfang: "rest",
    });
  });

  it("zeigt den Vorschlag mit der Stufe „lesen“ ohne Knopf", async () => {
    const bezahlt = {
      ...DETAIL,
      stufe: "lesen",
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_vereinbart"],
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: null,
          rest_erlassen: true,
        },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: bezahlt });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Vorschlag: den Rest erlassen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Rest erlassen" })).toBeNull();
  });

  it("nennt ein Bestreiten ohne Umfang nur mit seinem Beginn", async () => {
    const alt = {
      ...DETAIL,
      status: {
        ...DETAIL.status,
        merkmale: ["bestritten"],
        bestreiten: { seit: "2025-03-01", umfang: null, betrag: null },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: alt });
    render(<Akte id={ID} />);
    expect(await screen.findByText("Bestritten (seit 01.03.2025)")).toBeTruthy();
  });

  it("zeigt am Merkmal „ruht“, dass Fristen und Verjährung weiterlaufen", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2025-03-01T10:00:00") });
    const ruhend = { ...DETAIL, status: { ...DETAIL.status, merkmale: ["ruhend"] } };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: ruhend });
    render(<Akte id={ID} />);
    // Als Etikett im Kopf und unter den Merkmalen.
    expect(await screen.findAllByText("Ruht")).toHaveLength(2);
    expect(screen.getByText(/Fristen und Verjährung laufen weiter/)).toBeTruthy();
    // Die Fristen stehen weiter da.
    expect(screen.getByText("Ende 17.03.2025")).toBeTruthy();
  });

  it("zeigt die Angaben zur Eintragungsanordnung", async () => {
    const mitEintragung = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "7c6b5a4d-3e2f-4a1b-8c9d-0f1e2d3c4b5a",
          typ: "eintragungsanordnung",
          datum: "2025-03-01",
          versaeumnisurteil: false,
          bekanntgabe_am: "2025-03-04",
          gericht_land: null,
          betrag: null,
          rate: null,
          dr_aktenzeichen: "DR II 123/26",
          gerichtsvollzieher: "Gerichtsvollzieherin Beispiel",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitEintragung });
    render(<Akte id={ID} reiter="verlauf" />);
    expect(
      await screen.findByText(
        "Bekanntgabe 04.03.2025 · DR II 123/26 · Gerichtsvollzieherin Beispiel",
      ),
    ).toBeTruthy();
  });

  it("zeigt Vertreter und Aktenzeichen; Aktenzeichen lassen sich löschen", async () => {
    const inkasso = {
      id: "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7",
      name: "Beispiel Forderungsdienst",
      art: "inkasso",
    };
    const zeichenId = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e";
    const mitVertreter = {
      ...DETAIL,
      aktenzeichen: [
        ...DETAIL.aktenzeichen,
        { id: zeichenId, stelle: "vertreter", aktenzeichen: "INK-99/25", vertreter: inkasso },
      ],
      vertreter: inkasso,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "8d7c6b5a-4e3f-4a2b-9c1d-0e9f8a7b6c5d",
          typ: "vertreterwechsel",
          datum: "2025-01-10",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: null,
          dr_aktenzeichen: null,
          gerichtsvollzieher: null,
          storniert: false,
          vertreter: inkasso,
        },
      ],
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: mitVertreter,
      [`DELETE /api/verbindlichkeiten/akten/${ID}/aktenzeichen/${zeichenId}`]: new Response(null, {
        status: 204,
      }),
    });
    const { rerender } = render(<Akte id={ID} reiter="forderung" />);
    expect(await screen.findByRole("heading", { name: "Vertreter und Aktenzeichen" })).toBeTruthy();
    expect(screen.getByText(/Aktenzeichen des Gläubigers AZ-7/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Beispiel Forderungsdienst" });
    expect(link.getAttribute("href")).toBe(`#/vertreter/${inkasso.id}`);
    expect(screen.getByText("INK-99/25")).toBeTruthy();
    expect(screen.getByText(/Vertreter: Beispiel Forderungsdienst/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen INK-99/25 löschen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
    // Der Vertreterwechsel nennt den neuen Vertreter in der Ereignisliste.
    rerender(<Akte id={ID} reiter="verlauf" />);
    expect(await screen.findByText("Beispiel Forderungsdienst", { selector: "p" })).toBeTruthy();
  });

  it("zeigt die Titel und an der Zustellung den Titel, auf den sie verweist", async () => {
    const bescheid = {
      id: "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d",
      art: "vollstreckungsbescheid",
      stelle: "Amtsgericht Beispielstadt",
      land: "BY",
      aktenzeichen: "25-0000001-0-1",
      erlassen_am: "2025-02-03",
      nachweis: "liegt_vor",
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        titel: [bescheid],
        ereignisse: [
          {
            id: "5e4d3c2b-1a0f-4e9d-8c7b-6a5f4e3d2c1b",
            typ: "zustellung_vollstreckungsbescheid",
            datum: "2025-02-10",
            versaeumnisurteil: false,
            bekanntgabe_am: null,
            gericht_land: null,
            betrag: null,
            rate: null,
            dr_aktenzeichen: null,
            gerichtsvollzieher: null,
            storniert: false,
            vertreter: null,
            titel_id: bescheid.id,
          },
        ],
      },
    });
    const { rerender } = render(<Akte id={ID} reiter="forderung" />);
    expect(await screen.findByRole("heading", { name: "Titel" })).toBeTruthy();
    // Einmal im Abschnitt „Titel“, einmal an der Zustellung im Verlauf.
    const text = "Vollstreckungsbescheid · Amtsgericht Beispielstadt · 25-0000001-0-1";
    expect(screen.getAllByText(text)).toHaveLength(1);
    rerender(<Akte id={ID} reiter="verlauf" />);
    expect(await screen.findAllByText(text)).toHaveLength(1);
  });

  it("nennt ohne Vertreter den Gläubiger als Schreibenden", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} reiter="forderung" />);
    expect(
      await screen.findByText("Kein Vertreter am Stichtag – der Gläubiger schreibt selbst."),
    ).toBeTruthy();
  });

  it("fügt ein Aktenzeichen eines Vertreters hinzu", async () => {
    const inkasso = {
      id: "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7",
      name: "Beispiel Forderungsdienst",
      art: "inkasso",
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      "/api/verbindlichkeiten/vertreter": [inkasso],
      [`POST /api/verbindlichkeiten/akten/${ID}/aktenzeichen`]: { id: "z1" },
    });
    render(<Akte id={ID} reiter="forderung" />);
    const formular = await screen.findByRole("form", { name: "Aktenzeichen hinzufügen" });
    expect(formular).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Stelle"), { target: { value: "vertreter" } });
    // Ohne Wahl des Vertreters geht nichts hinaus.
    fireEvent.change(screen.getByLabelText("Aktenzeichen"), { target: { value: "INK-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen hinzufügen" }));
    expect(await screen.findByText(/Wähle den Vertreter/)).toBeTruthy();
    await screen.findByRole("option", { name: "Beispiel Forderungsdienst (Inkassounternehmen)" });
    const auswahl = screen
      .getAllByLabelText("Vertreter")
      .find((e) => e.id === "az-vertreter") as HTMLSelectElement;
    fireEvent.change(auswahl, { target: { value: inkasso.id } });
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen hinzufügen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).some((a) => a.url.endsWith("/aktenzeichen"))).toBe(true),
    );
    const post = anfragen(attrappe).find((a) => a.url.endsWith("/aktenzeichen"));
    expect(JSON.parse(await post!.text())).toEqual({
      stelle: "vertreter",
      aktenzeichen: "INK-1",
      vertreter_id: inkasso.id,
    });
  });

  it("zeigt die Dokumente der Akte", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} reiter="dokumente" />);
    expect(await screen.findByRole("heading", { name: "Dokumente" })).toBeTruthy();
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
    // Hochgeladen wird über den Dialog im Kopf, nicht in der Liste.
    expect(screen.queryByRole("form", { name: "Dokument hochladen" })).toBeNull();
  });

  it("löscht eine Akte mit Buchungen nicht, sondern verweist aufs Schließen", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    expect(await screen.findByRole("heading", { name: "Akte löschen" })).toBeTruthy();
    expect(screen.getByText(/Diese Akte hat Buchungen/).textContent).toContain(
      "Ereignis „Akte geschlossen“",
    );
    expect(screen.queryByRole("button", { name: "Akte löschen" })).toBeNull();
  });

  it("löscht eine Akte ohne Buchungen erst nach Rückfrage und nennt, was verschwindet", async () => {
    window.location.hash = `#/akten/${ID}`;
    const attrappe = bildeApiNach({
      [`GET /api/verbindlichkeiten/akten/${ID}`]: OHNE_BUCHUNGEN,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`DELETE /api/verbindlichkeiten/akten/${ID}`]: new Response(null, { status: 204 }),
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    fireEvent.click(await screen.findByRole("button", { name: "Akte löschen" }));
    const frage = screen.getByRole("group", { name: /endgültig löschen\?/ });
    expect(frage.textContent).toContain("1 Ereignis");
    expect(frage.textContent).toContain("2 Dokumente mit ihren Dateien");
    expect(frage.textContent).toContain("3 Wiedervorlagen");
    expect(frage.textContent).toContain("der Gläubiger „Muster Inkasso“");
    expect(frage.textContent).toContain("In älteren Sicherungen bleibt sie bis zu deren Ablauf");
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: /endgültig löschen\?/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Akte löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() => expect(window.location.hash).toBe("#/akten"));
    const geloescht = anfragen(attrappe).find((a) => a.method === "DELETE");
    expect(new URL(geloescht!.url).pathname).toBe(`/api/verbindlichkeiten/akten/${ID}`);
    window.location.hash = "";
  });

  it("schließt eine Akte als irrtümlich angelegt erst nach Rückfrage mit Zahl der Stornos", async () => {
    const attrappe = bildeApiNach({
      [`GET /api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`POST /api/verbindlichkeiten/akten/${ID}/irrtuemlich`]: new Response(null, { status: 204 }),
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Als irrtümlich angelegt schließen" }),
    );
    const frage = screen.getByRole("group", { name: /als irrtümlich angelegt schließen\?/ });
    expect(frage.textContent).toContain("3 Buchungen werden storniert");
    expect(frage.textContent).toContain("Die Buchungen bleiben sichtbar");
    // Den Verlauf fragt die Seite mit POST ab; gebucht ist noch nichts.
    const gebucht = () =>
      anfragen(attrappe).some((a) => a.method === "POST" && !a.url.endsWith("/chronik"));
    expect(gebucht()).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: /als irrtümlich angelegt schließen\?/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Als irrtümlich angelegt schließen" }));
    const geladen = anfragen(attrappe).filter((a) => a.method === "GET").length;
    fireEvent.click(screen.getByRole("button", { name: "Stornieren und schließen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "GET").length).toBeGreaterThan(geladen),
    );
    const gesendet = anfragen(attrappe).find((a) => a.method === "POST");
    expect(new URL(gesendet!.url).pathname).toBe(`/api/verbindlichkeiten/akten/${ID}/irrtuemlich`);
  });

  it("nennt den Grund, wenn die Akte sich nicht als irrtümlich schließen lässt", async () => {
    const grund = "Die Akte hat eine Festschreibung; deren Buchungen werden nie storniert.";
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        irrtuemlich: { geschlossen: false, moeglich: false, stornos: 0, grund },
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    expect(await screen.findByText(grund)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
  });

  it("bietet das irrtümliche Schließen ohne Buchungen nicht an", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: OHNE_BUCHUNGEN,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    await screen.findByRole("button", { name: "Akte löschen" });
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
  });

  it("eine als irrtümlich angelegt geschlossene Akte nimmt nichts mehr an", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: IRRTUEMLICH,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const { rerender } = render(<Akte id={ID} />);
    expect(
      await screen.findByText(/Diese Akte ist als irrtümlich angelegt geschlossen/),
    ).toBeTruthy();
    // Keine Knopfleiste zum Erfassen.
    expect(screen.queryByRole("group", { name: "Erfassen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Zahlung erfassen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Ereignis erfassen" })).toBeNull();
    rerender(<Akte id={ID} reiter="verlauf" />);
    expect(screen.queryByRole("button", { name: "Stornieren" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Löschen" })).toBeNull();
    rerender(<Akte id={ID} reiter="einstellungen" />);
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
    rerender(<Akte id={ID} reiter="forderung" />);
    expect(screen.queryByRole("button", { name: "Bestandteil hinzufügen" })).toBeNull();
    // Aktenzeichen bleiben pflegbar, damit Post sich der Akte weiter zuordnen lässt (E-59).
    expect(screen.getByRole("form", { name: "Aktenzeichen hinzufügen" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Aktenzeichen AZ-7 löschen" })).toBeTruthy();
    // Titel ebenso: Sie sind Angaben des Nutzers wie die Aktenzeichen.
    expect(screen.getByRole("form", { name: "Titel hinzufügen" })).toBeTruthy();
    rerender(<Akte id={ID} reiter="dokumente" />);
    // Dokumente bleiben les- und löschbar (P-10). Gewartet wird, bis die Liste geladen ist;
    // sonst fragt sie erst nach dem Test an, wenn fetch schon nicht mehr nachgebildet ist.
    expect(await screen.findByRole("heading", { name: "Dokumente" })).toBeTruthy();
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
  });

  it("bietet mit der Stufe „lesen“ nur das Ansehen an (E-54)", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        loeschung: OHNE_BUCHUNGEN.loeschung,
        stufe: "lesen",
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const { rerender } = render(<Akte id={ID} />);
    expect(await screen.findByText(/Du darfst sie nur lesen/)).toBeTruthy();
    expect(document.querySelector(".fm-kennzahl")?.textContent).toBe("862,34\u00a0€");
    // Ohne Recht zum Bearbeiten keine Knöpfe zum Erfassen.
    expect(screen.queryByRole("group", { name: "Erfassen" })).toBeNull();
    expect(screen.queryByRole("button", { name: /erfassen|anlegen|eintragen|hochladen/ })).toBeNull();
    // Schreiben als Entwurf gehen auch mit „lesen“.
    expect(screen.getByRole("link", { name: "Schreiben entwerfen" })).toBeTruthy();
    for (const reiter of ["verlauf", "forderung", "dokumente", "einstellungen"] as const) {
      rerender(<Akte id={ID} reiter={reiter} />);
      for (const formular of [
        "Bestandteil",
        "Zahlung",
        "Ereignis",
        "Dokument hochladen",
        "Aktenzeichen hinzufügen",
        "Titel hinzufügen",
      ]) {
        expect(screen.queryByRole("form", { name: formular })).toBeNull();
      }
      expect(screen.queryByRole("button", { name: "Aktenzeichen AZ-7 löschen" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Stornieren" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Akte löschen" })).toBeNull();
      expect(
        screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" }),
      ).toBeNull();
      expect(screen.queryByRole("heading", { name: "Wer sieht diese Akte?" })).toBeNull();
    }
    // Erst nach dem Laden der Liste enden, sonst fragt sie nach dem Test an.
    rerender(<Akte id={ID} reiter="dokumente" />);
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
  });

  it("lässt mit der Stufe „bearbeiten“ erfassen, aber nicht löschen oder freigeben", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: { ...DETAIL, stufe: "bearbeiten" },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const { rerender } = render(<Akte id={ID} />);
    expect(await screen.findByText(/Du darfst sie lesen und bearbeiten/)).toBeTruthy();
    for (const knopf of [
      "Zahlung erfassen",
      "Ereignis erfassen",
      "Wiedervorlage anlegen",
      "Schriftverkehr eintragen",
      "Dokument hochladen",
    ]) {
      expect(screen.getByRole("button", { name: knopf })).toBeTruthy();
    }
    rerender(<Akte id={ID} reiter="forderung" />);
    expect(screen.getByRole("form", { name: "Bestandteil" })).toBeTruthy();
    rerender(<Akte id={ID} reiter="verlauf" />);
    expect(await screen.findByRole("button", { name: "Stornieren" })).toBeTruthy();
    rerender(<Akte id={ID} reiter="einstellungen" />);
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Wer sieht diese Akte?" })).toBeNull();
  });

  it("zeigt dem Eigentümer, wer die Akte sieht; nach dem Abgeben geht es zur Liste", async () => {
    const jonas = {
      id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c",
      anmeldename: "jonas",
      verwalter: false,
      ich: false,
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`/api/verbindlichkeiten/akten/${ID}/freigaben`]: [],
      "/api/benutzer": [jonas],
      "/api/haushalt": { betriebsart: "haushalt_getrennt", bundesland: "SH" },
      [`POST /api/verbindlichkeiten/akten/${ID}/uebertragung`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Akte id={ID} reiter="einstellungen" />);
    expect(await screen.findByRole("heading", { name: "Wer sieht diese Akte?" })).toBeTruthy();
    expect(screen.queryByText(/Diese Akte gehört einer anderen Person/)).toBeNull();
    fireEvent.change(await screen.findByLabelText("Neue Eigentümerin oder neuer Eigentümer"), {
      target: { value: jonas.id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    await waitFor(() => expect(window.location.hash).toBe("#/akten"));
    window.location.hash = "";
  });

  describe("Übernahme mit Stand (E-65)", () => {
    const NEBENFORDERUNG = {
      kennung: "nebenforderung",
      art: "nebenforderung_unaufgeteilt",
      betrag: "250.00",
      entstanden_am: null,
      faellig_am: null,
      kenntnis_am: null,
      zinsregeln: [],
      aufgeteilt_am: null,
    };
    const UEBERNOMMEN = {
      ...DETAIL,
      bestandteile: [...DETAIL.bestandteile, NEBENFORDERUNG],
      ereignisse: [
        {
          id: "7c6b5a4d-3e2f-4a1b-9c8d-7e6f5a4b3c2d",
          typ: "stand_uebernommen",
          datum: "2025-06-01",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          storniert: false,
          bestandteile: [],
        },
      ],
      berechnung: {
        ...DETAIL.berechnung,
        nebenforderung: "250.00",
        restschuld: "1112.34",
      },
      verjaehrung: [
        {
          gegenstand: "nebenforderung",
          bestandteil: "nebenforderung",
          ende: null,
          norm: "",
          hinweise: [],
          ampel: null,
          tage_bis: null,
          fehlt: "aufteilung",
        },
      ],
      status: {
        ...DETAIL.status,
        status: "offen",
        merkmale: ["stand_uebernommen"],
      },
      fehlende_angaben: [
        {
          angabe: "aufteilung",
          bestandteil: "nebenforderung",
          titel_id: null,
          ereignis_id: null,
        },
      ],
    };

    it("zeigt Nebenforderung, was fehlt, und die Verjährung erst nach Aufteilung", async () => {
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: UEBERNOMMEN });
      const { rerender } = render(<Akte id={ID} />);
      await screen.findByRole("heading", { name: "Muster Inkasso" });
      expect(
        screen.getByText("Nebenforderung, noch nicht aufgeteilt", {
          selector: "dt",
        }),
      ).toBeTruthy();
      expect(screen.getByText("250,00 €", { selector: "dd" })).toBeTruthy();
      expect(screen.getByRole("heading", { name: "Was fehlt" })).toBeTruthy();
      expect(
        screen.getByRole("button", { name: "Als vollständig markieren" }),
      ).toBeTruthy();
      rerender(<Akte id={ID} reiter="forderung" />);
      expect(screen.getByText("erst nach Aufteilung")).toBeTruthy();
      expect(
        screen.getByRole("button", { name: "Nebenforderung aufteilen" }),
      ).toBeTruthy();
      // Das Ereignis der Übernahme bleibt; es lässt sich nicht löschen.
      rerender(<Akte id={ID} reiter="verlauf" />);
      expect(
        await screen.findByText("Stand übernommen", { selector: "h3" }),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Löschen" })).toBeNull();
    });

    it("markiert eine aufgeteilte Nebenforderung und bietet kein Aufteilen mehr an", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...UEBERNOMMEN,
          bestandteile: [
            ...DETAIL.bestandteile,
            { ...NEBENFORDERUNG, aufgeteilt_am: "2025-06-10" },
          ],
          fehlende_angaben: [],
        },
      });
      render(<Akte id={ID} reiter="forderung" />);
      expect(
        await screen.findByText(
          "Nebenforderung, noch nicht aufgeteilt: aufgeteilt am 10.06.2025",
        ),
      ).toBeTruthy();
      expect(
        screen.queryByRole("button", { name: "Nebenforderung aufteilen" }),
      ).toBeNull();
    });

    it("ohne das Merkmal kein Abschnitt „Was fehlt“", async () => {
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
      render(<Akte id={ID} />);
      await screen.findByRole("heading", { name: "Muster Inkasso" });
      expect(screen.queryByRole("heading", { name: "Was fehlt" })).toBeNull();
      expect(
        screen.queryByText("Nebenforderung, noch nicht aufgeteilt", {
          selector: "dt",
        }),
      ).toBeNull();
    });
  });

  describe("Kopf, Knopfleiste und Reiter (Entwurf vom 21.12.2026)", () => {
    it("rückt den aktiven Reiter waagerecht in die Leiste, ohne die Seite zu bewegen", async () => {
      // Schmale Leiste von 0 bis 390 px; der aktive Reiter liegt je nach Lage außerhalb.
      let aktiv = { left: 500, right: 600 };
      const rechteck = vi
        .spyOn(HTMLElement.prototype, "getBoundingClientRect")
        .mockImplementation(function (this: HTMLElement) {
          const r = this.matches("nav.fm-reiter")
            ? { left: 0, right: 390 }
            : this.getAttribute("aria-current") === "page"
              ? aktiv
              : { left: 0, right: 0 };
          const breite = r.right - r.left;
          return { ...r, top: 0, bottom: 0, x: r.left, y: 0, width: breite, height: 0 } as DOMRect;
        });
      const seite = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
      const { rerender } = render(<Akte id={ID} reiter="dokumente" />);
      const leiste = await screen.findByRole("navigation", { name: "Bereiche der Akte" });
      // Rechts hinaus: so weit, dass das rechte Ende sichtbar ist.
      await waitFor(() => expect(leiste.scrollLeft).toBe(210));
      // Beim Wechsel nach links hinaus: so weit zurück, dass der Anfang sichtbar ist.
      aktiv = { left: -150, right: -50 };
      rerender(<Akte id={ID} reiter="ueberblick" />);
      await waitFor(() => expect(leiste.scrollLeft).toBe(60));
      // Liegt er schon in der Leiste, bleibt alles, wie es ist.
      aktiv = { left: 100, right: 200 };
      rerender(<Akte id={ID} reiter="verlauf" />);
      await screen.findByRole("region", { name: "Verlauf" });
      expect(leiste.scrollLeft).toBe(60);
      expect(seite).not.toHaveBeenCalled();
      rechteck.mockRestore();
      seite.mockRestore();
    });

    it("hat je Reiter eine eigene Adresse und markiert den aktuellen", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          kopf: { ...DETAIL.kopf, verlauf: 12, dokumente: 1 },
        },
        [`/api/verbindlichkeiten/akten/${ID}/wiedervorlagen`]: [],
      });
      const { rerender } = render(<Akte id={ID} />);
      const leiste = await screen.findByRole("navigation", { name: "Bereiche der Akte" });
      const links = within(leiste).getAllByRole("link");
      expect(links.map((a) => a.getAttribute("href"))).toEqual([
        `#/akten/${ID}`,
        `#/akten/${ID}/verlauf`,
        `#/akten/${ID}/wiedervorlagen`,
        `#/akten/${ID}/forderung`,
        `#/akten/${ID}/notizen`,
        `#/akten/${ID}/dokumente`,
        `#/akten/${ID}/einstellungen`,
      ]);
      // Zahlen an Verlauf und Dokumente, bei 0 offenen Wiedervorlagen keine.
      expect(links.map((a) => a.textContent)).toEqual([
        "Überblick",
        "Verlauf12 Einträge",
        "Wiedervorlagen",
        "Forderung",
        "Notizen",
        "Dokumente1 Eintrag",
        "Einstellungen",
      ]);
      expect(links.filter((a) => a.getAttribute("aria-current") === "page")).toEqual([links[0]]);
      rerender(<Akte id={ID} reiter="wiedervorlagen" />);
      const aktuell = within(screen.getByRole("navigation", { name: "Bereiche der Akte" }))
        .getAllByRole("link")
        .filter((a) => a.getAttribute("aria-current") === "page");
      expect(aktuell.map((a) => a.textContent)).toEqual(["Wiedervorlagen"]);
      expect(await screen.findByText("Keine Wiedervorlagen.")).toBeTruthy();
    });

    it("zeigt in den Kurzangaben, was das Backend liefert, und verlinkt den Reiter", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          kopf: {
            ...DETAIL.kopf,
            wiedervorlagen: {
              offen: 3,
              ueberfaellig: 2,
              erste_betreff: "Antwort auf das Ratenangebot",
              erste_faellig_am: "2025-05-02",
              erste_stand: "ueberfaellig",
            },
            verjaehrung: {
              ...DETAIL.kopf.verjaehrung,
              stand: "berechnet",
              ende: "2027-12-31",
              ampel: "gruen",
              tage_bis: 914,
              art: "hauptforderung",
            },
            fehlende_angaben: 2,
          },
        },
      });
      render(<Akte id={ID} />);
      const wv = (await screen.findByText("2 überfällig")).closest("a")!;
      expect(wv.getAttribute("href")).toBe(`#/akten/${ID}/wiedervorlagen`);
      expect(wv.textContent).toContain("Älteste: Antwort auf das Ratenangebot");
      const vj = screen.getByText("31.12.2027").closest("a")!;
      expect(vj.getAttribute("href")).toBe(`#/akten/${ID}/forderung?ziel=verjaehrung`);
      expect(vj.textContent).toContain("Frühestes Ende, Hauptforderung");
      const wf = screen.getByText("2 Angaben").closest("a")!;
      expect(wf.getAttribute("href")).toBe(`#/akten/${ID}?ziel=was-fehlt`);
      // Keine internen Kennungen im Kopf.
      const kopf = document.querySelector(".fm-aktenkopf")!;
      expect(kopf.textContent).not.toContain("hauptforderung");
    });

    it("öffnet Zahlung erfassen als Dialog und schließt ihn mit Escape", async () => {
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
      render(<Akte id={ID} />);
      const knopf = await screen.findByRole("button", { name: "Zahlung erfassen" });
      expect(knopf.className).toContain("kern-btn--primary");
      expect(screen.queryByRole("form", { name: "Zahlung" })).toBeNull();
      fireEvent.click(knopf);
      const dialog = document.querySelector("dialog")!;
      expect(dialog.open).toBe(true);
      expect(within(dialog).getByRole("form", { name: "Zahlung" })).toBeTruthy();
      expect(dialog.contains(document.activeElement)).toBe(true);
      fireEvent.keyDown(document.activeElement!, { key: "Escape" });
      expect(document.querySelector("dialog")).toBeNull();
      expect(document.activeElement).toBe(knopf);
    });

    it("erfasst Schriftverkehr im Dialog und bietet danach das Anerkenntnis an (E-57)", async () => {
      const attrappe = bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
        [`POST /api/verbindlichkeiten/akten/${ID}/schriftverkehr`]: { id: "s1" },
      });
      render(<Akte id={ID} />);
      fireEvent.click(await screen.findByRole("button", { name: "Schriftverkehr eintragen" }));
      const dialog = document.querySelector("dialog")!;
      fireEvent.change(within(dialog).getByLabelText("Datum"), {
        target: { value: "2025-03-05" },
      });
      fireEvent.change(within(dialog).getByRole("textbox", { name: /^Text/ }), {
        target: { value: "Erfundener Brief." },
      });
      fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));
      expect(
        await within(dialog).findByRole("button", { name: "Als Anerkenntnis erfassen" }),
      ).toBeTruthy();
      // Erfasst wird das Anerkenntnis erst auf Klick.
      expect(
        anfragen(attrappe).filter((a) => new URL(a.url).pathname.endsWith("/ereignisse")),
      ).toEqual([]);
      fireEvent.click(within(dialog).getByRole("button", { name: "Fertig" }));
      expect(document.querySelector("dialog")).toBeNull();
    });

    it("lädt nach „Wiedervorlage anlegen“ die Liste im Reiter und die Akte neu", async () => {
      const liste = `/api/verbindlichkeiten/akten/${ID}/wiedervorlagen`;
      const attrappe = bildeApiNach({
        [`GET /api/verbindlichkeiten/akten/${ID}`]: DETAIL,
        [`GET ${liste}`]: [],
        [`POST ${liste}`]: { id: "w1" },
      });
      render(<Akte id={ID} reiter="wiedervorlagen" />);
      await screen.findByText("Keine Wiedervorlagen.");
      const abrufe = (pfad: string) =>
        anfragen(attrappe).filter(
          (a) => a.method === "GET" && new URL(a.url).pathname === pfad,
        ).length;
      expect(abrufe(liste)).toBe(1);
      fireEvent.click(screen.getByRole("button", { name: "Wiedervorlage anlegen" }));
      const dialog = document.querySelector("dialog")!;
      fireEvent.change(within(dialog).getByLabelText("Betreff"), {
        target: { value: "Erfundene Rückfrage" },
      });
      fireEvent.change(within(dialog).getByLabelText("Fällig am"), {
        target: { value: "2025-07-15" },
      });
      fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));
      await waitFor(() => expect(abrufe(liste)).toBe(2));
      expect(abrufe(`/api/verbindlichkeiten/akten/${ID}`)).toBe(2);
      expect(document.querySelector("dialog")).toBeNull();
    });

    it("springt aus „Was fehlt“ zum Abschnitt und setzt den Fokus dorthin", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          status: { ...DETAIL.status, merkmale: ["stand_uebernommen"] },
          fehlende_angaben: [
            { angabe: "titel", bestandteil: null, titel_id: null, ereignis_id: null },
          ],
          kopf: { ...DETAIL.kopf, fehlende_angaben: 1 },
        },
      });
      render(<Akte id={ID} reiter="ueberblick" ziel="was-fehlt" />);
      await screen.findByRole("heading", { name: "Was fehlt" });
      await waitFor(() => expect(document.activeElement?.id).toBe("was-fehlt"));
      expect(document.activeElement?.getAttribute("tabindex")).toBe("-1");
    });

    it("springt zu einer Wiedervorlage, auch wenn die Liste erst nach der Akte lädt", async () => {
      const wv = "6e5d4c3b-2a19-4807-b6f5-e4d3c2b1a098";
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
        [`/api/verbindlichkeiten/akten/${ID}/wiedervorlagen`]: [
          {
            id: wv,
            betreff: "Erfundener Betreff",
            kategorie: "wiedervorlage",
            faellig_am: "2025-06-28",
            erledigt_am: null,
            notiz: null,
            notiz_nicht_lesbar: false,
            stand: "offen",
            angelegt_am: "2025-06-01T10:00:00Z",
          },
        ],
      });
      render(<Akte id={ID} reiter="wiedervorlagen" ziel={`wv-${wv}`} />);
      await screen.findByText("Erfundener Betreff");
      await waitFor(() => expect(document.activeElement?.id).toBe(`wv-${wv}`));
    });

    it("klappt die erledigten auf, wenn das Ziel dort steht", async () => {
      const wv = "8f7e6d5c-4b3a-4291-8e7d-6c5b4a392817";
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
        [`/api/verbindlichkeiten/akten/${ID}/wiedervorlagen`]: [
          {
            id: wv,
            betreff: "Erfundener erledigter Betreff",
            kategorie: "kontrolle",
            faellig_am: "2025-05-02",
            erledigt_am: "2025-05-03",
            notiz: null,
            notiz_nicht_lesbar: false,
            stand: "erledigt",
            angelegt_am: "2025-05-01T10:00:00Z",
          },
        ],
      });
      render(<Akte id={ID} reiter="wiedervorlagen" ziel={`wv-${wv}`} />);
      await screen.findByText("Erfundener erledigter Betreff");
      await waitFor(() => expect(document.activeElement?.id).toBe(`wv-${wv}`));
      expect(document.activeElement?.closest("details")?.open).toBe(true);
    });
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const { container, rerender } = render(<Akte id={ID} />);
    await screen.findByRole("heading", { name: "Muster Inkasso" });
    expect(await barrieren(container)).toEqual([]);
    for (const reiter of ["verlauf", "forderung", "einstellungen"] as const) {
      rerender(<Akte id={ID} reiter={reiter} />);
      expect(await barrieren(container), reiter).toEqual([]);
    }
    rerender(<Akte id={ID} reiter="dokumente" />);
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    expect(await barrieren(container)).toEqual([]);
  });
});
