# SPDX-License-Identifier: AGPL-3.0-or-later
# Unter Windows (Testbetrieb und Installation): Bestand aus einem anderen Programm uebernehmen
# (Fachkonzept Kap. 8, 11.2). Ein Uebernahmepaket (ZIP-Archiv mit paket.json und dokumente/)
# pruefen und uebernehmen:
#
#   powershell -ExecutionPolicy Bypass -File .\uebernehmen.ps1 uebernahme.zip         Probelauf
#   powershell -ExecutionPolicy Bypass -File .\uebernehmen.ps1 -Echt uebernahme.zip   wirklich
#
# Ohne -Echt ein Probelauf: alles pruefen, nichts schreiben. Fragt nach Anmeldename und
# Passwort; ohne Terminal kommen sie als erste und zweite Zeile der Standardeingabe. Wer sich
# anmeldet, wird Eigentuemer des Uebernommenen. Was schon uebernommen ist, ueberspringt ein
# zweiter Lauf. Der Bericht nennt Akten nur mit ihrem Schluessel aus dem Paket und Stellen im
# Paket als Pfad, keine Namen und keine Betraege.
#
# Exit-Code 0: nichts gescheitert. 1: Paket abgelehnt oder etwas gescheitert. 2: falscher
# Aufruf. 3: Anmeldung fehlgeschlagen.
param(
    [Parameter(Position = 0)][string]$Paket,
    [switch]$Echt
)
$ErrorActionPreference = "Stop"

if (-not $Paket) {
    [Console]::Error.WriteLine("Aufruf: .\uebernehmen.ps1 [-Echt] uebernahme.zip")
    exit 2
}
if (-not (Test-Path -PathType Leaf -LiteralPath $Paket)) {
    [Console]::Error.WriteLine("Das Uebernahmepaket $Paket gibt es nicht.")
    exit 2
}
# Pfad zum Paket vor dem Wechsel in den Ordner der Installation aufloesen.
$datei = Get-Item -LiteralPath $Paket
$verzeichnis = $datei.DirectoryName
$name = $datei.Name
Set-Location -Path $PSScriptRoot

$terminal = @()
# Am Terminal fragt der Dienst ohne Echo nach dem Passwort; sonst liest er die Standardeingabe.
# (Namen in PowerShell unterscheiden nicht nach Gross- und Kleinschreibung: $Echt ist der Schalter.)
if ([Console]::IsInputRedirected) { $terminal += "-T" }
$lauf = @()
if ($Echt) { $lauf += "--echt" }
docker compose run --rm @terminal -v "${verzeichnis}:/uebernahme:ro" werkzeug python -m app.kern.uebernahme @lauf "/uebernahme/$name"
exit $LASTEXITCODE
