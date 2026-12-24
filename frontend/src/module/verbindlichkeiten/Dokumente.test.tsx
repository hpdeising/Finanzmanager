// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Dokumente, formatiereGroesse, HOECHSTGROESSE, LOESCHHINWEIS } from "./Dokumente";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const BASIS = `/api/verbindlichkeiten/akten/${AKTE}`;
const ZAHLUNG = {
  id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  typ: "zahlung" as const,
  datum: "2025-02-03",
  versaeumnisurteil: false,
  bekanntgabe_am: null,
  gericht_land: null,
  betrag: "150.00",
  rate: null,
  dr_aktenzeichen: null,
  gerichtsvollzieher: null,
  storniert: false,
  vertreter: null,
  titel_id: null,
  uhrzeit: null,
  richtung: null,
  art: null,
};
const DOKUMENT = {
  id: "4f3e2d1c-0b9a-4876-9543-210fedcba987",
  art: "pdf" as const,
  dateiname: "Kontoauszug Februar.pdf",
  groesse: 153600,
  angelegt_am: "2026-12-08T12:00:00Z",
  belegt: [ZAHLUNG.id],
  entwurf: false,
  bezeichnung: null,
  bezeichnung_nicht_lesbar: false,
  datum_schreiben: null,
  versendet_am: null,
  gegenstandslos: false,
};
const ENTWURF = {
  ...DOKUMENT,
  id: "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7",
  dateiname: "V-01 Entwurf 2026-12-08.pdf",
  belegt: [],
  entwurf: true,
};
const LEER = () => new Response(null, { status: 204 });

