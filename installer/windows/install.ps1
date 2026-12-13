# SPDX-License-Identifier: AGPL-3.0-or-later
<#
.SYNOPSIS
Installation des Finanzmanagers unter Windows (Fachkonzept Kap. 11.2, README "Installieren unter
Windows").

.DESCRIPTION
Prueft Docker Desktop mit WSL2, installiert es aber nicht: Fehlt etwas, nennt das Skript die
offizielle Anleitung und hoert auf. Dann wie unter Linux und macOS: Geheimnisse und Einmalcode
in die .env, Ziel und Uhrzeit der Sicherung festlegen und das Ziel markieren, Container starten,
BitLocker pruefen, Wiederherstellungsprobe mit dem Wiederherstellungsschluessel. Liegt eine
bilder.env bei (Archiv einer veroeffentlichten Fassung), laedt Compose die Images von ghcr.io;
sonst baut es sie aus dem Quellcode. Wiederholbar: Eine vorhandene .env bleibt. Erreichbar nur
an 127.0.0.1; den Heimnetz-Betrieb gibt es unter Windows noch nicht.

Aufruf in PowerShell im Ordner des Finanzmanagers:
  powershell -ExecutionPolicy Bypass -File .\installer\windows\install.ps1

.PARAMETER Ziel
Ordner fuer die Sicherungen, etwa auf einer externen Platte (E:\Finanzmanager). Vorgabe: der
bisherige Ordner, beim ersten Mal .\sicherungen.

.PARAMETER Uhrzeit
Uhrzeit der taeglichen Sicherung (HH:MM). Vorgabe: die bisherige, sonst 03:30.

.PARAMETER OhneRueckfragen
Nicht fragen, sondern die Angaben und Vorgaben uebernehmen.

.PARAMETER AusQuellcode
Die Images aus dem Quellcode bauen, auch wenn eine bilder.env beiliegt.
#>
param(
    [string]$Ziel = "",
    [string]$Uhrzeit = "",
    [switch]$OhneRueckfragen,
    [switch]$AusQuellcode
)
$ErrorActionPreference = "Stop"
$script:FmOrdner = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($PSScriptRoot, "..", ".."))
Set-Location -LiteralPath $script:FmOrdner
[Environment]::CurrentDirectory = $script:FmOrdner
. ([System.IO.Path]::Combine($PSScriptRoot, "gemeinsam.ps1"))
. ([System.IO.Path]::Combine($PSScriptRoot, "plattform.ps1"))

try {
    Invoke-FmInstallation @PSBoundParameters
} catch {
    if ($_.Exception.Data["FmFehler"]) {
        [Console]::Error.WriteLine($_.Exception.Message)
    } else {
        [Console]::Error.WriteLine(($_ | Out-String))
    }
    exit 1
}
