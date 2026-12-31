// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontoauszug mit erkannten Konten und Töpfen einlesen (Fachkonzept Kap. 5.10 und 8, E-76, E-78).
// Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Kontoauszug } from "./Kontoauszug";
import { FREMD, GIRO, TOPF } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const IMPORTE = `${LISTE}/${GIRO.id}/importe`;
const AUSZUEGE = "/api/konten/auszuege";
const PROFIL = { id: "99999999-9999-4999-8999-999999999991", name: "Musterbank" };

const PLAN = {
  neu: 3,
  moegliche_dubletten: 1,
  bekannt: 0,
  nachgetragen: 0,
  storniert: 0,
  gebuehren: 0,
  von: "2025-02-01",
  bis: "2026-02-03",
  vorher: { anfang_am: "2026-01-01", anfangsbestand: "100.00", stand_heute: "87.50" },
  nachher: { anfang_am: "2025-02-01", anfangsbestand: "412.30", stand_heute: "87.50" },
  schlusssaldo: "87.50",
  schlusssaldo_am: "2026-02-03",
  uebernimmt_stand: false,
  frage: null,
  abweichung: null,
  saldo_hinweis: null,
  anfang_fehlt: false,
  stand_weicht_ab: false,
  wiederanlagen_storniert: 0,
  toepfe: [] as object[],
  stand_bekannt: true,
  nicht_zugeordnet: "87.50",
  offene: [] as object[],
  offene_gesamt: 0,
};
const KONTO = {
  nummer: 1,
  in_datei: "DE02120300000000202051",
  waehrung: "EUR",
  waehrung_waehlbar: false,
  weg: "bekannt",
  wahl: "vorhanden",
  konto_id: GIRO.id,
  name: "Alltag",
  art: "giro",
  unter_nummer: null,
  unter_id: null,
  gleiche_bank: [] as string[],
  zeilen: 3,
  plan: PLAN as object | null,
};
const VORSCHAU = {
  format: "camt053",
  konten: [KONTO],
  umbuchungen: 0,
  umtausche: 0,
  gegenseiten: [] as object[],
  eingeordnet: 0,
  uebergangen: [] as object[],
  fehler: [] as object[],
  luecken: [] as number[],
};
const mitPlan = (plan: object) => ({ ...VORSCHAU, konten: [{ ...KONTO, plan: { ...PLAN, ...plan } }] });

/** Ein neues Girokonto und ein neues Sparkonto mit zwei Töpfen, wie aus einer Datei von Revolut. */
const TOEPFE = [
  { nummer: 3, in_datei: "Urlaub", weg: "neu", wahl: "neu", topf_id: null, mit: null, name: "Urlaub", stand: "30.00", stand_unklar: false, ohne_angabe: null },
  { nummer: 4, in_datei: "Uralub", weg: "neu", wahl: "neu", topf_id: null, mit: null, name: "Uralub", stand: "5.00", stand_unklar: false, ohne_angabe: null },
];
const NEUES = { wahl: "neu", weg: "neu", konto_id: null };
const REVOLUT = {
  ...VORSCHAU,
  format: "revolut",
  umbuchungen: 2,
  konten: [
    { ...KONTO, ...NEUES, in_datei: "Giro", name: "Revolut Giro", plan: { ...PLAN, vorher: null, uebernimmt_stand: true } },
    {
      ...KONTO,
      ...NEUES,
      nummer: 2,
      in_datei: "Erspartes",
      name: "Revolut Erspartes",
      art: "sparen",
      unter_nummer: 1,
      plan: {
        ...PLAN,
        vorher: null,
        uebernimmt_stand: true,
        nachher: { anfang_am: "2025-02-01", anfangsbestand: "0.00", stand_heute: "45.00" },
        toepfe: TOEPFE,
        nicht_zugeordnet: "10.00",
        offene: [
          { zeile: 7, tag: "2025-03-04", betrag: "-2.00", text: "Auszahlung bei Pocket", moeglich: [0, 1] },
          { zeile: 9, tag: "2025-03-05", betrag: "-3.00", text: "Auszahlung bei Pocket", moeglich: [0, 1] },
        ],
        offene_gesamt: 2,
      },
    },
  ],
};

type Antworten = Parameters<typeof bildeApiNach>[0];

function bereite(vorschau: unknown, format = "camt053", weitere: Antworten = {}) {
  return bildeApiNach({
    [LISTE]: [GIRO],
    [IMPORTE]: [],
    "/api/import/csv-profile": [PROFIL],
    [`${AUSZUEGE}/erkennen`]: { format },
    [`${AUSZUEGE}/vorschau`]: vorschau,
    [AUSZUEGE]: {
      neu: 3,
      nachgetragen: 0,
      konten: [{ nummer: 1, konto_id: GIRO.id, import_id: "i1" }],
    },
    ...weitere,
  } as Antworten);
}

