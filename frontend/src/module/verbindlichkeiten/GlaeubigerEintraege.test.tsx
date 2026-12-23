// SPDX-License-Identifier: AGPL-3.0-or-later
// Schriftverkehr und Dokumente am Gläubiger (Fachkonzept Kap. 4.5, E-57). Alle Texte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { GlaeubigerEintraege } from "./GlaeubigerEintraege";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "5d0f4a3e-1c2b-4a9d-8e7f-6a5b4c3d2e1f";
const BASIS = `/api/verbindlichkeiten/glaeubiger/${ID}`;
const BRIEF = {
  id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  typ: "schriftverkehr",
  datum: "2024-03-05",
  uhrzeit: "09:30",
  richtung: "ausgehend",
  art: "Brief",
  text: "Bitte um Auskunft\nzweite Zeile",
  betrag: null,
  storniert: false,
  nicht_lesbar: false,
};
const UNLESBAR = {
  ...BRIEF,
  id: "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7",
  datum: "2024-03-07",
  uhrzeit: null,
  richtung: "eingehend",
  art: null,
  text: null,
  nicht_lesbar: true,
};
const DOKUMENT = {
  id: "4f3e2d1c-0b9a-4876-9543-210fedcba987",
  art: "pdf",
  dateiname: "Antwortschreiben.pdf",
  groesse: 2048,
  angelegt_am: "2026-12-08T12:00:00Z",
  belegt: [BRIEF.id],
  entwurf: false,
  bezeichnung: null,
  bezeichnung_nicht_lesbar: false,
  datum_schreiben: null,
  versendet_am: null,
  gegenstandslos: false,
};
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

function abschnitt(): HTMLElement {
  return screen.getByRole("region", { name: "Schriftverkehr am Gläubiger" });
}

