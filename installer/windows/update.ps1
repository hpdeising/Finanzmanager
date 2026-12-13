# SPDX-License-Identifier: AGPL-3.0-or-later
<#
.SYNOPSIS
Update des Finanzmanagers unter Windows (Fachkonzept Kap. 11.2, "Ablauf eines Updates"; README
"Aktualisieren").

.DESCRIPTION
Aufruf in PowerShell im Ordner des Finanzmanagers:
  powershell -ExecutionPolicy Bypass -File .\installer\windows\update.ps1 $HOME\Downloads\finanzmanager-v0.2.0.tar.gz

Neben dem Archiv muss die Pruefsumme aus demselben Release liegen (....tar.gz.sha256). Den
Ablauf beschreibt Invoke-FmAktualisierung in installer\windows\gemeinsam.ps1: sichern und die
Sicherung kennzeichnen, neue Dateien einspielen, install.ps1 der neuen Fassung, Funktionspruefung,
bei Fehler zurueck zur Vorversion.

.PARAMETER Archiv
Das Archiv finanzmanager-<Fassung>.tar.gz aus dem Release.
#>
param(
    [Parameter(Position = 0)][string]$Archiv = ""
)
$ErrorActionPreference = "Stop"
$installSkript = "installer\windows\install.ps1"
if (-not $Archiv) {
    [Console]::Error.WriteLine("Aufruf: powershell -ExecutionPolicy Bypass -File .\installer\windows\update.ps1 finanzmanager-<Fassung>.tar.gz")
    exit 1
}
# Das Archiv relativ zum Ort des Aufrufs, nicht zum Installationsordner.
$Archiv = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine((Get-Location).ProviderPath, $Archiv))
$script:FmOrdner = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($PSScriptRoot, "..", ".."))
Set-Location -LiteralPath $script:FmOrdner
[Environment]::CurrentDirectory = $script:FmOrdner
# Das Update ersetzt auch diese Dateien; PowerShell hat sie hier schon vollstaendig gelesen.
. ([System.IO.Path]::Combine($PSScriptRoot, "gemeinsam.ps1"))
. ([System.IO.Path]::Combine($PSScriptRoot, "plattform.ps1"))

try {
    Invoke-FmAktualisierung -Archiv $Archiv -InstallSkript $installSkript
} catch {
    if ($_.Exception.Data["FmFehler"]) {
        [Console]::Error.WriteLine($_.Exception.Message)
    } else {
        [Console]::Error.WriteLine(($_ | Out-String))
    }
    exit 1
}
