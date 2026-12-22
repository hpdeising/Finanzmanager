# SPDX-License-Identifier: AGPL-3.0-or-later
# Attrappe fuer docker in den Pester-Tests der Windows-Installer. Die Tests legen sie als
# docker.ps1 in einen Ordner vorn im PATH; PowerShell findet sie dort vor docker.exe, auch in den
# Prozessen, die install.ps1 und update.ps1 starten. Jeder Aufruf kommt nach ATTRAPPE_PROTOKOLL.
#
# Steuerung ueber die Umgebung:
#   ATTRAPPE_INFO          Antwort auf docker info --format ...; "kaputt": Exit-Code 1
#   ATTRAPPE_ZIEL          Ziel der Sicherungen; "sichern" legt dort eine neue Sicherung an
#   ATTRAPPE_SICHERN       Exit-Code von sichern (Vorgabe 0)
#   ATTRAPPE_WIEDERHERSTELLEN  Exit-Code von wiederherstellen (Vorgabe 0)
#   ATTRAPPE_FASSUNG       Fassung, die das Backend meldet
#   ATTRAPPE_EINGERICHTET  Antwort auf /api/sitzung (Vorgabe False); "kaputt": Exit-Code 1
#   ATTRAPPE_EINRICHTUNG   Image des Dienstes einrichtung (docker inspect)
#   ATTRAPPE_UP            Exit-Code von compose up (Vorgabe 0)
#   ATTRAPPE_PULL          Exit-Code von compose pull (Vorgabe 0)
#   ATTRAPPE_ENGINE        Antwort auf docker version --format ... (Vorgabe 27.4.0)
#   ATTRAPPE_COMPOSE_FASSUNG  Antwort auf docker compose version --short (Vorgabe 2.31.0-desktop.2)
$text = $args -join " "
Add-Content -LiteralPath $env:ATTRAPPE_PROTOKOLL -Value "docker $text"

function Get-Vorgabe {
    param([string]$Wert, [int]$Vorgabe)
    if ($Wert) { [int]$Wert } else { $Vorgabe }
}

switch -Wildcard ($text) {
    "compose version --short*" {
        if ($env:ATTRAPPE_COMPOSE_FASSUNG) { Write-Output $env:ATTRAPPE_COMPOSE_FASSUNG } else { Write-Output "2.31.0-desktop.2" }
        exit 0
    }
    "compose version*" { exit 0 }
    "version --format*" {
        if ($env:ATTRAPPE_ENGINE) { Write-Output $env:ATTRAPPE_ENGINE } else { Write-Output "27.4.0" }
        exit 0
    }
    "info --format*" {
        if ($env:ATTRAPPE_INFO -eq "kaputt") { exit 1 }
        if ($env:ATTRAPPE_INFO) { Write-Output $env:ATTRAPPE_INFO } else { Write-Output "/var/lib/docker" }
        exit 0
    }
    "*app.kern.sicherung sichern*" {
        $status = Get-Vorgabe $env:ATTRAPPE_SICHERN 0
        if ($status -eq 0) {
            $vorhanden = @(Get-ChildItem -LiteralPath $env:ATTRAPPE_ZIEL -Filter "finanzmanager-*.sicherung").Count
            $zeit = [DateTime]::UtcNow.AddSeconds($vorhanden + 1)
            $name = "finanzmanager-{0:yyyyMMdd}T{0:HHmmss}Z.sicherung" -f $zeit
            Set-Content -LiteralPath ([System.IO.Path]::Combine($env:ATTRAPPE_ZIEL, $name)) -Value "Attrappe"
        }
        exit $status
    }
    "*app.kern.sicherung wiederherstellen*" { exit (Get-Vorgabe $env:ATTRAPPE_WIEDERHERSTELLEN 0) }
    "compose exec -T backend python*/api/sitzung*" {
        if ($env:ATTRAPPE_EINGERICHTET -eq "kaputt") { exit 1 }
        if ($env:ATTRAPPE_EINGERICHTET) { Write-Output $env:ATTRAPPE_EINGERICHTET } else { Write-Output "False" }
        exit 0
    }
    "compose exec -T backend python*" { Write-Output $env:ATTRAPPE_FASSUNG; exit 0 }
    "compose exec -T frontend*" { exit 0 }
    "compose ps --all --quiet einrichtung*" { Write-Output "einrichtung-1"; exit 0 }
    "inspect --format*" { Write-Output $env:ATTRAPPE_EINRICHTUNG; exit 0 }
    "compose up*" { exit (Get-Vorgabe $env:ATTRAPPE_UP 0) }
    "compose pull*" { exit (Get-Vorgabe $env:ATTRAPPE_PULL 0) }
    default { exit 0 }
}
