// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren } from "../testhilfen";
import {
  DOKUMENTE_NICHT_ERREICHBAR,
  SERVER_NICHT_ERREICHBAR,
  Schluesselwechsel,
  offenText,
} from "./Schluesselwechsel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AUFTRAG = "0b5f3c2e-6a1d-4c8e-9f7a-2d4e6b8a0c1f";

function json(status: number, koerper: unknown) {
  return new Response(JSON.stringify(koerper), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stand(offen: number, laeuft = true, auftrag: string | null = null, texte = 0) {
  return json(200, {
    laeuft,
    offene_dokumente: offen,
    offene_texte: texte,
    sicherungsauftrag: auftrag,
  });
}

/** Antwortet der Reihe nach; danach bleibt die letzte Antwort stehen. */
function folge(antworten: Response[]) {
  const attrappe = vi.fn((_anfrage: Request) => {
    const antwort = antworten.length > 1 ? antworten.shift()! : antworten[0]!;
    return Promise.resolve(antwort.clone());
  });
  vi.stubGlobal("fetch", attrappe);
  return attrappe;
}

describe("Schlüsselwechsel", () => {
  it("treibt den Wechsel in Abschnitten an und meldet den Sicherungsauftrag", async () => {
    const attrappe = folge([stand(3), stand(1), stand(0, false, AUFTRAG)]);
    const fertig = vi.fn();
    render(<Schluesselwechsel fertig={fertig} pause={0} />);
    await waitFor(() => expect(fertig).toHaveBeenCalledWith(AUFTRAG));
    expect(attrappe).toHaveBeenCalledTimes(3);
    for (const [anfrage] of attrappe.mock.calls) {
      expect(anfrage.method).toBe("POST");
      expect(new URL(anfrage.url).pathname).toBe("/api/schluesselwechsel/abschnitt");
    }
  });

  it("zeigt, wie viele Dokumente noch offen sind", async () => {
    folge([stand(1), stand(5)]);
    render(<Schluesselwechsel fertig={() => {}} pause={60_000} />);
    expect((await screen.findByRole("region", { name: "Schlüsselwechsel" })).textContent).toContain(
      "Noch 1 Dokument.",
    );
  });

  it("nennt offene Texte, solange welche offen sind", async () => {
    folge([stand(0, true, null, 3), stand(0, true, null, 3)]);
    render(<Schluesselwechsel fertig={() => {}} pause={60_000} />);
    const anzeige = await screen.findByRole("region", { name: "Schlüsselwechsel" });
    await waitFor(() => expect(anzeige.textContent).toContain("Noch 0 Dokumente und 3 Texte."));
    expect(anzeige.textContent).toContain("alle Dokumente und Texte");
  });

  it("zählt Dokumente und Texte in Einzahl und Mehrzahl", () => {
    expect(offenText({ dokumente: 1, texte: 0 })).toBe("Noch 1 Dokument.");
    expect(offenText({ dokumente: 2, texte: 1 })).toBe("Noch 2 Dokumente und 1 Text.");
    expect(offenText({ dokumente: 0, texte: 0 })).toBe("Noch 0 Dokumente.");
  });

  it("wartet, wenn die Dokumente fehlen, und versucht es auf Wunsch erneut", async () => {
    const attrappe = folge([
      json(503, { detail: "Der Speicherort /var/lib/geheim ist nicht eingerichtet." }),
      stand(0, false),
    ]);
    const fertig = vi.fn();
    const { container } = render(<Schluesselwechsel fertig={fertig} pause={0} />);
    const meldung = await screen.findByText(/Der Schlüsselwechsel wartet/);
    // Eigene Worte statt der Meldung des Servers: nie ein Pfad.
    expect(meldung.textContent).toContain(DOKUMENTE_NICHT_ERREICHBAR);
    expect(meldung.textContent).not.toContain("/var/lib");
    expect(fertig).not.toHaveBeenCalled();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalledWith(null));
    expect(attrappe).toHaveBeenCalledTimes(2);
  });

  it("zeigt andere Ablehnungen mit der Meldung des Servers", async () => {
    folge([json(409, { detail: "Ein anderer Schlüsselwechsel läuft." })]);
    render(<Schluesselwechsel fertig={() => {}} pause={0} />);
    expect((await screen.findByText(/Der Schlüsselwechsel wartet/)).textContent).toContain(
      "Ein anderer Schlüsselwechsel läuft.",
    );
  });

  it("wartet, wenn der Server nicht antwortet", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    render(<Schluesselwechsel fertig={() => {}} pause={0} />);
    expect((await screen.findByText(/Der Schlüsselwechsel wartet/)).textContent).toContain(
      SERVER_NICHT_ERREICHBAR,
    );
    expect(screen.getByRole("button", { name: "Erneut versuchen" })).toBeTruthy();
  });

  it("hört auf, sobald die Anzeige verschwindet", async () => {
    const attrappe = folge([stand(4)]);
    const { unmount } = render(<Schluesselwechsel fertig={() => {}} pause={20} />);
    await waitFor(() => expect(attrappe).toHaveBeenCalled());
    unmount();
    const bisher = attrappe.mock.calls.length;
    await new Promise((r) => setTimeout(r, 80));
    expect(attrappe.mock.calls.length).toBeLessThanOrEqual(bisher + 1);
  });
});