async function waehle() {
  const datei = new File(["<Document/>"], "auszug.xml", { type: "text/xml" });
  fireEvent.change(await screen.findByLabelText("Datei"), { target: { files: [datei] } });
}

async function zurVorschau() {
  await waehle();
  await screen.findByText(/Du ordnest keine Spalten zu/);
  fireEvent.submit(screen.getByRole("form", { name: "Datei wählen" }));
  return screen.findByRole("form", { name: "Vorschau" });
}

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, pfad: string) {
  const treffer = anfragen(attrappe).filter((a) => new URL(a.url).pathname === pfad);
  return Promise.all(
    treffer.map(async (a) => JSON.parse(await a.clone().text()) as Record<string, unknown>),
  );
}
const letzte = async (attrappe: ReturnType<typeof bildeApiNach>) =>
  (await koerper(attrappe, `${AUSZUEGE}/vorschau`)).at(-1)!;

const FONDS = {
  ...FREMD,
  eigen: true,
  name: "Revolut Geldmarktfonds",
  art: "geldmarktfonds",
  bekannter_stand: null as string | null,
  bekannt_am: null as string | null,
};

function fondsvorschau(plan: object = {}, konto: object = {}) {
  const ohne = { schlusssaldo: null, schlusssaldo_am: null, ...plan };
  return {
    ...mitPlan(ohne),
    format: "revolut_geldmarkt",
    konten: [
      {
        ...KONTO,
        in_datei: "ZZ00000FOND1",
        konto_id: FONDS.id,
        name: FONDS.name,
        art: "geldmarktfonds",
        plan: { ...PLAN, ...ohne },
        ...konto,
      },
    ],
  };
}

