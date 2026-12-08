# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb unter Windows: eine Sicherung aus .\sicherungen wiederherstellen (Fachkonzept
# 11.1, E-44). Fragt nach dem Passwort oder Wiederherstellungsschluessel aus der Zeit der
# Sicherung, haelt Backend, Oberflaeche und Sicherungsdienst an und schaltet erst nach dem
# Prueflauf um.
# Aufruf: powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 sicherungen\finanzmanager-....sicherung
param([Parameter(Mandatory = $true)][string]$Datei)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$name = Split-Path -Leaf $Datei
if (-not (Test-Path -PathType Leaf (Join-Path sicherungen $name))) {
    Write-Error "Die Sicherung muss in .\sicherungen liegen: $name"
}

docker compose stop frontend backend sicherung
docker compose run --rm werkzeug python -m app.kern.sicherung wiederherstellen "/sicherungen/$name"
$status = $LASTEXITCODE
docker compose up --detach --wait
exit $status
