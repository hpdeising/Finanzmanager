// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { widgetKomponente } from "./dashboard/register";
import { formatiereZeitpunkt } from "./datum";
import { SICHERN_WINDOWS } from "./SichernBefehl";
import { SicherungsWarnung, SicherungWidget } from "./Sicherungsstand";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PFAD = "/api/sicherungsstand";
const LETZTE = "2026-12-09T20:30:00Z";

type Stand = {
  letzte_sicherung: string | null;
  letzter_versuch: string | null;
  ergebnis: "erfolg" | "fehlgeschlagen" | "ziel_ohne_markierung" | null;
  warnung: "fehlgeschlagen" | "ziel_ohne_markierung" | "veraltet" | "keine" | null;
};

const OK: Stand = {
  letzte_sicherung: LETZTE,
  letzter_versuch: LETZTE,
  ergebnis: "erfolg",
  warnung: null,
};

/** Nacheinander diese Stände liefern, danach immer den letzten. */
function staende(...folge: Stand[]) {
  const attrappe = vi.fn((anfrage: Request) => {
    const index = Math.min(attrappe.mock.calls.length - 1, folge.length - 1);
    expect(new URL(anfrage.url).pathname).toBe(PFAD);
    return Promise.resolve(
      new Response(JSON.stringify(folge[index]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", attrappe);
  return attrappe;
}

function banner(): HTMLElement | null {
  return screen.queryByRole("region", { name: "Warnung zur Sicherung" });
}

describe("formatiereZeitpunkt", () => {
  it("zeigt Datum und Uhrzeit in deutscher Zeit", () => {
    expect(formatiereZeitpunkt("2026-12-09T20:30:00Z")).toBe("09.12.2026, 21:30 Uhr");
    expect(formatiereZeitpunkt("2026-07-01T06:05:00Z")).toBe("01.07.2026, 08:05 Uhr");
  });
});

describe("Warnung über allen Seiten", () => {
  it("nennt den Grund in Worten und verweist auf ./sichern.sh und sichern.ps1", async () => {
    staende({
      letzte_sicherung: LETZTE,
      letzter_versuch: "2026-12-11T02:30:00Z",
      ergebnis: "ziel_ohne_markierung",
      warnung: "ziel_ohne_markierung",
    });
    render(<SicherungsWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    const text = banner()!.textContent!;
    expect(text).toContain("Ziel nicht eingehängt oder falsch gewählt");
    expect(text).toContain("./sichern.sh");
    expect(text).toContain(`unter Windows ${SICHERN_WINDOWS}`);
    expect(text).toContain(formatiereZeitpunkt(LETZTE));
    expect(text).toContain("Achtung");
  });

  it.each([
    ["fehlgeschlagen", "Sicherung gescheitert"],
    ["veraltet", "älter als 36 Stunden"],
    ["keine", "noch keine Sicherung"],
  ] as const)("Grund %s: %s", async (warnung, grund) => {
    staende({
      letzte_sicherung: warnung === "keine" ? null : LETZTE,
      letzter_versuch: warnung === "keine" ? null : LETZTE,
      ergebnis: warnung === "fehlgeschlagen" ? "fehlgeschlagen" : warnung === "keine" ? null : "erfolg",
      warnung,
    });
    render(<SicherungsWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    expect(banner()!.textContent).toContain(grund);
    expect(banner()!.textContent).toContain("./sichern.sh");
    expect(banner()!.textContent).toContain(SICHERN_WINDOWS);
  });

  it("lässt sich nicht schließen", async () => {
    staende({ ...OK, warnung: "veraltet" });
    render(<SicherungsWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("zeigt nichts, solange die Sicherung aktuell ist", async () => {
    const attrappe = staende(OK);
    render(<SicherungsWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    expect(banner()).toBeNull();
  });

  it("verschwindet mit der nächsten erfolgreichen Sicherung", async () => {
    staende({ ...OK, ergebnis: "fehlgeschlagen", warnung: "fehlgeschlagen" }, OK);
    render(<SicherungsWarnung abstand={5} />);
    await waitFor(() => expect(banner()).not.toBeNull());
    await waitFor(() => expect(banner()).toBeNull());
  });

  it("fragt nach einem Seitenwechsel neu", async () => {
    const attrappe = staende(OK);
    render(<SicherungsWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(2));
  });

  it("zeigt nichts, wenn der Server den Stand nicht liefert, und meldet die Prüfung", async () => {
    const attrappe = bildeApiNach({});
    const geprueft = vi.fn();
    render(<SicherungsWarnung geprueft={geprueft} />);
    // Die Übersicht wartet darauf; sie erscheint auch ohne Antwort zum Stand.
    await waitFor(() => expect(geprueft).toHaveBeenCalled());
    expect(anfragen(attrappe)).toHaveLength(1);
    expect(banner()).toBeNull();
  });

  it("meldet die Prüfung erst mit einer Antwort, die sie auch zeigt", async () => {
    // Im StrictMode fragt der erste, gleich wieder abgebaute Aufbau ebenfalls; seine Antwort zählt
    // nicht. Meldete er die Prüfung, erschiene die Übersicht vor der Warnung und rutschte.
    const antworten: ((antwort: Response) => void)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((antworte) => antworten.push(antworte))),
    );
    const antwort = () => Response.json({ ...OK, warnung: "veraltet" });
    const geprueft = vi.fn();
    render(
      <StrictMode>
        <SicherungsWarnung geprueft={geprueft} />
      </StrictMode>,
    );
    await waitFor(() => expect(antworten).toHaveLength(2));
    await act(async () => {
      antworten[0]?.(antwort());
      await new Promise((fertig) => setTimeout(fertig, 20));
    });
    expect(geprueft).not.toHaveBeenCalled();
    antworten[1]?.(antwort());
    await waitFor(() => expect(banner()).not.toBeNull());
    await waitFor(() => expect(geprueft).toHaveBeenCalled());
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    staende({ ...OK, warnung: "veraltet" });
    const { container } = render(<SicherungsWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Widget „Sicherung“ im Dashboard", () => {
  it("ist beim Kern registriert", () => {
    expect(widgetKomponente("kern.sicherung")).toBe(SicherungWidget);
  });

  it("zeigt den Zeitpunkt der letzten Sicherung", async () => {
    staende(OK);
    render(<SicherungWidget titel="Sicherung" pfad={PFAD} />);
    expect(
      await screen.findByText(`Letzte Sicherung: ${formatiereZeitpunkt(LETZTE)}`),
    ).toBeTruthy();
    expect(screen.getByText(/^Letzte Sicherung/).className).toContain("fm-widget__satz");
    expect(screen.queryByText(/sichern\.sh/)).toBeNull();
  });

  it("zeigt bei einer Warnung nur den Stand, keinen zweiten Warnkasten", async () => {
    // Die Warnung steht im Banner über der Seite (SicherungsWarnung), nicht noch einmal im Widget.
    staende({
      letzte_sicherung: LETZTE,
      letzter_versuch: "2026-12-11T02:30:00Z",
      ergebnis: "fehlgeschlagen",
      warnung: "fehlgeschlagen",
    });
    const { container } = render(<SicherungWidget titel="Sicherung" pfad={PFAD} />);
    expect(
      await screen.findByText(`Letzte Sicherung: ${formatiereZeitpunkt(LETZTE)}`),
    ).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(container.querySelector(".kern-alert")).toBeNull();
    expect(screen.queryByText(/Sicherung gescheitert/)).toBeNull();
    expect(screen.queryByText(/sichern\.sh/)).toBeNull();
  });

  it("sagt, wenn es noch keine Sicherung gibt", async () => {
    staende({ letzte_sicherung: null, letzter_versuch: null, ergebnis: null, warnung: "keine" });
    render(<SicherungWidget titel="Sicherung" pfad={PFAD} />);
    expect(await screen.findByText("Letzte Sicherung: noch keine")).toBeTruthy();
  });
});
