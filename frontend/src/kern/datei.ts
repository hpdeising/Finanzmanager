// SPDX-License-Identifier: AGPL-3.0-or-later

/** Inhalt der Datei als Base64; der Teil vor dem Komma nennt nur ihre Art. */
export function alsBase64(datei: File): Promise<string> {
  return new Promise((fertig, fehler) => {
    const leser = new FileReader();
    leser.onload = () => fertig(String(leser.result).split(",")[1] ?? "");
    leser.onerror = () => fehler(leser.error);
    leser.readAsDataURL(datei);
  });
}
