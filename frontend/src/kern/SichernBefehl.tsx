// SPDX-License-Identifier: AGPL-3.0-or-later
// Befehl zum Sichern auf Abruf, für die Hinweise der Oberfläche (Fachkonzept 11.1, README
// „Sichern“): ./sichern.sh unter Linux und macOS, sichern.ps1 unter Windows. Die
// Ausführungsrichtlinie von Windows blockiert ein heruntergeladenes Skript, wenn man es nur mit
// .\sichern.ps1 aufruft; deshalb der längere Befehl wie im README.

export const SICHERN_WINDOWS = "powershell -ExecutionPolicy Bypass -File .\\sichern.ps1";

/** „./sichern.sh, unter Windows powershell … .\sichern.ps1“, beide als Code. */
export function SichernBefehl() {
  return (
    <>
      <code>./sichern.sh</code>, unter Windows <code>{SICHERN_WINDOWS}</code>
    </>
  );
}