describe("Dokumente", () => {
  it("listet Dokumente mit Download, Art, Größe und Beleg", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT] });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    const link = await screen.findByRole("link", { name: "Kontoauszug Februar.pdf" });
    expect(link.getAttribute("href")).toBe(`${BASIS}/dokumente/${DOKUMENT.id}/inhalt`);
    expect(link.hasAttribute("download")).toBe(true);
    // Art, Größe und Ablage in einer Zeile, der Beleg als Etikett (Entwurf vom 21.12.2026).
    const eintrag = link.closest("li")!;
    expect(eintrag.textContent).toContain("PDF · 150 KB · abgelegt am 08.12.2026");
    expect(
      [...eintrag.querySelectorAll(".fm-etikett")].map((e) => e.textContent),
    ).toEqual(["Beleg zu: Zahlung vom 03.02.2025"]);
    expect(screen.getAllByText(/Zahlung vom 03\.02\.2025/).length).toBeGreaterThan(0);
  });

  it("kennzeichnet ein abgelegtes Schreiben als Entwurf", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [ENTWURF, DOKUMENT] });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    const entwurf = await screen.findByRole("link", { name: "V-01 Entwurf 2026-12-08.pdf" });
    expect(entwurf.closest("li")!.textContent).toContain("Entwurf");
    const zeile = screen.getByRole("link", { name: "Kontoauszug Februar.pdf" }).closest("li")!;
    expect([...zeile.querySelectorAll(".fm-etikett")].map((e) => e.textContent)).not.toContain(
      "Entwurf",
    );
    expect(screen.getAllByText("Entwurf")).toHaveLength(1);
  });

  it("führt zum Auslesen oder zur offenen Prüfung, nicht bei Entwürfen und nicht ohne Recht", async () => {
    const zweites = { ...DOKUMENT, id: "11111111-0b9a-4876-9543-210fedcba987", dateiname: "Brief.pdf" };
    bildeApiNach({
      [`${BASIS}/dokumente`]: [ENTWURF, DOKUMENT, zweites],
      [`${BASIS}/auslesungen`]: [
        { id: "x", dokument_id: zweites.id, angelegt_am: "2026-12-24T09:00:00Z" },
      ],
    });
    const { rerender } = render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    const pruefen = await screen.findByRole("link", { name: "Ergebnis prüfen: Brief.pdf" });
    expect(pruefen.getAttribute("href")).toBe(`#/akten/${AKTE}/auslesen/${zweites.id}`);
    expect(pruefen.closest("li")!.textContent).toContain("Ausgelesen, noch nicht geprüft");
    expect(
      screen.getAllByRole("link", { name: /^Mit Sprachmodell auslesen/ }).map((l) => l.getAttribute("aria-label")),
    ).toEqual(["Mit Sprachmodell auslesen: Kontoauszug Februar.pdf"]);
    rerender(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} bearbeiten={false} />);
    expect(screen.queryByRole("link", { name: /auslesen|prüfen/ })).toBeNull();
  });

  it("zeigt „Lädt …“, bis die Liste da ist, nicht „noch keine Dokumente“", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT] });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    expect(screen.getByText("Lädt …")).toBeTruthy();
    expect(screen.queryByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeNull();
    await screen.findByRole("link", { name: "Kontoauszug Februar.pdf" });
    expect(screen.queryByText("Lädt …")).toBeNull();
  });

  it("sagt, wenn es noch keine Dokumente gibt", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [] });
    render(<Dokumente akteId={AKTE} ereignisse={[]} />);
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
    expect(screen.queryByRole("form", { name: "Beleg zuordnen" })).toBeNull();
  });

  it("lädt die Datei roh hoch, auf Wunsch als Beleg eines Ereignisses", async () => {
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/dokumente`]: DOKUMENT,
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    const datei = new File(["%PDF-1.7 Beispiel"], "Kontoauszug Februar.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.change(screen.getByLabelText(/Beleg zu Ereignis/), {
      target: { value: ZAHLUNG.id },
    });
    fireEvent.submit(screen.getByRole("form", { name: "Dokument hochladen" }));
    expect(await screen.findByText("Das Dokument ist gespeichert.")).toBeTruthy();
    const hochgeladen = anfragen(attrappe).find((a) => a.method === "POST");
    expect(hochgeladen).toBeDefined();
    const url = new URL(hochgeladen!.url);
    // Der Dateiname steht im Header, nie in der URL (Protokolle ohne personenbezogene Daten).
    expect(url.searchParams.has("dateiname")).toBe(false);
    expect(hochgeladen!.url).not.toContain("Kontoauszug");
    expect(hochgeladen!.headers.get("x-dateiname")).toBe("UTF-8''Kontoauszug%20Februar.pdf");
    expect(url.searchParams.get("ereignis_id")).toBe(ZAHLUNG.id);
    expect(hochgeladen!.headers.get("content-type")).toBe("application/octet-stream");
    expect(await hochgeladen!.text()).toBe("%PDF-1.7 Beispiel");
  });

  it("sendet ohne gewähltes Ereignis keine ereignis_id", async () => {
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/dokumente`]: { ...DOKUMENT, belegt: [] },
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    const datei = new File(["%PDF-1.7"], "brief.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.submit(screen.getByRole("form", { name: "Dokument hochladen" }));
    await screen.findByText("Das Dokument ist gespeichert.");
    const url = new URL(anfragen(attrappe).find((a) => a.method === "POST")!.url);
    expect(url.searchParams.has("ereignis_id")).toBe(false);
  });

  it("sendet keine Datei über 20 MiB", async () => {
    const attrappe = bildeApiNach({ [`GET ${BASIS}/dokumente`]: [] });
    render(<Dokumente akteId={AKTE} ereignisse={[]} />);
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    const datei = new File(["x"], "gross.pdf", { type: "application/pdf" });
    Object.defineProperty(datei, "size", { value: HOECHSTGROESSE + 1 });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.submit(screen.getByRole("form", { name: "Dokument hochladen" }));
    expect(await screen.findByText("Die Datei ist größer als 20 MiB.")).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it("zeigt die Ablehnung des Servers", async () => {
    bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/dokumente`]: new Response(
        JSON.stringify({ detail: "Erlaubt sind nur PDF, JPEG und PNG." }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[]} />);
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    const datei = new File(["kein PDF"], "notiz.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.submit(screen.getByRole("form", { name: "Dokument hochladen" }));
    expect(await screen.findByText("Erlaubt sind nur PDF, JPEG und PNG.")).toBeTruthy();
  });

  it("löscht erst nach Rückfrage mit dem Hinweis auf ältere Sicherungen", async () => {
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [DOKUMENT],
      [`DELETE ${BASIS}/dokumente/${DOKUMENT.id}`]: LEER(),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Löschen: Kontoauszug Februar.pdf" }),
    );
    expect(screen.getByText(new RegExp(LOESCHHINWEIS))).toBeTruthy();
    expect(LOESCHHINWEIS).toContain(
      "In älteren Sicherungen bleibt es bis zu deren Ablauf enthalten.",
    );
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByText(new RegExp(LOESCHHINWEIS))).toBeNull();
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Löschen: Kontoauszug Februar.pdf" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    expect(await screen.findByText("Das Dokument ist gelöscht.")).toBeTruthy();
    const geloescht = anfragen(attrappe).find((a) => a.method === "DELETE");
    expect(new URL(geloescht!.url).pathname).toBe(`${BASIS}/dokumente/${DOKUMENT.id}`);
  });

  it("fügt einem Ereignis einen Beleg hinzu und entfernt ihn", async () => {
    const pfad = `${BASIS}/ereignisse/${ZAHLUNG.id}/belege`;
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [DOKUMENT],
      [`POST ${pfad}`]: LEER(),
      [`DELETE ${pfad}/${DOKUMENT.id}`]: LEER(),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    await screen.findByRole("link", { name: "Kontoauszug Februar.pdf" });
    fireEvent.change(screen.getByLabelText("Ereignis"), { target: { value: ZAHLUNG.id } });
    fireEvent.change(screen.getByLabelText("Dokument"), { target: { value: DOKUMENT.id } });
    fireEvent.submit(screen.getByRole("form", { name: "Beleg hinzufügen" }));
    expect(await screen.findByText("Der Beleg ist hinzugefügt.")).toBeTruthy();
    const hinzugefuegt = anfragen(attrappe).find((a) => a.method === "POST");
    expect(new URL(hinzugefuegt!.url).pathname).toBe(pfad);
    expect(await hinzugefuegt!.json()).toEqual({ dokument_id: DOKUMENT.id });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Beleg entfernen: Kontoauszug Februar.pdf von Zahlung vom 03.02.2025",
      }),
    );
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
    const entfernt = anfragen(attrappe).find((a) => a.method === "DELETE");
    expect(new URL(entfernt!.url).pathname).toBe(`${pfad}/${DOKUMENT.id}`);
  });

  it("listet mehrere Belege je Ereignis", async () => {
    const seite2 = {
      ...DOKUMENT,
      id: "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d",
      art: "jpeg" as const,
      dateiname: "Brief Seite 2.jpg",
    };
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT, seite2] });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    const liste = await screen.findByRole("list", { name: "Belege nach Ereignis" });
    expect(liste.textContent).toContain("Zahlung vom 03.02.2025");
    expect(
      screen.getByRole("button", {
        name: "Beleg entfernen: Kontoauszug Februar.pdf von Zahlung vom 03.02.2025",
      }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", {
        name: "Beleg entfernen: Brief Seite 2.jpg von Zahlung vom 03.02.2025",
      }),
    ).toBeTruthy();
  });

  it("bietet mit der Stufe „lesen“ nur das Herunterladen an (E-54)", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT] });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} bearbeiten={false} />);
    expect(await screen.findByRole("link", { name: "Kontoauszug Februar.pdf" })).toBeTruthy();
    expect(screen.getByText("Belege nach Ereignis")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Löschen/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Angaben/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Beleg entfernen/ })).toBeNull();
    expect(screen.queryByRole("form", { name: "Dokument hochladen" })).toBeNull();
    expect(screen.queryByRole("form", { name: "Beleg hinzufügen" })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Aktion" })).toBeNull();
  });

  it("zeigt Bezeichnung, Stand und „gegenstandslos“ eines Schriftstücks (E-60)", async () => {
    bildeApiNach({
      [`${BASIS}/dokumente`]: [
        {
          ...ENTWURF,
          bezeichnung: "Antwort auf die Mahnung\nzweite Zeile",
          datum_schreiben: "2026-12-01",
          versendet_am: "2026-12-03",
          gegenstandslos: true,
        },
      ],
    });
    render(<Dokumente akteId={AKTE} ereignisse={[]} />);
    const link = await screen.findByRole("link", { name: /V-01/ });
    const zelle = link.closest("li")!;
    // Gegenstandslose Dokumente stehen zugeklappt unter den übrigen.
    expect(zelle.closest("details")?.open).toBe(false);
    expect(screen.getByText("1 gegenstandsloses Dokument anzeigen")).toBeTruthy();
    expect(zelle.textContent).toContain("Entwurf");
    expect(zelle.textContent).toContain("Gegenstandslos");
    expect(zelle.textContent).toContain("Antwort auf die Mahnung\nzweite Zeile");
    expect(zelle.textContent).toContain("Schreiben vom 01.12.2026 · versendet am 03.12.2026");
  });

  it("sagt, wenn sich die Bezeichnung nicht öffnen lässt", async () => {
    bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [{ ...DOKUMENT, bezeichnung_nicht_lesbar: true }],
      [`PUT ${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`]: LEER(),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    expect(await screen.findByText("Bezeichnung nicht lesbar")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Angaben ändern: Kontoauszug Februar.pdf" }),
    );
    expect(screen.getByText(/Die bisherige Bezeichnung lässt sich nicht öffnen/)).toBeTruthy();
    expect((screen.getByLabelText(/^Bezeichnung/) as HTMLTextAreaElement).value).toBe("");
  });

  it("ändert die Angaben und bietet den Versand als Schriftverkehr an", async () => {
    const pfad = `${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`;
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [DOKUMENT],
      [`PUT ${pfad}`]: LEER(),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Angaben ändern: Kontoauszug Februar.pdf" }),
    );
    expect(
      screen.getByRole("heading", { name: "Angaben zu „Kontoauszug Februar.pdf“" }),
    ).toBeTruthy();
    const bezeichnung = screen.getByLabelText(/^Bezeichnung/);
    expect(document.activeElement).toBe(bezeichnung);
    expect(bezeichnung.getAttribute("maxlength")).toBe("2000");
    fireEvent.change(bezeichnung, { target: { value: "  Widerspruch  " } });
    fireEvent.change(screen.getByLabelText(/^Datum des Schreibens/), {
      target: { value: "2026-12-01" },
    });
    fireEvent.change(screen.getByLabelText(/^Versendet am/), { target: { value: "2026-12-03" } });
    fireEvent.click(screen.getByLabelText("Gegenstandslos"));
    fireEvent.click(screen.getByRole("button", { name: "Angaben speichern" }));

    expect(await screen.findByText("Die Angaben sind gespeichert.")).toBeTruthy();
    const gesendet = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(new URL(gesendet!.url).pathname).toBe(pfad);
    expect(await gesendet!.json()).toEqual({
      bezeichnung: "Widerspruch",
      datum_schreiben: "2026-12-01",
      versendet_am: "2026-12-03",
      gegenstandslos: true,
    });
    expect(screen.queryByRole("button", { name: "Angaben speichern" })).toBeNull();

    // Angeboten, nicht erfasst (Kap. 9): Es geht keine Anfrage an Verlauf oder Schriftverkehr.
    const angebot = screen.getByRole("group", { name: /Versendet am 03\.12\.2026/ });
    expect(angebot.textContent).toContain("als ausgehenden Schriftverkehr erfassen");
    const link = screen.getByRole("link", { name: "Zum Verlauf" });
    expect(link.getAttribute("href")).toBe(`#/akten/${AKTE}/verlauf`);
    expect(anfragen(attrappe).every((a) => ["GET", "PUT"].includes(a.method))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Nicht erfassen" }));
    expect(screen.queryByRole("group", { name: /Versendet am/ })).toBeNull();
  });

  it("sendet leere Felder als null und bietet ohne neuen Versand nichts an", async () => {
    const pfad = `${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`;
    const vorher = { ...DOKUMENT, bezeichnung: "Alt", versendet_am: "2026-12-03" };
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [vorher],
      [`PUT ${pfad}`]: LEER(),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Angaben ändern: Kontoauszug Februar.pdf" }),
    );
    expect((screen.getByLabelText(/^Versendet am/) as HTMLInputElement).value).toBe("2026-12-03");
    fireEvent.change(screen.getByLabelText(/^Bezeichnung/), { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Angaben speichern" }));
    expect(await screen.findByText("Die Angaben sind gespeichert.")).toBeTruthy();
    const gesendet = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(await gesendet!.json()).toEqual({
      bezeichnung: null,
      datum_schreiben: null,
      versendet_am: "2026-12-03",
      gegenstandslos: false,
    });
    expect(screen.queryByRole("group", { name: /Versendet am/ })).toBeNull();
  });

  it("verwirft die Angaben mit „Abbrechen“ und zeigt Fehler des Servers", async () => {
    const pfad = `${BASIS}/dokumente/${DOKUMENT.id}/schriftstueck`;
    const attrappe = bildeApiNach({
      [`GET ${BASIS}/dokumente`]: [DOKUMENT],
      [`PUT ${pfad}`]: new Response(
        JSON.stringify({ detail: "Die Bezeichnung hat höchstens 2.000 Zeichen." }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    const knopf = await screen.findByRole("button", {
      name: "Angaben ändern: Kontoauszug Februar.pdf",
    });
    fireEvent.click(knopf);
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("button", { name: "Angaben speichern" })).toBeNull();
    expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(false);

    fireEvent.click(knopf);
    fireEvent.click(screen.getByRole("button", { name: "Angaben speichern" }));
    expect(await screen.findByText("Die Bezeichnung hat höchstens 2.000 Zeichen.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Angaben speichern" })).toBeTruthy();
  });

  it("formatiert Größen mit Basis 1024", () => {
    expect(formatiereGroesse(512)).toBe("512 Byte");
    expect(formatiereGroesse(1536)).toBe("1,5 KB");
    expect(formatiereGroesse(HOECHSTGROESSE)).toBe("20 MB");
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT] });
    const { container } = render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Löschen: Kontoauszug Februar.pdf" }),
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("hat mit offenem Formular für die Angaben keine erkennbaren Barrieren", async () => {
    bildeApiNach({ [`${BASIS}/dokumente`]: [DOKUMENT] });
    const { container } = render(<Dokumente akteId={AKTE} ereignisse={[ZAHLUNG]} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Angaben ändern: Kontoauszug Februar.pdf" }),
    );
    expect(await barrieren(container)).toEqual([]);
  });
});