describe("GlaeubigerEintraege", () => {
  it("zeigt Schriftverkehr und Dokumente am Gläubiger", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF, UNLESBAR],
      [`${BASIS}/dokumente`]: [DOKUMENT],
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    await screen.findByText("05.03.2024, 09:30 Uhr");
    const tabelle = within(abschnitt()).getByRole("table");
    expect(
      [...tabelle.querySelectorAll("tbody tr")].map((tr) =>
        [...tr.querySelectorAll("td")].slice(0, 2).map((td) => td.textContent),
      ),
    ).toEqual([
      ["05.03.2024, 09:30 Uhr", `Ausgehend · Brief${BRIEF.text}`],
      ["07.03.2024", "Eingehendnicht lesbar"],
    ]);
    expect(screen.getByRole("heading", { name: "Dokumente am Gläubiger" })).toBeTruthy();
    const link = await screen.findByRole("link", { name: "Antwortschreiben.pdf" });
    expect(link.getAttribute("href")).toBe(`${BASIS}/dokumente/${DOKUMENT.id}/inhalt`);
    expect(screen.getAllByText("Schriftverkehr vom 05.03.2024").length).toBeGreaterThan(0);
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("sagt, wenn noch nichts am Gläubiger steht", async () => {
    bildeApiNach({ [`POST ${BASIS}/chronik`]: [], [`${BASIS}/dokumente`]: [] });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    expect(await screen.findByText("Am Gläubiger steht noch kein Schriftverkehr.")).toBeTruthy();
    expect(await screen.findByText("Am Gläubiger liegen noch keine Dokumente.")).toBeTruthy();
  });

  it("sendet Filter und Suche im Rumpf und hält die Belege ohne Filter", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [DOKUMENT],
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    await screen.findByText("05.03.2024, 09:30 Uhr");
    fireEvent.click(screen.getByRole("checkbox", { name: "Eingehend" }));
    // Am Gläubiger gibt es keinen Verlauf; der Name für Screenreader nennt den Schriftverkehr.
    expect(screen.getByRole("search", { name: "Schriftverkehr filtern" })).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox", { name: /^Suche im Schriftverkehr/ }), {
      target: { value: " Auskunft " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Anzeigen" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", `${BASIS}/chronik`)).toEqual([
        { richtungen: [], suche: "" },
        { richtungen: ["eingehend"], suche: "Auskunft" },
        { richtungen: [], suche: "" },
      ]),
    );
    for (const anfrage of anfragen(attrappe)) {
      expect(new URL(anfrage.url).search).toBe("");
    }
    expect(screen.getByRole("button", { name: "Alle zeigen" })).toBeTruthy();
  });

  it("erfasst einen Schriftverkehr am Gläubiger", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [],
      [`${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/schriftverkehr`]: new Response(JSON.stringify({ id: BRIEF.id }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    await screen.findByText("Am Gläubiger steht noch kein Schriftverkehr.");
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2024-03-05" } });
    fireEvent.change(screen.getByLabelText("Richtung"), { target: { value: "ausgehend" } });
    fireEvent.change(screen.getByLabelText(/^Art/), { target: { value: " Brief " } });
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "Bitte um Auskunft" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Gespeichert.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", `${BASIS}/schriftverkehr`)).toEqual([
      {
        datum: "2024-03-05",
        uhrzeit: null,
        richtung: "ausgehend",
        art: "Brief",
        text: "Bitte um Auskunft",
      },
    ]);
    // Kein Angebot für Anerkenntnis oder Verfahrenshandlung: Die gibt es nur an einer Akte.
    expect(screen.queryByRole("button", { name: /Anerkenntnis/ })).toBeNull();
  });

  it("ändert einen Eintrag und löscht ihn nach Rückfrage", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [],
      [`PUT ${BASIS}/schriftverkehr/${BRIEF.id}`]: LEER(),
      [`DELETE ${BASIS}/schriftverkehr/${BRIEF.id}`]: LEER(),
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    await screen.findByText("05.03.2024, 09:30 Uhr");
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    expect(screen.getByRole("heading", { name: "Schriftverkehr ändern" })).toBeTruthy();
    expect((screen.getByLabelText("Text") as HTMLTextAreaElement).value).toBe(BRIEF.text);
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "Neuer Text" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${BASIS}/schriftverkehr/${BRIEF.id}`)).toEqual([
        {
          datum: "2024-03-05",
          uhrzeit: "09:30",
          richtung: "ausgehend",
          art: "Brief",
          text: "Neuer Text",
        },
      ]),
    );
    expect(await screen.findByRole("heading", { name: "Schriftverkehr erfassen" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter(
          (a) =>
            a.method === "DELETE" &&
            new URL(a.url).pathname === `${BASIS}/schriftverkehr/${BRIEF.id}`,
        ),
      ).toHaveLength(1),
    );
  });

  it("lädt ein Dokument am Gläubiger hoch, mit Beleg zum Eintrag", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/dokumente`]: new Response(JSON.stringify(DOKUMENT), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    await screen.findByText("Am Gläubiger liegen noch keine Dokumente.");
    const datei = new File(["%PDF-1.7"], "Antwortschreiben.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.change(screen.getByLabelText(/^Beleg zu Ereignis/), {
      target: { value: BRIEF.id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Hochladen" }));
    expect(await screen.findByText("Das Dokument ist gespeichert.")).toBeTruthy();
    const hoch = anfragen(attrappe).find(
      (a) => a.method === "POST" && new URL(a.url).pathname === `${BASIS}/dokumente`,
    );
    expect(new URL(hoch!.url).searchParams.get("ereignis_id")).toBe(BRIEF.id);
  });

  it("belegt nach dem Versand eines Dokuments einen Schriftverkehr vor, ohne ihn zu erfassen", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [],
      [`GET ${BASIS}/dokumente`]: [DOKUMENT],
      [`PUT ${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`]: LEER(),
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Angaben ändern: Antwortschreiben.pdf" }),
    );
    fireEvent.change(screen.getByLabelText(/^Versendet am/), { target: { value: "2024-03-06" } });
    fireEvent.click(screen.getByRole("button", { name: "Angaben speichern" }));
    const erfassen = await screen.findByRole("button", { name: "Schriftverkehr erfassen" });
    expect(
      await koerper(attrappe, "PUT", `${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`),
    ).toEqual([
      {
        bezeichnung: null,
        datum_schreiben: null,
        versendet_am: "2024-03-06",
        gegenstandslos: false,
      },
    ]);
    fireEvent.click(erfassen);

    const datum = within(abschnitt()).getByLabelText("Datum") as HTMLInputElement;
    expect(datum.value).toBe("2024-03-06");
    expect(document.activeElement).toBe(datum);
    expect((within(abschnitt()).getByLabelText("Richtung") as HTMLSelectElement).value).toBe(
      "ausgehend",
    );
    expect(screen.queryByRole("group", { name: /Versendet am/ })).toBeNull();
    await waitFor(() =>
      expect(
        anfragen(attrappe).some((a) => new URL(a.url).pathname.endsWith("/schriftverkehr")),
      ).toBe(false),
    );
  });

  it("meldet einen Fehler des Servers", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: new Response(JSON.stringify({ detail: "Gläubiger unbekannt." }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
      [`${BASIS}/dokumente`]: [],
    });
    render(<GlaeubigerEintraege glaeubigerId={ID} />);
    expect(await screen.findByText("Gläubiger unbekannt.")).toBeTruthy();
  });
});
