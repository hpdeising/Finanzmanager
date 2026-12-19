// SPDX-License-Identifier: AGPL-3.0-or-later
// Einstieg der Oberfläche. KERN und die Schrift Fira Sans bindet index.html unverändert ein
// (scripts/kern.mjs). Das Layout „Haushaltsbuch“ legt sich als eigene Schicht darüber
// (kern/haushaltsbuch/); die Reihenfolge der Imports ist die Reihenfolge der Kaskade.
import "./kern/stil.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght.css";
import "./kern/haushaltsbuch/tokens.css";
import "./kern/haushaltsbuch/schicht.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";

const wurzel = document.getElementById("app");
if (wurzel) {
  createRoot(wurzel).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
