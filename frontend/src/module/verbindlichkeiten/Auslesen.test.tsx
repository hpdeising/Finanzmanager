// SPDX-License-Identifier: AGPL-3.0-or-later
// Schreiben auslesen: Freigabe, Prüfansicht und Übernahme (Fachkonzept 11.1, E-67). Alles erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Auslesen } from "./Auslesen";
import { HINWEIS_NEU } from "./Pruefansicht";

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const DOKUMENT = "4f3e2d1c-0b9a-4876-9543-210fedcba987";
const AUSLESUNG = "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7";
const BASIS = `/api/verbindlichkeiten/akten/${AKTE}`;
const LESEN = `${BASIS}/dokumente/${DOKUMENT}/auslesen`;
const ERGEBNIS = `${BASIS}/auslesungen/${AUSLESUNG}`;

const dokument = {
  id: DOKUMENT,
  art: "pdf",
  dateiname: "Brief.pdf",
  groesse: 1000,
  angelegt_am: "2026-12-08T12:00:00Z",
  belegt: [],
  entwurf: false,
  bezeichnung: null,
  bezeichnung_nicht_lesbar: false,
  datum_schreiben: null,
  versendet_am: null,
  gegenstandslos: false,
};
const vorschau = {
  dateiname: "Brief.pdf",
  seiten: 3,
  weise: "text",
  ohne_text: [2],
  zeichen: 1234,
  texte: ["Muster Inkasso", "", "Hauptforderung <b>1.000,00 EUR</b>"],
  ganze_datei: false,
  anbieter: "mistral",
  adresse: "https://api.mistral.ai",
  modell: "beispielmodell",
  hindernis: null,
  einrichten: false,
  abgrenzung: "Antworten eines Sprachmodells sind keine Rechtsberatung.",
};
const LEER = {
  kennung: null,
  bestandteilart: null,
  betrag: null,
  tag: null,
  zinsregeltyp: null,
  satz: null,
  ab: null,
  bis: null,
  stelle: null,
  aktenzeichen: null,
  kategorie: null,
  betreff: null,
  notiz: null,
};
const wert = (gruppe: string, text: string, vorbelegung: object | null, rest: object = {}) => ({
  gruppe,
  wert: text,
  zusatz: null,
  seite: 1,
  fundstelle: `Stelle zu ${text}`,
  beleg: "gefunden",
  stand: "neu",
  in_akte: [],
  vorbelegung: vorbelegung && { ...LEER, ...vorbelegung },
  ...rest,
});
const ansicht = {
  id: AUSLESUNG,
  dokument_id: DOKUMENT,
  angelegt_am: "2026-12-24T09:00:00Z",
  bestandteile: ["Altfall"],
  summe: {
    teile: "1020.00",
    zahlungen: "0.00",
    genannt: "1030.00",
    differenz: "10.00",
    stimmt: false,
  },
  werte: [
    wert("absender", "Muster Inkasso <b>GmbH</b>", null),
    wert("hauptforderung", "1.000,00 €", {
      art: "bestandteil",
      kennung: "Rechnung 7",
      bestandteilart: "hauptforderung",
      betrag: "1000.00",
    }),
    wert(
      "kosten",
      "20,00 €",
      { art: "bestandteil", kennung: "Mahnkosten", betrag: "20.00" },
      { beleg: "nicht_gefunden", stand: "abweichend", in_akte: ["Mahnkosten: 5,00 €"] },
    ),
    wert("zinssatz", "5 Prozentpunkte über dem Basiszinssatz", {
      art: "zinsregel",
      kennung: "Rechnung 7",
      zinsregeltyp: "basiszins_plus",
      satz: "5",
      ab: "2025-04-03",
    }),
    wert(
      "zahlung",
      "50,00 €",
      { art: "zahlung", betrag: "50.00", tag: "2025-06-05" },
      { stand: "moegliche_dublette" },
    ),
    wert("frist", "31.03.2026", {
      art: "wiedervorlage",
      kategorie: "frist_gegenseite",
      betreff: "Frist aus dem Schreiben",
      tag: "2026-03-31",
      notiz: "Zahlung",
    }),
  ],
};

const strom = (...ereignisse: object[]) =>
  new Response(ereignisse.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""), {
    headers: { "Content-Type": "text/event-stream" },
  });

