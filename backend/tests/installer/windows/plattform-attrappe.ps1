# SPDX-License-Identifier: AGPL-3.0-or-later
# Attrappe der Windows-Plattformschicht (installer/windows/plattform.ps1), fuer die CI unter
# Linux und fuer die Pester-Tests des gemeinsamen Teils. Unter Linux laufen install.ps1 und
# update.ps1 damit mit pwsh gegen den echten Testbetrieb: Die CI legt diese Datei an die Stelle
# von plattform.ps1, alles andere bleibt, wie es ausgeliefert wird. Was nur Windows betrifft
# (Docker Desktop, WSL2, BitLocker, Zugriffsrechte), pruefen plattform.Tests.ps1 und der
# Testlauf mit der echten plattform.ps1 im Job auf windows-latest.
#
# Ist ATTRAPPE_PROTOKOLL gesetzt, schreibt die Attrappe ihre Aufrufe dorthin.

$script:FmEmpfehlung = "Attrappe der Plattformschicht: keine Empfehlung."

function Write-FmAttrappe {
    param([string]$Zeile)
    if ($env:ATTRAPPE_PROTOKOLL) { Add-Content -LiteralPath $env:ATTRAPPE_PROTOKOLL -Value $Zeile }
}

function Test-FmVoraussetzung {
    Write-FmAttrappe "plattform voraussetzung"
    $info = Invoke-FmNativ { docker info --format "{{.DockerRootDir}}" 2>$null }
    if ($LASTEXITCODE -ne 0) { Stop-Fm "Docker antwortet nicht (Attrappe der Plattformschicht)." }
    Write-Host "   Docker und Compose sind da (Attrappe der Plattformschicht)."
    "$(@($info)[0])".Trim()
}

function Get-FmVerschluesselung {
    param([string]$Pfad)
    Write-FmAttrappe "plattform verschluesselung $Pfad"
    2
}

function Set-FmNurBenutzer {
    param([string]$Pfad)
    Write-FmAttrappe "plattform nur-benutzer $Pfad"
}

function Show-FmSchlusshinweis {
    Write-Host "Attrappe der Plattformschicht: keine Schlusshinweise."
}

# Unter Windows (Pester im Job auf windows-latest) das tar des Systems wie plattform.ps1.
function Get-FmTar {
    $system = [Environment]::GetFolderPath("System")
    if ($system -and (Test-Path -LiteralPath ([System.IO.Path]::Combine($system, "tar.exe")))) {
        return [System.IO.Path]::Combine($system, "tar.exe")
    }
    "tar"
}