describe("Kontoauszug eines Geldmarktfonds", () => {
  it("zeigt den berechneten Stand und nimmt einen anderen aus der App", async () => {
    const vorschau = {
      ...fondsvorschau(),
      uebergangen: [
        { grund: "wiederanlage", name: null, zeilen: 1 },
        { grund: "unbekannter_text", name: "Bonus Paid", zeilen: 2 },
      ],
    };
    const attrappe = bereite(vorschau, "revolut_geldmarkt", { [LISTE]: [GIRO, FONDS] });
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/Berechnet sind heute 87,50 €\. Vergleiche das mit der App/)).toBeTruthy();
    const uebergangen = screen.getByText(/^Nicht übernommen/).textContent;
    expect(uebergangen).toContain("1 Zeile mit wieder angelegtem Ertrag");
    expect(uebergangen).toContain("2 Zeilen mit unbekanntem Text „Bonus Paid“");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Anderen Stand angeben" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Stand übernehmen" }));
    expect(within(dialog).getByText(/^Der Stand ist ungültig/)).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Stand in der App (EUR)"), {
      target: { value: "1.090,05" },
    });
    fireEvent.change(within(dialog).getByLabelText("Am Ende dieses Tages"), {
      target: { value: "2026-02-03" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Stand übernehmen" }));
    await waitFor(async () =>
      expect(await letzte(attrappe)).toMatchObject({
        entscheidungen: [{ nummer: 1, bekannter_stand: { tag: "2026-02-03", betrag: "1090.05" } }],
      }),
    );
    expect(
      await screen.findByText(/Als bekannter Stand gilt danach 1\.090,05 € am 03\.02\.2026/),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Stimmt" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Angabe entfernen" }));
    await waitFor(async () =>
      expect(await letzte(attrappe)).toMatchObject({
        entscheidungen: [{ nummer: 1, bekannter_stand: null }],
      }),
    );
  });

  it("nimmt den berechneten Stand von heute mit „Stimmt“ als bekannten", async () => {
    const attrappe = bereite(fondsvorschau(), "revolut_geldmarkt", { [LISTE]: [GIRO, FONDS] });
    render(<Kontoauszug />);
    await zurVorschau();
    fireEvent.click(screen.getByRole("button", { name: "Stimmt" }));
    await waitFor(async () =>
      expect(await letzte(attrappe)).toMatchObject({
        entscheidungen: [{ nummer: 1, bekannter_stand: { tag: heute(), betrag: "87.50" } }],
      }),
    );
    expect(await screen.findByText(/^Als bekannter Stand gilt danach 87,50 €/)).toBeTruthy();
  });

  it("fragt mit bekanntem Stand nicht erneut, solange nichts abweicht", async () => {
    const bekannt = { ...FONDS, bekannter_stand: "80.00", bekannt_am: "2026-02-03" };
    bereite(fondsvorschau(), "revolut_geldmarkt", { [LISTE]: [bekannt] });
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/Gerechnet wird mit dem vom 03\.02\.2026/)).toBeTruthy();
    expect(screen.queryByText(/Vergleiche das mit der App/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Stimmt" })).toBeNull();
    expect(screen.getByRole("button", { name: "Anderen Stand angeben" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("sagt, dass die Umsätze nicht zum bekannten Stand passen, und fragt dann", async () => {
    const bekannt = { ...FONDS, bekannter_stand: "80.00", bekannt_am: "2026-02-03" };
    bereite(fondsvorschau({ stand_weicht_ab: true }), "revolut_geldmarkt", { [LISTE]: [bekannt] });
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/passen nicht zum Kontostand vom 03\.02\.2026/)).toBeTruthy();
    expect(screen.getByText(/Berechnet sind heute 87,50 €\. Vergleiche das mit der App/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stimmt" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("sagt, dass der Anfang fehlt, und fragt gleich nach einem Stand", async () => {
    bereite(fondsvorschau({ anfang_fehlt: true }), "revolut_geldmarkt", { [LISTE]: [FONDS] });
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/fehlt der Anfang/)).toBeTruthy();
    expect(screen.getByLabelText("Stand in der App (EUR)")).toBeTruthy();
    expect(screen.queryByText(/Vergleiche das mit der App/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Stimmt" })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("nennt die neue Art eines vorhandenen Kontos und stornierte Käufe", async () => {
    const sparen = { ...FONDS, art: "sparen" };
    bereite(
      fondsvorschau({ neu: 0, wiederanlagen_storniert: 2 }, { weg: "vorschlag" }),
      "revolut_geldmarkt",
      { [LISTE]: [GIRO, sparen] },
    );
    render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/bekommt dabei die Art „Geldmarktfonds“/)).toBeTruthy();
    expect(screen.getByText(/^2 Käufe aus früheren Auszügen/)).toBeTruthy();
    expect(screen.queryByText(/schon eingelesen/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Anderes Konto wählen" }));
    const wahl = within(await screen.findByRole("dialog")).getByLabelText<HTMLSelectElement>(
      "Umsätze einlesen in",
    );
    // Das Giro kann kein Fonds sein.
    expect([...wahl.options].map((o) => o.text)).toEqual([FONDS.name, "Neues Konto", "Nicht einlesen"]);
  });
});

describe("Kontoauszug", () => {
  it("zeigt zuerst die Vorschau und liest erst danach ein", async () => {
    const attrappe = bereite(VORSCHAU);
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await zurVorschau();
    const angaben = [...document.querySelectorAll("dl > div")].map((z) => z.textContent);
    expect(angaben).toEqual([
      "Zeitraum der Datei01.02.2025 bis 03.02.2026",
      "Inhalt3 neue Umsätze, davon 1 vielleicht doppelt; er zählt erst nach deiner Entscheidung",
      "Beginn des Kontos01.02.2025 (bisher 01.01.2026)",
      "Berechneter Anfangsbestand412,30\u00a0€ (bisher 100,00\u00a0€)",
      "Stand heute87,50\u00a0€",
    ]);
    expect(screen.getByText("Der Saldo der Datei passt zum berechneten Stand.")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(await koerper(attrappe, AUSZUEGE)).toHaveLength(0);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await screen.findByText(/^Der Auszug ist eingelesen, 3 Umsätze/)).toBeTruthy();
    expect(await koerper(attrappe, AUSZUEGE)).toEqual([
      {
        datei: btoa("<Document/>"),
        profil_id: null,
        konto_id: GIRO.id,
        entscheidungen: [],
        topfstaende: [],
        zeilen: [],
        gegenseiten: [],
        trotz_luecken: false,
        nochmal: false,
      },
    ]);
  });

  it("schlägt neue Konten und Töpfe vor und lässt sie ändern", async () => {
    const attrappe = bereite(REVOLUT, "revolut");
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/Die Datei enthält 2 Konten/)).toBeTruthy();
    expect(screen.getByText("Dabei entstehen 2 Konten und 2 Töpfe.")).toBeTruthy();
    expect(screen.getByText(/werden 2 Umbuchungen gleich verbunden/)).toBeTruthy();
    const spar = screen.getByRole("region", { name: "Revolut Erspartes" });
    expect(spar.textContent).toContain("wird Unterkonto von „Revolut Giro“");
    const toepfe = within(spar).getByRole("list", { name: "Töpfe in Revolut Erspartes" });
    expect([...toepfe.children].map((z) => z.textContent)).toEqual([
      "UrlaubNeuÄndern30,00\u00a0€",
      "UralubNeuÄndern5,00\u00a0€",
      "Noch nicht zugeordnet10,00\u00a0€",
      "Zusammen, wie bei der Bank45,00\u00a0€",
    ]);
    expect(await barrieren(container)).toEqual([]);

    fireEvent.click(within(spar).getByRole("button", { name: "Ändern: Uralub" }));
    fireEvent.change(screen.getByLabelText(/^Umsätze für/), { target: { value: "mit:3" } });
    fireEvent.submit(screen.getByRole("form", { name: "Topf Uralub" }));
    await waitFor(async () =>
      expect((await letzte(attrappe)).entscheidungen).toEqual([
        { nummer: 4, wahl: "zusammen", mit: 3, name: null, konto_id: null },
      ]),
    );
    fireEvent.click(await within(spar).findByRole("button", { name: /^Umbenennen/ }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Sparen" } });
    fireEvent.submit(screen.getByRole("form", { name: "Konto für Revolut Erspartes" }));
    await waitFor(async () =>
      expect((await letzte(attrappe)).entscheidungen).toContainEqual({
        nummer: 2,
        wahl: "neu",
        name: "Sparen",
        konto_id: null,
      }),
    );
  });

  it("ordnet viele Auszahlungen ohne Topfnamen zusammen zu und nimmt es zurück", async () => {
    const attrappe = bereite(REVOLUT, "revolut");
    render(<Kontoauszug />);
    await zurVorschau();
    fireEvent.click(screen.getByText("2 Umsätze passen zu keinem Topf eindeutig"));
    expect(screen.getAllByText("Möglich: Urlaub, Uralub")).toHaveLength(2);
    fireEvent.click(screen.getByLabelText("Alle 2 auswählen"));
    const wahl = screen.getByRole("form", { name: /^Ausgewählte Umsätze/ });
    fireEvent.change(within(wahl).getByRole("combobox"), { target: { value: "0" } });
    fireEvent.submit(wahl);
    await waitFor(async () =>
      expect((await letzte(attrappe)).zeilen).toEqual([
        { zeile: 7, topf_nummer: 3 },
        { zeile: 9, topf_nummer: 3 },
      ]),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Zurücknehmen" }));
    await waitFor(async () => expect((await letzte(attrappe)).zeilen).toEqual([]));
  });

  it("legt Umsätze in einen vorhandenen Topf", async () => {
    const vorhanden = {
      nummer: null,
      in_datei: null,
      weg: "bekannt",
      wahl: "vorhanden",
      topf_id: TOPF.id,
      mit: null,
      name: "Notgroschen",
      stand: "40.00",
      stand_unklar: false,
      ohne_angabe: null,
    };
    const offene = [
      { zeile: 5, tag: "2025-03-04", betrag: "-2.00", text: "Auszahlung bei Pocket", moeglich: [] },
    ];
    const attrappe = bereite(
      mitPlan({ toepfe: [vorhanden], offene, offene_gesamt: 1 }),
      "revolut",
      { [LISTE]: [GIRO, TOPF] },
    );
    render(<Kontoauszug kontoId={GIRO.id} />);
    await zurVorschau();
    expect(screen.getByText("Kein Topf deckt den Betrag")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Auswählen"));
    const wahl = screen.getByRole("form", { name: /^Ausgewählte Umsätze/ });
    fireEvent.change(within(wahl).getByRole("combobox"), { target: { value: "0" } });
    fireEvent.submit(wahl);
    await waitFor(async () =>
      expect((await letzte(attrappe)).zeilen).toEqual([{ zeile: 5, topf_id: TOPF.id }]),
    );
  });

  describe("bei einem Konto derselben Bank", () => {
    const REISE = { ...GIRO, id: FREMD.id, name: "Reisekasse" };
    const mitBank = (gleiche_bank: string[], angaben: object = NEUES) => ({
      ...VORSCHAU,
      konten: [{ ...KONTO, ...NEUES, name: "Revolut Giro", gleiche_bank, ...angaben }],
    });

    it("fragt, ob es dasselbe ist, und liest ohne Antwort nicht ein", async () => {
      const antworten = [
        mitBank([GIRO.id]),
        mitBank([GIRO.id], { weg: "person", wahl: "vorhanden", konto_id: GIRO.id, name: "Alltag" }),
      ];
      const attrappe = bereite({
        toJSON: () => (antworten.length > 1 ? antworten.shift() : antworten[0]),
      });
      const { container } = render(<Kontoauszug />);
      const formular = await zurVorschau();
      const frage = "Du hast schon ein Konto „Alltag“ bei dieser Bank. Ist es dasselbe?";
      expect(screen.getByRole("group", { name: frage })).toBeTruthy();
      const ja = () => screen.getByLabelText<HTMLInputElement>("Ja, dorthin einlesen");
      const nein = screen.getByLabelText<HTMLInputElement>("Nein, neues Konto anlegen");
      expect([ja().checked, nein.checked]).toEqual([false, false]);
      expect(screen.queryByText("Neu")).toBeNull();
      expect(screen.queryByText(/^Dabei entsteht/)).toBeNull();
      expect(screen.queryByText("Stand heute")).toBeNull();
      expect(await barrieren(container)).toEqual([]);
      fireEvent.submit(formular);
      expect(
        await screen.findByText("Beantworte zuerst, ob du das Konto schon hast."),
      ).toBeTruthy();
      expect(await koerper(attrappe, AUSZUEGE)).toHaveLength(0);
      fireEvent.click(ja());
      await waitFor(async () =>
        expect((await letzte(attrappe)).entscheidungen).toEqual([
          { nummer: 1, wahl: "vorhanden", konto_id: GIRO.id, name: null },
        ]),
      );
      // Die Frage bleibt mit ihrer Antwort stehen und lässt sich noch ändern.
      await waitFor(() => expect(ja().checked).toBe(true));
      fireEvent.submit(screen.getByRole("form", { name: "Vorschau" }));
      expect(await screen.findByText(/^Der Auszug ist eingelesen/)).toBeTruthy();
    });

    it("lässt bei mehreren wählen oder ein neues anlegen", async () => {
      const attrappe = bereite(mitBank([GIRO.id, REISE.id]), "camt053", { [LISTE]: [GIRO, REISE] });
      render(<Kontoauszug />);
      await zurVorschau();
      const frage = screen.getByRole("group", {
        name: "Du hast schon 2 passende Konten bei dieser Bank. Ist es eines davon?",
      });
      const wahl = within(frage).getAllByRole("radio");
      expect(wahl.map((r) => r.closest("div")!.textContent)).toEqual([
        "Ja, in „Alltag“ einlesen",
        "Ja, in „Reisekasse“ einlesen",
        "Nein, neues Konto anlegen",
      ]);
      fireEvent.click(wahl[1]!);
      await waitFor(async () =>
        expect((await letzte(attrappe)).entscheidungen).toMatchObject([{ konto_id: REISE.id }]),
      );
      fireEvent.click(await screen.findByLabelText("Nein, neues Konto anlegen"));
      await waitFor(async () =>
        expect((await letzte(attrappe)).entscheidungen).toMatchObject([
          { wahl: "neu", konto_id: null },
        ]),
      );
    });

    /** Das erste Konto kann es schon geben, dem zweiten fehlen in den Töpfen Entnahmen. */
    const mitToepfen = (beantwortet: boolean, angegeben: boolean) => {
      const antwort = { weg: "person", wahl: "vorhanden", konto_id: GIRO.id, name: "Alltag" };
      const [erstes] = mitBank([GIRO.id], beantwortet ? antwort : NEUES).konten;
      const toepfe = TOEPFE.map((t) => ({
        ...t,
        stand: angegeben ? "20.00" : "250.00",
        stand_unklar: !angegeben,
        ohne_angabe: angegeben ? "250.00" : null,
      }));
      const plan = {
        ...PLAN,
        nachher: { ...PLAN.nachher, stand_heute: "40.00" },
        toepfe,
        nicht_zugeordnet: angegeben ? "0.00" : "-460.00",
      };
      const zweites = { ...KONTO, ...NEUES, nummer: 2, name: "Revolut Erspartes", art: "sparen", plan };
      return { ...VORSCHAU, format: "revolut", konten: [erstes, zweites] };
    };
    const gibStaendeAn = () => {
      fireEvent.click(screen.getByRole("button", { name: "Stände angeben: Revolut Erspartes" }));
      const formular = screen.getByRole("form", { name: "Stände angeben" });
      for (const name of [/^Urlaub in Euro/, /^Uralub in Euro/]) {
        fireEvent.change(within(formular).getByLabelText(name), { target: { value: "20" } });
      }
      fireEvent.submit(formular);
    };
    const sagJa = () => fireEvent.click(screen.getByLabelText("Ja, dorthin einlesen"));

    it.each(["Stände zuerst", "Antwort zuerst"])(
      "behält Topfstände und Antwort nebeneinander: %s",
      async (reihenfolge) => {
        const staendeZuerst = reihenfolge === "Stände zuerst";
        const antworten = [
          mitToepfen(false, false),
          mitToepfen(!staendeZuerst, staendeZuerst),
          mitToepfen(true, true),
        ];
        const attrappe = bereite(null, "revolut", {
          [`${AUSZUEGE}/vorschau`]: {
            toJSON: () => (antworten.length > 1 ? antworten.shift() : antworten[0]),
          },
        });
        render(<Kontoauszug />);
        await zurVorschau();
        const [erster, zweiter] = staendeZuerst ? [gibStaendeAn, sagJa] : [sagJa, gibStaendeAn];
        erster();
        await waitFor(async () =>
          expect(await koerper(attrappe, `${AUSZUEGE}/vorschau`)).toHaveLength(2),
        );
        if (staendeZuerst) expect(await screen.findAllByText("Von dir angegeben")).toHaveLength(2);
        else {
          const ja = () => screen.getByLabelText<HTMLInputElement>("Ja, dorthin einlesen");
          await waitFor(() => expect(ja().checked).toBe(true));
        }
        zweiter();
        const beides = {
          entscheidungen: [{ nummer: 1, wahl: "vorhanden", konto_id: GIRO.id, name: null }],
          topfstaende: [
            { topf_nummer: 3, stand: "20" },
            { topf_nummer: 4, stand: "20" },
          ],
        };
        await waitFor(async () => expect(await letzte(attrappe)).toMatchObject(beides));
        expect(await screen.findAllByText("Von dir angegeben")).toHaveLength(2);
        fireEvent.submit(screen.getByRole("form", { name: "Vorschau" }));
        expect(await screen.findByText(/^Der Auszug ist eingelesen/)).toBeTruthy();
        expect((await koerper(attrappe, AUSZUEGE)).at(-1)).toMatchObject(beides);
      },
    );

    it("fragt ohne passendes Konto nicht", async () => {
      bereite(mitBank([]));
      render(<Kontoauszug />);
      await zurVorschau();
      expect(screen.queryByText(/bei dieser Bank/)).toBeNull();
      expect(screen.getByText("Neu")).toBeTruthy();
      expect(screen.getByText("Dabei entsteht ein Konto.")).toBeTruthy();
    });
  });

  it("nimmt Stände unvollständiger Töpfe in der Vorschau an und schickt sie beim Einlesen mit", async () => {
    const topf = (nr: number, name: string, stand: string, ohne: string | null = null) => ({
      ...TOEPFE[0],
      nummer: nr,
      in_datei: name,
      name,
      stand,
      stand_unklar: ohne === null,
      ohne_angabe: ohne,
    });
    const mit = (toepfe: object[], rest: string) =>
      mitPlan({
        nachher: { ...PLAN.nachher, stand_heute: "100.00" },
        toepfe,
        nicht_zugeordnet: rest,
      });
    const antworten = [
      mit([topf(3, "Topf A", "300.00"), topf(4, "Topf B", "200.00")], "-400.00"),
      mit([topf(3, "Topf A", "60.00", "300.00"), topf(4, "Topf B", "40.00", "200.00")], "0.00"),
    ];
    const attrappe = bereite(null, "revolut", {
      // Die erste Antwort einmal, danach immer die zweite.
      [`${AUSZUEGE}/vorschau`]: {
        toJSON: () => (antworten.length > 1 ? antworten.shift() : antworten[0]),
      },
    });
    const { container } = render(<Kontoauszug />);
    await zurVorschau();
    const toepfe = screen.getByRole("list", { name: "Töpfe in Alltag" });
    expect(toepfe.children[0]!.textContent).toBe(
      "Topf ANeuÄndernStand unklarEingezahlt abzüglich zugeordneter Entnahmen: 300,00\u00a0€",
    );
    expect(screen.getByText(/Entnahmen über mindestens 400,00 € sind noch keinem Topf/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Stände angeben: Alltag" }));
    expect(await barrieren(container)).toEqual([]);
    const formular = screen.getByRole("form", { name: "Stände angeben" });
    const a = within(formular).getByLabelText<HTMLInputElement>(/^Topf A in Euro/);
    expect(a.value).toBe("");
    fireEvent.change(a, { target: { value: "60" } });
    fireEvent.change(within(formular).getByLabelText(/^Topf B/), { target: { value: "40" } });
    expect(within(formular).getByRole("status").textContent).toBe(
      "Danach noch nicht zugeordnet0,00\u00a0€",
    );
    fireEvent.submit(formular);
    const angaben = [
      { topf_nummer: 3, stand: "60" },
      { topf_nummer: 4, stand: "40" },
    ];
    await waitFor(async () => expect((await letzte(attrappe)).topfstaende).toEqual(angaben));
    expect(await screen.findAllByText("Von dir angegeben")).toHaveLength(2);
    expect(screen.queryByText(/sind noch keinem Topf/)).toBeNull();

    // Eine gelöschte Angabe geht nicht mehr mit; ein Topf ohne Stand auch nicht.
    fireEvent.click(screen.getByRole("button", { name: "Stände angeben: Alltag" }));
    fireEvent.change(screen.getByLabelText(/^Topf B in Euro/), { target: { value: "" } });
    fireEvent.submit(screen.getByRole("form", { name: "Stände angeben" }));
    await waitFor(async () =>
      expect((await letzte(attrappe)).topfstaende).toEqual([angaben[0]]),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Ändern: Topf A" }));
    fireEvent.change(screen.getByLabelText(/^Umsätze für/), { target: { value: "auslassen" } });
    fireEvent.submit(screen.getByRole("form", { name: "Topf Topf A" }));
    await waitFor(async () => expect((await letzte(attrappe)).topfstaende).toEqual([]));
  });

  it("nennt mit Angaben für alle Töpfe beide möglichen Gründe und die offenen Zeilen", async () => {
    const [topf] = TOEPFE.map((t) => ({ ...t, stand: "150.00" }));
    const zeile = { zeile: 7, tag: "2025-03-04", betrag: "-50.00", text: "Auszahlung", moeglich: [0] };
    const plan = { toepfe: [topf], nicht_zugeordnet: "-50.00", offene: [zeile], offene_gesamt: 1 };
    bereite(mitPlan(plan), "revolut");
    render(<Kontoauszug />);
    await zurVorschau();
    expect(screen.getByText(/^Die Töpfe enthalten zusammen 50,00 € mehr als das Konto/)).toBeTruthy();
    expect(screen.queryByText(/^Die Bank nennt/)).toBeNull();
    expect(screen.getByRole("button", { name: "Stände angeben: Alltag" })).toBeTruthy();
    // Statt eines Links steht hier die Liste der offenen Zeilen.
    expect(screen.queryByRole("link", { name: /^Nicht zugeordnete Umsätze/ })).toBeNull();
    expect(screen.getByText("1 Umsatz passt zu keinem Topf eindeutig")).toBeTruthy();
  });

  it("weist nach dem Einlesen auf fehlende Entnahmen hin", async () => {
    const konto = { ...GIRO, stand: "-400.00", stand_mit_toepfen: "100.00" };
    const topf = { ...TOPF, stand: "500.00", stand_unklar: true };
    bereite(VORSCHAU, "camt053", { [LISTE]: [konto, topf] });
    render(<Kontoauszug />);
    fireEvent.submit(await zurVorschau());
    expect(await screen.findByText(/^Töpfe in „Alltag“: Die Bank nennt/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stände angeben: Alltag" })).toBeTruthy();
  });

  it("fragt nach dem Konto, wenn die Datei keines nennt", async () => {
    const offen = {
      ...KONTO,
      in_datei: null,
      weg: "offen",
      konto_id: null,
      waehrung: "",
      waehrung_waehlbar: true,
      plan: null,
    };
    const attrappe = bereite({ ...VORSCHAU, format: "csv", konten: [offen] }, "csv");
    const { container } = render(<Kontoauszug />);
    await waehle();
    fireEvent.change(await screen.findByLabelText("CSV-Profil"), { target: { value: PROFIL.id } });
    fireEvent.submit(screen.getByRole("form", { name: "Datei wählen" }));
    fireEvent.submit(await screen.findByRole("form", { name: "Vorschau" }));
    expect(await screen.findByText("Wähle zuerst das Konto für diese Datei.")).toBeTruthy();
    expect(await koerper(attrappe, AUSZUEGE)).toHaveLength(0);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Umsätze einlesen in"), { target: { value: GIRO.id } });
    fireEvent.submit(screen.getByRole("form", { name: /^Konto für/ }));
    await waitFor(async () =>
      expect(await letzte(attrappe)).toMatchObject({
        profil_id: PROFIL.id,
        konto_id: null,
        entscheidungen: [{ nummer: 1, wahl: "vorhanden", konto_id: GIRO.id }],
      }),
    );
  });

  it("nennt Übergangenes und liest bei Lücken nur nach Bestätigung ein", async () => {
    const attrappe = bereite({
      ...VORSCHAU,
      luecken: [12],
      fehler: [{ nummer: 4, fehler: "Der Betrag ist keine Zahl." }],
      uebergangen: [
        { grund: "ausstehend", name: null, zeilen: 1 },
        { grund: "unbekanntes_produkt", name: "Gold", zeilen: 2 },
      ],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await zurVorschau();
    expect(
      screen.getByText(
        "Nicht übernommen: 1 Zeile noch nicht abgeschlossen, 2 Zeilen mit unbekanntem Produkt „Gold“.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Zeile 4: Der Betrag ist keine Zahl.")).toBeTruthy();
    fireEvent.submit(formular);
    expect(await screen.findByText(/^Bestätige zuerst/)).toBeTruthy();
    expect(await koerper(attrappe, AUSZUEGE)).toHaveLength(0);
    fireEvent.click(screen.getByLabelText("Trotzdem einlesen"));
    await waitFor(async () => expect((await letzte(attrappe)).trotz_luecken).toBe(true));
  });

  it("sagt, dass alles schon eingelesen ist, und liest Storniertes nur auf Wunsch wieder ein", async () => {
    const attrappe = bereite(mitPlan({ neu: 0, moegliche_dubletten: 0, bekannt: 2, storniert: 1 }));
    render(<Kontoauszug kontoId={GIRO.id} />);
    await zurVorschau();
    expect(screen.getByText("Alles aus dieser Datei ist schon eingelesen.")).toBeTruthy();
    expect(screen.getByText(/^2 Umsätze aus einem früheren Auszug; 1 Umsatz, von dir/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/^Auch Umsätze wieder einlesen/));
    await waitFor(async () => expect((await letzte(attrappe)).nochmal).toBe(true));
  });

  it("fragt nach dem Tag des Stands und liest ohne Antwort nicht ein", async () => {
    const frage = { tag: "2026-02-03", umsaetze: 2, enthalten: 2, antwort: "offen" };
    const attrappe = bereite(mitPlan({ frage, schlusssaldo: null }));
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await zurVorschau();
    expect(
      screen.getByRole("group", {
        name: "Du hast den Kontostand vom 03.02.2026 angegeben. Waren die 2 Umsätze der Datei von diesem Tag darin schon enthalten?",
      }),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await screen.findByText(/^Beantworte zuerst die Frage/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Nein, erst danach gekommen"));
    await waitFor(async () =>
      expect((await letzte(attrappe)).entscheidungen).toEqual([
        { nummer: 1, im_stand_enthalten: false },
      ]),
    );
    expect(await koerper(attrappe, AUSZUEGE)).toHaveLength(0);
  });

  it("sagt, wenn der Saldo der Datei die Frage beantwortet", async () => {
    const frage = { tag: "2026-02-03", umsaetze: 3, enthalten: 1, antwort: "datei" };
    bereite(mitPlan({ frage }));
    render(<Kontoauszug kontoId={GIRO.id} />);
    await zurVorschau();
    expect(screen.getByText(/Laut Saldo der Datei waren davon 1 im angegebenen Stand/)).toBeTruthy();
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("nennt Tag und Differenz und übernimmt den Stand nur auf Wunsch", async () => {
    const abweichung = {
      tag: "2026-02-02",
      laut_datei: "95.00",
      berechnet: "100.00",
      differenz: "-5.00",
    };
    const attrappe = bereite(mitPlan({ abweichung }));
    render(<Kontoauszug kontoId={GIRO.id} />);
    await zurVorschau();
    expect(screen.getByRole("region", { name: "Alltag" }).textContent).toContain(
      "Am 02.02.2026 nennt die Datei 95,00\u00a0€, berechnet sind 100,00\u00a0€. Das sind 5,00\u00a0€ Unterschied.",
    );
    const haken = screen.getByRole<HTMLInputElement>("checkbox", {
      name: /^Stand aus der Datei übernehmen: 87,50.€ am 03\.02\.2026$/,
    });
    expect(haken.checked).toBe(false);
    fireEvent.click(haken);
    await waitFor(() => expect(haken.checked).toBe(true));
    expect((await letzte(attrappe)).entscheidungen).toEqual([
      { nummer: 1, stand_uebernehmen: true },
    ]);
  });

  it("behält die Vorschau, wenn eine Entscheidung nicht geht", async () => {
    bereite(REVOLUT, "revolut");
    render(<Kontoauszug />);
    await zurVorschau();
    const spar = screen.getByRole("region", { name: "Revolut Erspartes" });
    fireEvent.click(within(spar).getByRole("button", { name: "Ändern: Uralub" }));
    bereite(
      new Response(JSON.stringify({ detail: "Den Namen gibt es schon." }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
      "revolut",
    );
    fireEvent.submit(screen.getByRole("form", { name: "Topf Uralub" }));
    expect(await screen.findByText("Den Namen gibt es schon.")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Revolut Erspartes" })).toBeTruthy();
  });

  it("verlangt Datei und Profil und bietet für ein fremdes Konto und einen Topf kein Formular an", async () => {
    bereite(VORSCHAU, "csv", { [LISTE]: [GIRO, FREMD, TOPF] });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Weiter zur Vorschau" }));
    expect(await screen.findByText("Wähle eine Datei.")).toBeTruthy();
    await waehle();
    await screen.findByLabelText("CSV-Profil");
    fireEvent.click(screen.getByRole("button", { name: "Weiter zur Vorschau" }));
    expect(await screen.findByText("Wähle ein CSV-Profil.")).toBeTruthy();
    cleanup();
    render(<Kontoauszug kontoId={FREMD.id} />);
    expect(await screen.findByText(/oder es gehört dir nicht/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Weiter zur Vorschau" })).toBeNull();
    cleanup();
    render(<Kontoauszug kontoId={TOPF.id} />);
    expect(await screen.findByText(/nicht beim Topf „Alltag: Notgroschen“/)).toBeTruthy();
  });
});
