// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { SprachmodellZugang } from "./SprachmodellZugang";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PFAD = "/api/zugang/sprachmodell";
const AUS = { freigeschaltet: false, seit: null };
const SEIT = "2026-12-20T09:30:00Z";
const AN = { freigeschaltet: true, seit: SEIT };
// Erfundenes Token im Format des Servers: 52 Zeichen Base32 in Vierergruppen.
const TOKEN = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567-ABCD-EFGH-IJKL-MNOP-QRST";
const LEER = () => new Response(null, { status: 204 });

function passwort(wert = "Kartoffelsalat-42") {
  fireEvent.change(screen.getByLabelText("Passwort zur Bestätigung"), { target: { value: wert } });
}

describe("Zugang für Sprachmodelle", () => {
  it("ist aus und nennt vor dem Freischalten Cloud-Anbieter und lokale Modelle", async () => {
    bildeApiNach({ [`GET ${PFAD}`]: AUS });
    render(<SprachmodellZugang />);
    expect(await screen.findByText("Der Zugang ist aus.")).toBeTruthy();
    const hinweis = screen.getByText(/in der Cloud/).textContent ?? "";
    expect(hinweis).toContain("an dessen Anbieter");
    expect(hinweis).toContain("auf deinem Rechner");
    expect(hinweis).toContain("Vorschlag wirkt erst, wenn du ihn");
    expect(screen.queryByRole("button", { name: "Zugang widerrufen" })).toBeNull();
  });

  it("schaltet mit dem Passwort frei und zeigt das Token einmal", async () => {
    const attrappe = bildeApiNach({
      [`GET ${PFAD}`]: AUS,
      [`POST ${PFAD}`]: { zugangstoken: TOKEN, seit: SEIT },
    });
    render(<SprachmodellZugang />);
    await screen.findByText("Der Zugang ist aus.");
    passwort();
    fireEvent.click(screen.getByRole("button", { name: "Zugang freischalten" }));
    expect(await screen.findByText(TOKEN)).toBeTruthy();
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(JSON.parse(await post.text())).toEqual({ passwort: "Kartoffelsalat-42" });
    expect(screen.getByText(/freigeschaltet seit/).textContent).toContain("20.12.2026");
    expect(screen.getByText(/nur dieses eine Mal/)).toBeTruthy();
    expect((screen.getByLabelText("Passwort zur Bestätigung") as HTMLInputElement).value).toBe("");
    expect(screen.getByRole("button", { name: "Neues Zugangstoken erzeugen" })).toBeTruthy();
  });

  it("zeigt mit dem Token einen fertigen Eintrag für die MCP-App, das Token nur in env", async () => {
    bildeApiNach({
      [`GET ${PFAD}`]: AUS,
      [`POST ${PFAD}`]: { zugangstoken: TOKEN, seit: SEIT },
    });
    const { container } = render(<SprachmodellZugang />);
    await screen.findByText("Der Zugang ist aus.");
    passwort();
    fireEvent.click(screen.getByRole("button", { name: "Zugang freischalten" }));
    await screen.findByText(TOKEN);
    const block = container.querySelector("pre.fm-konfiguration");
    expect(block).not.toBeNull();
    const eintrag = JSON.parse(block!.textContent ?? "") as {
      mcpServers: {
        finanzmanager: { command: string; args: string[]; env: Record<string, string> };
      };
    };
    const server = eintrag.mcpServers.finanzmanager;
    expect(server.command).toBe("docker");
    expect(server.args).toEqual([
      "compose",
      "-f",
      "<Installationsverzeichnis>/docker-compose.yml",
      "exec",
      "-T",
      "-e",
      "FINANZMANAGER_MCP_TOKEN",
      "backend",
      "finanzmanager-mcp",
    ]);
    expect(server.env).toEqual({ FINANZMANAGER_MCP_TOKEN: TOKEN });
    expect(server.args.join(" ")).not.toContain(TOKEN);
    expect(screen.getByText(/Ersetze/).textContent).toContain("<Installationsverzeichnis>");
    expect(screen.getByText(/Ersetze/).textContent).toContain(
      "Abschnitt „Sprachmodelle anbinden (MCP)“",
    );
  });

  it("zeigt bei bestehendem Zugang kein Token, nur den Stand", async () => {
    bildeApiNach({ [`GET ${PFAD}`]: AN });
    render(<SprachmodellZugang />);
    expect(await screen.findByText(/freigeschaltet seit/)).toBeTruthy();
    expect(screen.queryByText("Dein Zugangstoken:")).toBeNull();
    expect(document.querySelector("pre.fm-konfiguration")).toBeNull();
    expect(screen.getByText(/ersetzt das bisherige/)).toBeTruthy();
  });

  it("meldet ein falsches Passwort", async () => {
    bildeApiNach({
      [`GET ${PFAD}`]: AUS,
      [`POST ${PFAD}`]: new Response(JSON.stringify({ detail: "Das Passwort stimmt nicht." }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<SprachmodellZugang />);
    await screen.findByText("Der Zugang ist aus.");
    passwort("falsch");
    fireEvent.click(screen.getByRole("button", { name: "Zugang freischalten" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Das Passwort stimmt nicht.");
    expect(screen.queryByText("Dein Zugangstoken:")).toBeNull();
    expect(screen.getByText("Der Zugang ist aus.")).toBeTruthy();
  });

  it("widerruft den Zugang", async () => {
    const attrappe = bildeApiNach({ [`GET ${PFAD}`]: AN, [`DELETE ${PFAD}`]: LEER() });
    render(<SprachmodellZugang />);
    fireEvent.click(await screen.findByRole("button", { name: "Zugang widerrufen" }));
    expect((await screen.findByRole("status")).textContent).toContain("Der Zugang ist widerrufen.");
    expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(1);
    expect(screen.getByText("Der Zugang ist aus.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Zugang freischalten" })).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ [`GET ${PFAD}`]: AN, [`POST ${PFAD}`]: { zugangstoken: TOKEN, seit: SEIT } });
    const { container } = render(<SprachmodellZugang />);
    await screen.findByText(/freigeschaltet seit/);
    expect(await barrieren(container)).toEqual([]);
    passwort();
    fireEvent.click(screen.getByRole("button", { name: "Neues Zugangstoken erzeugen" }));
    await waitFor(() => expect(screen.getByText(TOKEN)).toBeTruthy());
    expect(await barrieren(container)).toEqual([]);
  });
});