function zeige(antworten: Record<string, unknown> = {}) {
  const attrappe = bildeApiNach({
    [`${BASIS}/dokumente`]: [dokument],
    [`${BASIS}/auslesungen`]: [],
    [`GET ${LESEN}`]: vorschau,
    [`GET ${ERGEBNIS}`]: ansicht,
    [`POST ${ERGEBNIS}/folgen`]: { hinweise: [] },
    [`${BASIS}/dokumente/${DOKUMENT}/inhalt`]: new Response("%PDF-1.7"),
    ...antworten,
  });
  const { container } = render(<Auslesen akteId={AKTE} dokumentId={DOKUMENT} />);
  return { attrappe, container };
}

const OFFEN = {
  [`${BASIS}/auslesungen`]: [
    { id: AUSLESUNG, dokument_id: DOKUMENT, angelegt_am: "2026-12-24T09:00:00Z" },
  ],
};

const gesendet = (attrappe: ReturnType<typeof bildeApiNach>) =>
  // Die Abfrage der Folgen ändert nichts.
  anfragen(attrappe).filter((a) => a.method !== "GET" && !a.url.endsWith("/folgen"));

const eintrag = (text: string) => screen.getByText(text).closest("li")!;

function waehle(text: string) {
  const li = eintrag(text);
  fireEvent.click(within(li).getByRole("checkbox"));
  return within(li);
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:beispiel");
  vi.spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Freigabe", () => {
  it("nennt Dokument, Seiten und Ziel und sendet von selbst nichts", async () => {
    const { attrappe, container } = zeige();
    await screen.findByText("beispielmodell");
    for (const text of ["Brief.pdf", "3", "Mistral", "https://api.mistral.ai"]) {
      expect(screen.getByText(text)).toBeTruthy();
    }
    expect(screen.getByText(/Der ganze Text dieses Dokuments geht/)).toBeTruthy();
    expect(screen.getByText("Seite 2 enthält keinen Text und wird nicht ausgelesen.")).toBeTruthy();
    expect(screen.getByText(vorschau.abgrenzung)).toBeTruthy();
    expect(gesendet(attrappe)).toEqual([]);
    expect(await barrieren(container)).toEqual([]);
  });

  it("gibt genau das Angezeigte frei und öffnet danach die Prüfung", async () => {
    const { attrappe } = zeige({
      [`POST ${LESEN}`]: strom(
        { art: "beginn" },
        { art: "gesendet" },
        { art: "ende", auslesung_id: AUSLESUNG, meldung: null },
      ),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Freigeben und auslesen" }));
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    const [anfrage] = gesendet(attrappe);
    expect(await anfrage!.json()).toEqual({
      anbieter: "mistral",
      adresse: "https://api.mistral.ai",
      modell: "beispielmodell",
      weise: "text",
    });
  });

  it("zeigt Umfang und Text, der hinausgeht", async () => {
    const { container } = zeige();
    expect(await screen.findByText("1.234 Zeichen")).toBeTruthy();
    fireEvent.click(screen.getByText("Ausgelesenen Text ansehen"));
    // Text aus dem Dokument bleibt Text.
    expect(screen.getByText("Hauptforderung <b>1.000,00 EUR</b>")).toBeTruthy();
    expect(screen.queryByLabelText("Stattdessen die ganze Datei senden")).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("sendet auf Wunsch die ganze Datei; vorgegeben ist der Text", async () => {
    const { attrappe } = zeige({
      [`GET ${LESEN}`]: { ...vorschau, ganze_datei: true },
      [`POST ${LESEN}`]: strom({ art: "ende", auslesung_id: AUSLESUNG, meldung: null }),
    });
    const wahl = await screen.findByLabelText<HTMLInputElement>(
      "Stattdessen die ganze Datei senden",
    );
    expect(wahl.checked).toBe(false);
    expect(screen.getByText(/Der ganze Text dieses Dokuments geht/)).toBeTruthy();
    fireEvent.click(wahl);
    expect(screen.getByText(/Die ganze Datei geht an die Adresse oben/)).toBeTruthy();
    expect(screen.queryByText(/enthält keinen Text und wird nicht/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Freigeben und auslesen" }));
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    expect(await gesendet(attrappe)[0]!.json()).toMatchObject({ weise: "pdf" });
  });

  it("zeigt die Meldung, wenn es kein Ergebnis gibt", async () => {
    zeige({
      [`POST ${LESEN}`]: strom({
        art: "ende",
        auslesung_id: null,
        meldung: "Die Antwort ist nicht lesbar.",
      }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Freigeben und auslesen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Die Antwort ist nicht lesbar.",
    );
    expect(screen.getByRole("button", { name: "Freigeben und auslesen" })).toBeTruthy();
  });

  it("lädt die Angaben neu, wenn sich die Einrichtung geändert hat", async () => {
    const { attrappe } = zeige({
      [`POST ${LESEN}`]: new Response(JSON.stringify({ detail: "Geändert." }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Freigeben und auslesen" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Geändert.");
    const vorschauen = anfragen(attrappe).filter(
      (a) => a.method === "GET" && a.url.endsWith("/auslesen"),
    );
    expect(vorschauen).toHaveLength(2);
  });

  it.each([
    [{ einrichten: true, anbieter: null, adresse: null, modell: null }, /Richte es zuerst/],
    [{ hindernis: "Das Dokument ist geschützt.", weise: null, seiten: null }, /ist geschützt/],
  ])("bietet ohne Voraussetzung keine Freigabe an", async (anders, text) => {
    zeige({ [`GET ${LESEN}`]: { ...vorschau, ...anders } });
    expect(await screen.findByText(text)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Freigeben und auslesen" })).toBeNull();
  });

  it("sagt, wenn das Dokument nicht zur Akte gehört", async () => {
    zeige({ [`${BASIS}/dokumente`]: [] });
    expect(await screen.findByText("Dieses Dokument gibt es in der Akte nicht.")).toBeTruthy();
  });
});

describe("Prüfansicht", () => {
  it("berichtigt den Bestandteil, von dem das Schreiben abweicht", async () => {
    const teil = {
      kennung: "Mahnkosten",
      art: "kosten_vorgerichtlich",
      betrag: "5.00",
      entstanden_am: "2026-03-10",
      faellig_am: null,
      kenntnis_am: null,
      zinsregeln: [],
    };
    const { attrappe } = zeige({
      ...OFFEN,
      [`GET ${ERGEBNIS}`]: {
        ...ansicht,
        werte: ansicht.werte.map((w) =>
          w.stand === "abweichend" ? { ...w, berichtigen: "Mahnkosten" } : w,
        ),
      },
      [`GET ${BASIS}`]: { bestandteile: [teil] },
      [`POST ${BASIS}/bestandteile/berichtigung`]: {},
    });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    const knopf = screen.getByRole("button", { name: "Mahnkosten berichtigen" });
    const zeile = within(knopf.closest("li")!);
    const haken = () => zeile.getByRole<HTMLInputElement>("checkbox").checked;
    fireEvent.click(zeile.getByRole("checkbox"));
    expect(haken()).toBe(true);
    fireEvent.click(knopf);
    const betrag = await screen.findByLabelText<HTMLInputElement>("Betrag in Euro");
    expect(betrag.value).toBe("20,00");
    fireEvent.click(screen.getByRole("button", { name: "Berichtigen" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // Berichtigt und nicht zusätzlich angelegt.
    expect(haken()).toBe(false);
    const [anfrage] = gesendet(attrappe);
    expect(await anfrage!.json()).toEqual({
      kennung: "Mahnkosten",
      betrag: "20.00",
      entstanden_am: "2026-03-10",
      faellig_am: null,
      kenntnis_am: null,
    });
  });

  it("zeigt Werte mit Fundstelle neben der Akte, ohne etwas vorauszuwählen", async () => {
    const { container } = zeige(OFFEN);
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    expect(screen.getByText(/Die gefundenen Teile ergeben zusammen/)).toBeTruthy();
    const kosten = eintrag("20,00 €");
    expect(kosten.textContent).toContain("Weicht von der Akte ab");
    expect(kosten.textContent).toContain("In der Akte: Mahnkosten: 5,00 €");
    expect(kosten.textContent).toContain("Seite 1: „Stelle zu 20,00 €“");
    expect(kosten.textContent).toContain("steht so nicht auf der genannten Seite");
    expect(eintrag("50,00 €").textContent).toContain("Vielleicht schon erfasst");
    const felder = screen.getAllByRole<HTMLInputElement>("checkbox");
    expect(felder).toHaveLength(5);
    expect(felder.some((f) => f.checked)).toBe(false);
    // Text aus der Antwort bleibt Text.
    expect(screen.getByText("Muster Inkasso <b>GmbH</b>")).toBeTruthy();
    expect(container.querySelector(".fm-pruefwert b")).toBeNull();
    expect((await screen.findByTitle("Dokument Brief.pdf")).getAttribute("src")).toBe(
      "blob:beispiel",
    );
    waehle("20,00 €");
    expect(await barrieren(container)).toEqual([]);
  });

  it("öffnet das Dokument nur mit dem Typ seiner geprüften Art", async () => {
    zeige({
      ...OFFEN,
      [`${BASIS}/dokumente/${DOKUMENT}/inhalt`]: new Response("<script>", {
        headers: { "Content-Type": "text/html" },
      }),
    });
    await screen.findByTitle("Dokument Brief.pdf");
    const [blob] = vi.mocked(URL.createObjectURL).mock.calls[0]!;
    expect((blob as Blob).type).toBe("application/pdf");
  });

  it("übernimmt nur Gewähltes, mit den Änderungen der Person", async () => {
    const { attrappe } = zeige({ ...OFFEN, [`POST ${ERGEBNIS}/uebernehmen`]: { anzahl: 4 } });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    fireEvent.change(waehle("1.000,00 €").getByLabelText("Betrag in Euro"), {
      target: { value: "1.000,50" },
    });
    const regel = waehle("5 Prozentpunkte über dem Basiszinssatz");
    // Der neue Bestandteil steht zur Wahl, sobald er gewählt ist.
    expect(regel.getByLabelText<HTMLSelectElement>("Verzinster Bestandteil").value).toBe(
      "Rechnung 7",
    );
    waehle("50,00 €");
    waehle("31.03.2026");
    fireEvent.click(screen.getByRole("button", { name: "4 Werte übernehmen" }));
    await screen.findByText(/4 Werte sind in die Akte übernommen/);
    const [anfrage] = gesendet(attrappe);
    expect(await anfrage!.json()).toEqual({
      eintraege: [
        {
          art: "bestandteil",
          inhalt: { kennung: "Rechnung 7", art: "hauptforderung", betrag: "1000.50" },
        },
        {
          art: "zinsregel",
          inhalt: {
            bestandteil: "Rechnung 7",
            regel: {
              typ: "basiszins_plus",
              ab: "2025-04-03",
              bis: null,
              satz: null,
              aufschlag: "5",
            },
          },
        },
        { art: "zahlung", inhalt: { datum: "2025-06-05", betrag: "50.00" } },
        {
          art: "wiedervorlage",
          inhalt: {
            kategorie: "frist_gegenseite",
            betreff: "Frist aus dem Schreiben",
            faellig_am: "2026-03-31",
            notiz: "Zahlung",
          },
        },
      ],
    });
  });

  it("legt zu Vorhandenem nur zusätzlich an, wenn der Hinweis zu sehen war", async () => {
    const hinweis = "Die Akte hat schon eine Zahlung. Mit dieser sind es zusammen 100,00 €.";
    const { attrappe } = zeige({
      ...OFFEN,
      [`POST ${ERGEBNIS}/folgen`]: { hinweise: [hinweis] },
      [`POST ${ERGEBNIS}/uebernehmen`]: { anzahl: 1 },
    });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    expect(within(eintrag("50,00 €")).getByLabelText("Zusätzlich anlegen")).toBeTruthy();
    expect(within(eintrag("1.000,00 €")).getByLabelText("Übernehmen")).toBeTruthy();
    const zahlung = waehle("50,00 €");
    // Schneller geklickt, als der Hinweis erscheint: Er kommt zuerst, übernommen wird nichts.
    fireEvent.click(screen.getByRole("button", { name: "Einen Wert übernehmen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(HINWEIS_NEU);
    expect(zahlung.getByText(hinweis)).toBeTruthy();
    expect(gesendet(attrappe)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Einen Wert übernehmen" }));
    await screen.findByText(/Ein Wert ist in die Akte übernommen/);
    expect(await gesendet(attrappe)[0]!.json()).toEqual({
      eintraege: [
        { art: "zahlung", inhalt: { datum: "2025-06-05", betrag: "50.00" }, zusaetzlich: true },
      ],
    });
  });

  it("nennt die Folgen schon vor dem Übernehmen, mit den geänderten Werten", async () => {
    const { attrappe } = zeige({
      ...OFFEN,
      [`POST ${ERGEBNIS}/folgen`]: { hinweise: ["Mit dieser sind es zusammen 1.900,00 €."] },
    });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    fireEvent.change(waehle("1.000,00 €").getByLabelText("Betrag in Euro"), {
      target: { value: "900" },
    });
    await screen.findByText("Mit dieser sind es zusammen 1.900,00 €.");
    expect(within(eintrag("1.000,00 €")).getByLabelText("Zusätzlich anlegen")).toBeTruthy();
    const folgen = anfragen(attrappe).filter((a) => a.url.endsWith("/folgen"));
    expect(folgen).toHaveLength(1);
    expect(await folgen[0]!.json()).toMatchObject({ eintraege: [{ inhalt: { betrag: "900" } }] });
  });

  it("sagt, was noch fehlt, und sendet dann nichts", async () => {
    const { attrappe } = zeige(OFFEN);
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    fireEvent.click(screen.getByRole("button", { name: "Gewählte Werte übernehmen" }));
    expect((await screen.findByRole("alert")).textContent).toContain("mindestens einen Wert");
    const kosten = waehle("20,00 €");
    fireEvent.click(screen.getByRole("button", { name: "Einen Wert übernehmen" }));
    await screen.findByText(/Kosten „20,00 €“: Wähle die Art des Bestandteils/);
    fireEvent.change(kosten.getByLabelText("Art"), { target: { value: "kosten_vorgerichtlich" } });
    // Die Zinsregel zeigt auf einen Bestandteil, der nicht gewählt ist.
    waehle("5 Prozentpunkte über dem Basiszinssatz");
    fireEvent.click(screen.getByRole("button", { name: "2 Werte übernehmen" }));
    await screen.findByText(/Wähle, welcher Bestandteil verzinst wird/);
    expect(gesendet(attrappe)).toEqual([]);
  });

  it("sagt bei einem Bild einmal, dass die Stellen ungeprüft sind", async () => {
    const werte = ansicht.werte.map((w) => ({ ...w, beleg: "ungeprueft" }));
    zeige({ ...OFFEN, [`GET ${ERGEBNIS}`]: { ...ansicht, werte } });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    expect(screen.getAllByText(/genannten Stellen nicht nachprüfen/)).toHaveLength(1);
  });

  it("warnt vor doppelten Zinsen", async () => {
    zeige(OFFEN);
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    fireEvent.change(waehle("20,00 €").getByLabelText("Art"), { target: { value: "zinsen" } });
    expect(screen.queryByText(/zählen Zinsen doppelt/)).toBeNull();
    waehle("5 Prozentpunkte über dem Basiszinssatz");
    expect(screen.getByText(/zählen Zinsen doppelt/)).toBeTruthy();
  });

  it("behält die Auswahl, wenn das Übernehmen scheitert", async () => {
    zeige({
      ...OFFEN,
      [`POST ${ERGEBNIS}/uebernehmen`]: new Response(JSON.stringify({ detail: "Geht nicht." }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    });
    await screen.findByRole("heading", { name: "Gefundene Werte" });
    waehle("50,00 €");
    fireEvent.click(screen.getByRole("button", { name: "Einen Wert übernehmen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Geht nicht. Übernommen ist noch nichts.",
    );
    expect(within(eintrag("50,00 €")).getByRole<HTMLInputElement>("checkbox").checked).toBe(true);
  });

  it("verwirft das Ergebnis und bietet das Auslesen wieder an", async () => {
    const { attrappe } = zeige({
      ...OFFEN,
      [`DELETE ${ERGEBNIS}`]: new Response(null, { status: 204 }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Ergebnis verwerfen" }));
    await screen.findByRole("button", { name: "Freigeben und auslesen" });
    await waitFor(() => expect(gesendet(attrappe).map((a) => a.method)).toEqual(["DELETE"]));
  });
});
