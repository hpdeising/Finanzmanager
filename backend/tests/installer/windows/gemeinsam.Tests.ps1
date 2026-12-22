# SPDX-License-Identifier: AGPL-3.0-or-later
# Pester-Tests fuer den gemeinsamen Teil der Windows-Installer (installer/windows/gemeinsam.ps1,
# install.ps1, update.ps1; Fachkonzept Kap. 11.2). Docker und die Plattformschicht sind
# Attrappen (docker-attrappe.ps1, plattform-attrappe.ps1); die Skripte laufen in eigenen
# Prozessen derselben PowerShell wie beim Nutzer. Die Plattformschicht selbst pruefen
# plattform.Tests.ps1 unter Windows, den Ablauf gegen den echten Testbetrieb die CI unter Linux.
# Laeuft unter Windows PowerShell 5.1 und PowerShell 7, unter Windows und Linux.

BeforeAll {
    $script:Repo = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($PSScriptRoot, "..", "..", "..", ".."))
    $script:PowerShell = (Get-Process -Id $PID).Path
    $script:Trenner = [System.IO.Path]::PathSeparator
    # Unter Windows das tar des Systems wie in plattform.ps1, nicht eines von Git im PATH.
    $script:Tar = "tar"
    $systemTar = [System.IO.Path]::Combine([Environment]::GetFolderPath("System"), "tar.exe")
    if ([Environment]::GetFolderPath("System") -and (Test-Path -LiteralPath $systemTar)) { $script:Tar = $systemTar }
    $script:Einmalcode = '^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$'
    $script:Backend = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + ("b" * 64)
    $script:Frontend = "ghcr.io/beispiel/finanzmanager-frontend@sha256:" + ("f" * 64)
    $script:Altes = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + ("a" * 64)

    function Join-Teile {
        param([string[]]$Teile)
        $pfad = $Teile[0]
        foreach ($teil in $Teile[1..($Teile.Count - 1)]) { $pfad = [System.IO.Path]::Combine($pfad, $teil) }
        $pfad
    }

    # Dateien einer Fassung wie im Archiv, mit der Attrappe statt plattform.ps1.
    function Copy-Fassung {
        param([string]$Ziel, [string]$Compose = "services: {}")
        $windows = Join-Teile @($Ziel, "installer", "windows")
        New-Item -ItemType Directory -Path $windows -Force | Out-Null
        foreach ($name in @("gemeinsam.ps1", "install.ps1", "update.ps1")) {
            Copy-Item -LiteralPath (Join-Teile @($Repo, "installer", "windows", $name)) -Destination $windows
        }
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot "plattform-attrappe.ps1") `
            -Destination (Join-Path $windows "plattform.ps1")
        foreach ($name in @("sichern.ps1", "wiederherstellen.ps1")) {
            Copy-Item -LiteralPath (Join-Path $Repo $name) -Destination $Ziel
        }
        Set-Content -LiteralPath (Join-Path $Ziel "docker-compose.yml") -Value $Compose
    }

    function Read-Env {
        param([string]$Name)
        $wert = $null
        foreach ($zeile in [System.IO.File]::ReadAllLines((Join-Path $script:Ordner ".env"))) {
            if ($zeile.StartsWith("$Name=")) { $wert = $zeile.Substring($Name.Length + 1) }
        }
        $wert
    }

    function Get-Protokoll {
        if (Test-Path -LiteralPath $env:ATTRAPPE_PROTOKOLL) {
            @(Get-Content -LiteralPath $env:ATTRAPPE_PROTOKOLL)
        } else {
            @()
        }
    }

    function Invoke-Skript {
        param([string]$Skript, [string[]]$Argumente = @())
        $pfad = Join-Teile @($script:Ordner, "installer", "windows", $Skript)
        # Windows PowerShell 5.1 macht aus jeder Zeile auf stderr eines Programms einen Fehler, der
        # unter Pester (ErrorActionPreference Stop) abbraeche; hier zaehlt nur der Text.
        $ErrorActionPreference = "Continue"
        $ausgabe = & $script:PowerShell -NoProfile -ExecutionPolicy Bypass -File $pfad @Argumente 2>&1 |
            ForEach-Object { "$_" } | Out-String
        [pscustomobject]@{ Code = $LASTEXITCODE; Ausgabe = $ausgabe }
    }

    function Write-Bilder {
        param([string]$Ordner, [string]$Fassung = "v9.9.9", [string]$Backend = $script:Backend)
        Set-Content -LiteralPath (Join-Path $Ordner "bilder.env") -Value @(
            "# Testfassung"
            "FINANZMANAGER_VERSION=$Fassung"
            "FINANZMANAGER_BACKEND_BILD=$Backend"
            "FINANZMANAGER_FRONTEND_BILD=$script:Frontend"
            "FINANZMANAGER_QUELLCODE_URL=https://example.org/finanzmanager/tree/$Fassung"
        )
    }

    $script:Umgebung = @("PATH", "ATTRAPPE_PROTOKOLL", "ATTRAPPE_INFO", "ATTRAPPE_ZIEL", "ATTRAPPE_SICHERN",
        "ATTRAPPE_WIEDERHERSTELLEN", "ATTRAPPE_FASSUNG", "ATTRAPPE_EINRICHTUNG", "ATTRAPPE_UP",
        "ATTRAPPE_EINGERICHTET", "ATTRAPPE_PULL", "FINANZMANAGER_SICHERUNGSZIEL", "FINANZMANAGER_SICHERUNG_UHRZEIT",
        "FINANZMANAGER_EINMALCODE", "FINANZMANAGER_PORT", "COMPOSE_PROFILES",
        "FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD")
}

Describe "Windows-Installer, gemeinsamer Teil" {
    BeforeEach {
        $script:Gesichert = @{}
        foreach ($name in $script:Umgebung) {
            $script:Gesichert[$name] = [Environment]::GetEnvironmentVariable($name)
            if ($name -ne "PATH") { [Environment]::SetEnvironmentVariable($name, $null) }
        }
        $script:Basis = Join-Path $TestDrive ([guid]::NewGuid().ToString("n"))
        $script:Ordner = Join-Path $script:Basis "fm"
        $bin = Join-Path $script:Basis "bin"
        New-Item -ItemType Directory -Path $script:Ordner, $bin | Out-Null
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot "docker-attrappe.ps1") -Destination (Join-Path $bin "docker.ps1")
        $env:PATH = "$bin$Trenner$env:PATH"
        $env:ATTRAPPE_PROTOKOLL = Join-Path $script:Basis "protokoll.txt"
        Copy-Fassung $script:Ordner
    }

    AfterEach {
        foreach ($name in $script:Umgebung) { [Environment]::SetEnvironmentVariable($name, $script:Gesichert[$name]) }
    }

    Describe "Hilfen in gemeinsam.ps1" {
        BeforeEach {
            . (Join-Teile @($Repo, "installer", "windows", "gemeinsam.ps1"))
            $script:FmOrdner = $script:Ordner
        }

        It "Set-FmEnvWert ersetzt die erste Zeile, streicht weitere und haengt neue an" {
            [System.IO.File]::WriteAllText((Join-Path $Ordner ".env"), "# Kopf`r`nA=1`r`nB=2`r`nA=3`r`n")
            Set-FmEnvWert "A" "neu"
            Set-FmEnvWert "C" "x"
            $bytes = [System.IO.File]::ReadAllBytes((Join-Path $Ordner ".env"))
            [System.Text.Encoding]::ASCII.GetString($bytes) | Should -BeExactly "# Kopf`nA=neu`nB=2`nC=x`n"
        }

        It "Get-FmWert nimmt die Umgebung vor der .env, sonst die letzte Zeile" {
            [System.IO.File]::WriteAllText((Join-Path $Ordner ".env"), "FINANZMANAGER_PORT=1`nFINANZMANAGER_PORT=2`n")
            Get-FmWert "FINANZMANAGER_PORT" | Should -Be "2"
            $env:FINANZMANAGER_PORT = "3"
            Get-FmWert "FINANZMANAGER_PORT" | Should -Be "3"
            Get-FmWert "FINANZMANAGER_FEHLT" | Should -Be ""
        }

        It "New-FmEinmalcode: zwoelf Zeichen ohne 0, 1, I und O in drei Gruppen" {
            $codes = 1..50 | ForEach-Object { New-FmEinmalcode }
            $codes | ForEach-Object { $_ | Should -MatchExactly $Einmalcode }
            @($codes | Select-Object -Unique).Count | Should -Be 50
        }

        It "New-FmZufall: 24 Byte als Hex" {
            New-FmZufall | Should -MatchExactly '^[0-9a-f]{48}$'
        }

        It "ConvertTo-FmComposeOrdner: <Eingabe> -> <Erwartet>" -ForEach @(
            @{ Eingabe = "sicherungen"; Erwartet = "./sicherungen" }
            @{ Eingabe = ".\sicherungen"; Erwartet = ".\sicherungen" }
            @{ Eingabe = "E:\Finanzmanager"; Erwartet = "E:\Finanzmanager" }
            @{ Eingabe = "e:/Finanzmanager/Sicherungen"; Erwartet = "e:/Finanzmanager/Sicherungen" }
            @{ Eingabe = "/srv/sicherungen"; Erwartet = "/srv/sicherungen" }
            @{ Eingabe = "Platte mit Leerzeichen"; Erwartet = "./Platte mit Leerzeichen" }
        ) {
            ConvertTo-FmComposeOrdner "Der Ordner" $Eingabe | Should -BeExactly $Erwartet
        }

        It "ConvertTo-FmComposeOrdner lehnt <Eingabe> ab" -ForEach @(
            @{ Eingabe = 'E:\"Finanzen"'; Meldung = "Anfuehrungszeichen" }
            @{ Eingabe = "E:\Fin`$anzen"; Meldung = "Anfuehrungszeichen" }
            @{ Eingabe = "E:\Finanzen#1"; Meldung = "Anfuehrungszeichen" }
            @{ Eingabe = " E:\Finanzen"; Meldung = "Leerzeichen" }
            @{ Eingabe = "E:\Fin`nanzen"; Meldung = "Anfuehrungszeichen" }
            @{ Eingabe = "\\NAS\Freigabe"; Meldung = "im Netz" }
            @{ Eingabe = "//NAS/Freigabe"; Meldung = "im Netz" }
            @{ Eingabe = "E:Finanzen"; Meldung = "nach dem Laufwerk" }
            @{ Eingabe = "E:\a:b"; Meldung = "Doppelpunkt" }
            @{ Eingabe = "ordner:ro"; Meldung = "Doppelpunkt" }
        ) {
            { ConvertTo-FmComposeOrdner "Der Ordner" $Eingabe } | Should -Throw "*$Meldung*"
        }

        It "Set-FmMarkierung legt die Markierung an und laesst eine vorhandene" {
            New-Item -ItemType Directory -Path (Join-Path $Ordner "ziel") | Out-Null
            Set-FmMarkierung "ziel"
            $datei = Join-Teile @($Ordner, "ziel", "finanzmanager-sicherungsziel.txt")
            Get-Content -LiteralPath $datei -TotalCount 1 | Should -Be "Ziel der Sicherungen des Finanzmanagers (README, Sichern)."
            Set-Content -LiteralPath $datei -Value "eigene"
            Set-FmMarkierung "ziel"
            Get-Content -LiteralPath $datei | Should -Be "eigene"
        }

        It "Get-FmJuengsteSicherung zaehlt nur fertige Sicherungen" {
            $ziel = Join-Path $Ordner "ziel"
            New-Item -ItemType Directory -Path $ziel | Out-Null
            Get-FmJuengsteSicherung "ziel" | Should -Be ""
            foreach ($name in @("finanzmanager-20261201T010000Z.sicherung", "finanzmanager-20261203T010000Z.sicherung",
                    ".finanzmanager-20261204T010000Z.sicherung.neu", "finanzmanager-vor-update.txt", "anderes.sicherung")) {
                Set-Content -LiteralPath (Join-Path $ziel $name) -Value "x"
            }
            Get-FmJuengsteSicherung "ziel" | Should -Be "finanzmanager-20261203T010000Z.sicherung"
            Get-FmJuengsteSicherung "fehlt" | Should -Be ""
        }

        Context "Set-FmVorUpdate (wie installer/gemeinsam/vor-update.sh)" {
            BeforeEach {
                $script:Ziel = Join-Path $Ordner "ziel"
                New-Item -ItemType Directory -Path $Ziel | Out-Null
                $script:Sicherungsname = "finanzmanager-20261212T061243Z.sicherung"
                Set-Content -LiteralPath (Join-Path $Ziel $Sicherungsname) -Value "x"
                $script:Datei = Join-Path $Ziel "finanzmanager-vor-update.txt"
            }

            It "kennzeichnet die Sicherung und ersetzt eine aeltere Kennzeichnung" {
                Set-Content -LiteralPath $Datei -Value "finanzmanager-20261101T000000Z.sicherung"
                Set-FmVorUpdate "ziel" $Sicherungsname | Should -BeTrue
                [System.IO.File]::ReadAllText($Datei) | Should -BeExactly "$Sicherungsname`n"
                @(Get-ChildItem -LiteralPath $Ziel -Force -Filter ".finanzmanager-vor-update*").Count | Should -Be 0
            }

            It "lehnt <Fall> ab" -ForEach @(
                @{ Fall = "einen fremden Namen"; Kandidat = "anderes.sicherung" }
                @{ Fall = "einen Pfad"; Kandidat = "../finanzmanager-20261212T061243Z.sicherung" }
                @{ Fall = "eine fehlende Sicherung"; Kandidat = "finanzmanager-20261213T000000Z.sicherung" }
            ) {
                Set-FmVorUpdate "ziel" $Kandidat | Should -BeFalse
                Test-Path -LiteralPath $Datei | Should -BeFalse
            }

            It "laesst ein Verzeichnis an ihrer Stelle unangetastet" {
                New-Item -ItemType Directory -Path $Datei | Out-Null
                Set-FmVorUpdate "ziel" $Sicherungsname | Should -BeFalse
                Test-Path -LiteralPath $Datei -PathType Container | Should -BeTrue
            }
        }

        Context "Read-FmBilder" {
            It "liest eine gueltige bilder.env" {
                Write-Bilder $Ordner
                $bilder = Read-FmBilder (Join-Path $Ordner "bilder.env")
                $bilder.FINANZMANAGER_VERSION | Should -Be "v9.9.9"
                $bilder.FINANZMANAGER_BACKEND_BILD | Should -Be $Backend
            }

            It "lehnt <Fall> ab" -ForEach @(
                @{ Fall = "ein Image ohne Digest"; Zeile = "FINANZMANAGER_BACKEND_BILD=ghcr.io/x/y:latest"; Meldung = "ungueltiges Image" }
                @{ Fall = "ein Image ausserhalb von ghcr.io"; Zeile = "FINANZMANAGER_FRONTEND_BILD=docker.io/x/y@sha256:$('c' * 64)"; Meldung = "ungueltiges Image" }
                @{ Fall = "eine ungueltige Fassung"; Zeile = "FINANZMANAGER_VERSION=9.9"; Meldung = "ungueltige Fassung" }
                @{ Fall = "einen Link ohne https"; Zeile = "FINANZMANAGER_QUELLCODE_URL=http://example.org"; Meldung = "ungueltiger Link" }
                @{ Fall = "eine unbekannte Zeile"; Zeile = "COMPOSE_PROFILES=heimnetz"; Meldung = "unbekannte Zeile" }
            ) {
                Write-Bilder $Ordner
                Add-Content -LiteralPath (Join-Path $Ordner "bilder.env") -Value $Zeile
                { Read-FmBilder (Join-Path $Ordner "bilder.env") } | Should -Throw "*$Meldung*"
            }

            It "lehnt eine unvollstaendige ab" {
                Set-Content -LiteralPath (Join-Path $Ordner "bilder.env") -Value "FINANZMANAGER_VERSION=v9.9.9"
                { Read-FmBilder (Join-Path $Ordner "bilder.env") } | Should -Throw "*unvollstaendig*"
            }
        }
    }

    Describe "install.ps1 (gemeinsamer Teil, Plattform als Attrappe)" {
        It "legt .env, Einmalcode und Markierung an, baut aus dem Quellcode und nennt die Probe" {
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Ausgabe | Write-Host
            $lauf.Code | Should -Be 0
            foreach ($name in @("POSTGRES_PASSWORT", "FINANZMANAGER_OWNER_PASSWORT", "FINANZMANAGER_APP_PASSWORT")) {
                Read-Env $name | Should -MatchExactly '^[0-9a-f]{48}$'
            }
            $code = Read-Env "FINANZMANAGER_EINMALCODE"
            $code | Should -MatchExactly $Einmalcode
            Read-Env "FINANZMANAGER_SICHERUNGSZIEL" | Should -Be "./sicherungen"
            Read-Env "FINANZMANAGER_SICHERUNG_UHRZEIT" | Should -Be "03:30"
            Join-Teile @($Ordner, "sicherungen", "finanzmanager-sicherungsziel.txt") | Should -Exist
            $text = [System.IO.File]::ReadAllText((Join-Path $Ordner ".env"))
            $text | Should -Not -Match "`r"
            [System.IO.File]::ReadAllBytes((Join-Path $Ordner ".env"))[0] | Should -Be ([byte][char]"#")
            $protokoll = Get-Protokoll
            $protokoll | Should -Contain "plattform nur-benutzer $(Join-Path $Ordner '.env')"
            $protokoll | Should -Contain "docker compose up --build --detach --wait"
            $protokoll | Should -Not -Contain "docker compose pull --quiet"
            $lauf.Ausgabe | Should -Match "Der Finanzmanager laeuft: http://127\.0\.0\.1:8080"
            $lauf.Ausgabe | Should -Match "Einmalcode fuer die Einrichtung des Haushalts: $code"
            $lauf.Ausgabe | Should -Match "4\. Erreichbarkeit festlegen"
            $lauf.Ausgabe | Should -Match "HINWEIS: Ob diese Ordner verschluesselt liegen"
            $lauf.Ausgabe | Should -Match "<Installationsverzeichnis> ist dieser Ordner:"
            $lauf.Ausgabe | Should -Match "Sprachmodelle anbinden \(MCP\)"
            $lauf.Ausgabe | Should -Match "7\. Wiederherstellungsprobe"
            $lauf.Ausgabe | Should -Match "wiederherstellen\.ps1 -NurPruefen -NurSchluessel"
        }

        It "behaelt beim naechsten Lauf Passwoerter und Einmalcode und uebernimmt neue Angaben" {
            (Invoke-Skript "install.ps1" @("-OhneRueckfragen")).Code | Should -Be 0
            $vorher = @(Get-Content -LiteralPath (Join-Path $Ordner ".env") | Where-Object { $_ -match "PASSWORT=|EINMALCODE=" })
            $platte = Join-Path $Basis "platte"
            New-Item -ItemType Directory -Path $platte | Out-Null
            $env:FINANZMANAGER_PORT = "8090"
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen", "-Ziel", $platte, "-Uhrzeit", "04:15")
            $lauf.Code | Should -Be 0
            @(Get-Content -LiteralPath (Join-Path $Ordner ".env") | Where-Object { $_ -match "PASSWORT=|EINMALCODE=" }) |
                Should -Be $vorher
            Read-Env "FINANZMANAGER_SICHERUNGSZIEL" | Should -Be $platte
            Read-Env "FINANZMANAGER_SICHERUNG_UHRZEIT" | Should -Be "04:15"
            Join-Path $platte "finanzmanager-sicherungsziel.txt" | Should -Exist
            $lauf.Ausgabe | Should -Match "Die vorhandene \.env bleibt"
            $lauf.Ausgabe | Should -Match "http://127\.0\.0\.1:8090"
        }

        It "uebernimmt einen Einmalcode aus der Umgebung in eine .env ohne Code" {
            Set-Content -LiteralPath (Join-Path $Ordner ".env") -Value "POSTGRES_PASSWORT=alt"
            $env:FINANZMANAGER_EINMALCODE = "ABCD-EFGH-JKLM"
            (Invoke-Skript "install.ps1" @("-OhneRueckfragen")).Code | Should -Be 0
            Read-Env "FINANZMANAGER_EINMALCODE" | Should -Be "ABCD-EFGH-JKLM"
            Read-Env "POSTGRES_PASSWORT" | Should -Be "alt"
        }

        It "zeigt Einmalcode und Einrichtung bei <Fall>: <Gezeigt>" -ForEach @(
            @{ Fall = "eingerichtetem Haushalt"; Antwort = "True"; Gezeigt = $false; Zusatz = $false }
            @{ Fall = "noch nicht eingerichtetem Haushalt"; Antwort = "False"; Gezeigt = $true; Zusatz = $false }
            @{ Fall = "unklarer Antwort"; Antwort = "null"; Gezeigt = $true; Zusatz = $true }
            @{ Fall = "gescheiterter Abfrage"; Antwort = "kaputt"; Gezeigt = $true; Zusatz = $true }
        ) {
            $env:ATTRAPPE_EINGERICHTET = $Antwort
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 0
            $code = Read-Env "FINANZMANAGER_EINMALCODE"
            $code | Should -MatchExactly $Einmalcode
            $lauf.Ausgabe | Should -Match "Der Finanzmanager laeuft: http://127\.0\.0\.1:8080"
            $lauf.Ausgabe.Contains($code) | Should -Be $Gezeigt
            $lauf.Ausgabe.Contains("Einmalcode fuer die Einrichtung") | Should -Be $Gezeigt
            $lauf.Ausgabe.Contains("Dort legst du den Haushalt") | Should -Be $Gezeigt
            $lauf.Ausgabe.Contains("nur fuer die Ersteinrichtung") | Should -Be $Zusatz
        }

        It "laedt die Images aus bilder.env und baut nicht" {
            Write-Bilder $Ordner
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 0
            Read-Env "FINANZMANAGER_VERSION" | Should -Be "v9.9.9"
            Read-Env "FINANZMANAGER_BACKEND_BILD" | Should -Be $Backend
            Read-Env "FINANZMANAGER_FRONTEND_BILD" | Should -Be $Frontend
            $protokoll = Get-Protokoll
            $protokoll | Should -Contain "docker compose pull --quiet"
            $protokoll | Should -Contain "docker compose up --no-build --detach --wait"
            $lauf.Ausgabe | Should -Match "Fassung v9\.9\.9 mit Images von ghcr\.io"
        }

        It "-AusQuellcode baut und leert die Images einer frueheren Fassung" {
            Write-Bilder $Ordner
            (Invoke-Skript "install.ps1" @("-OhneRueckfragen")).Code | Should -Be 0
            (Invoke-Skript "install.ps1" @("-OhneRueckfragen", "-AusQuellcode")).Code | Should -Be 0
            Read-Env "FINANZMANAGER_BACKEND_BILD" | Should -Be ""
            Read-Env "FINANZMANAGER_VERSION" | Should -Be ""
            @(Get-Protokoll | Where-Object { $_ -like "docker compose up*" })[-1] |
                    Should -Be "docker compose up --build --detach --wait"
        }

        It "lehnt eine ungueltige bilder.env ab, bevor es etwas aendert" {
            Write-Bilder $Ordner -Backend "ghcr.io/x/y:latest"
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "bilder.env: ungueltiges Image"
            Join-Path $Ordner ".env" | Should -Not -Exist
            Get-Protokoll | Where-Object { $_ -like "docker compose*" } | Should -BeNullOrEmpty
        }

        It "hoert im Heimnetz-Betrieb auf, ohne etwas zu aendern" {
            Set-Content -LiteralPath (Join-Path $Ordner ".env") -Value @("POSTGRES_PASSWORT=alt", "COMPOSE_PROFILES=heimnetz")
            $vorher = Get-FileHash -LiteralPath (Join-Path $Ordner ".env")
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "Den Heimnetz-Betrieb gibt es unter Windows noch nicht"
            (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash | Should -Be $vorher.Hash
            Join-Path $Ordner "sicherungen" | Should -Not -Exist
            Get-Protokoll | Where-Object { $_ -like "docker compose*" } | Should -BeNullOrEmpty
        }

        It "lehnt <Fall> ab" -ForEach @(
            @{ Fall = "eine falsche Uhrzeit"; Argumente = @("-Uhrzeit", "24:00"); Meldung = "Uhrzeit im Format HH:MM" }
            @{ Fall = "ein Ziel im Netz"; Argumente = @("-Ziel", "\\NAS\Freigabe"); Meldung = "nimmt install.ps1 nicht an" }
        ) {
            $lauf = Invoke-Skript "install.ps1" (@("-OhneRueckfragen") + $Argumente)
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match $Meldung
            Get-Protokoll | Where-Object { $_ -like "docker compose*" } | Should -BeNullOrEmpty
        }

        It "meldet einen gescheiterten Start" {
            $env:ATTRAPPE_UP = "1"
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "Der Start ist gescheitert"
        }

        It "meldet ohne docker-compose.yml, wo das Skript hingehoert" {
            Remove-Item -LiteralPath (Join-Path $Ordner "docker-compose.yml")
            $lauf = Invoke-Skript "install.ps1" @("-OhneRueckfragen")
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "docker-compose.yml fehlt"
        }
    }

    Describe "update.ps1 (gemeinsamer Teil, Plattform als Attrappe)" {
        BeforeEach {
            # Installierte Vorversion v0.0.1 mit Ziel ./sicherungen, Markierung und einer Datei, die
            # nur sie hat.
            Set-Content -LiteralPath (Join-Path $Ordner ".env") -Value @(
                "POSTGRES_PASSWORT=alt"
                "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen"
                "FINANZMANAGER_VERSION=v0.0.1"
                "FINANZMANAGER_BACKEND_BILD=$Altes"
            )
            Set-Content -LiteralPath (Join-Path $Ordner "nur-alt.txt") -Value "alt"
            Set-Content -LiteralPath (Join-Path $Ordner "docker-compose.yml") -Value "# alt"
            $script:Ziel = Join-Path $Ordner "sicherungen"
            New-Item -ItemType Directory -Path $Ziel | Out-Null
            Set-Content -LiteralPath (Join-Path $Ziel "finanzmanager-sicherungsziel.txt") -Value "Markierung"
            Set-Content -LiteralPath (Join-Path $Ziel "finanzmanager-20261201T010000Z.sicherung") -Value "alt"
            $env:ATTRAPPE_ZIEL = $Ziel
            $script:EnvVorher = (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash

            # Archiv der neuen Fassung v9.9.9 wie aus dem Release.
            $quelle = Join-Path $Basis "quelle"
            $fassung = Join-Path $quelle "finanzmanager-v9.9.9"
            Copy-Fassung $fassung "# neu"
            Write-Bilder $fassung
            Set-Content -LiteralPath (Join-Path $fassung "nur-neu.txt") -Value "neu"
            $script:Archiv = Join-Path $Basis "finanzmanager-v9.9.9.tar.gz"
            & $Tar -czf $Archiv -C $quelle "finanzmanager-v9.9.9"
            $hash = (Get-FileHash -LiteralPath $Archiv -Algorithm SHA256).Hash.ToLowerInvariant()
            Set-Content -LiteralPath "$Archiv.sha256" -Value "$hash  finanzmanager-v9.9.9.tar.gz"
        }

        It "aktualisiert, kennzeichnet die Sicherung von vorher und behaelt die .env" {
            $env:ATTRAPPE_FASSUNG = "9.9.9"
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Ausgabe | Write-Host
            $lauf.Code | Should -Be 0
            $lauf.Ausgabe | Should -Match "v0\.0\.1 -> v9\.9\.9"
            $lauf.Ausgabe | Should -Match "Aktualisiert auf v9\.9\.9\. Die Sicherung von vorher: "
            Join-Path $Ordner ".aktualisierung" | Should -Not -Exist
            Join-Path $Ordner "nur-neu.txt" | Should -Exist
            Get-Content -LiteralPath (Join-Path $Ordner "docker-compose.yml") | Should -Be "# neu"
            Read-Env "POSTGRES_PASSWORT" | Should -Be "alt"
            Read-Env "FINANZMANAGER_BACKEND_BILD" | Should -Be $Backend
            Read-Env "FINANZMANAGER_VERSION" | Should -Be "v9.9.9"
            $sicherung = @(Get-ChildItem -LiteralPath $Ziel -Filter "finanzmanager-2*.sicherung" | Sort-Object Name)[-1].Name
            $sicherung | Should -Not -Be "finanzmanager-20261201T010000Z.sicherung"
            Get-Content -LiteralPath (Join-Path $Ziel "finanzmanager-vor-update.txt") | Should -Be $sicherung
            $protokoll = Get-Protokoll
            $anhalten = [array]::IndexOf($protokoll, "docker compose stop frontend backend sicherung")
            $sichern = [array]::IndexOf($protokoll, "docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern")
            $laden = [array]::IndexOf($protokoll, "docker compose pull --quiet")
            $anhalten | Should -BeGreaterOrEqual 0
            $sichern | Should -BeGreaterThan $anhalten
            $laden | Should -BeGreaterThan $sichern
            $protokoll | Should -Contain "docker compose up --no-build --detach --wait"
            $protokoll | Should -Contain "plattform nur-benutzer $(Join-Path $Ordner '.aktualisierung')"
        }

        It "zeigt nach dem Update den Einmalcode nur ohne eingerichteten Haushalt (<Antwort>)" -ForEach @(
            @{ Antwort = "True"; Gezeigt = $false }
            @{ Antwort = "False"; Gezeigt = $true }
        ) {
            $env:ATTRAPPE_FASSUNG = "9.9.9"
            $env:ATTRAPPE_EINGERICHTET = $Antwort
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Code | Should -Be 0
            $lauf.Ausgabe.Contains("Einmalcode fuer die Einrichtung") | Should -Be $Gezeigt
            $lauf.Ausgabe.Contains("Dort legst du den Haushalt") | Should -Be $Gezeigt
        }

        It "kehrt zurueck und spielt die Sicherung zurueck, wenn die neue Fassung schon migriert hat" {
            $env:ATTRAPPE_FASSUNG = "1.0.0"
            $env:ATTRAPPE_EINRICHTUNG = $Backend
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Ausgabe | Write-Host
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "Das Backend meldet die Fassung '1\.0\.0' statt 9\.9\.9"
            $lauf.Ausgabe | Should -Match "Die neue Fassung lief schon an der Datenbank"
            $lauf.Ausgabe | Should -Match "Das Update ist gescheitert; die Vorversion v0\.0\.1 laeuft wieder\."
            Join-Path $Ordner ".aktualisierung" | Should -Not -Exist
            Join-Path $Ordner "nur-neu.txt" | Should -Not -Exist
            Join-Path $Ordner "bilder.env" | Should -Not -Exist
            Join-Path $Ordner "nur-alt.txt" | Should -Exist
            Get-Content -LiteralPath (Join-Path $Ordner "docker-compose.yml") | Should -Be "# alt"
            (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash | Should -Be $EnvVorher
            $protokoll = Get-Protokoll
            $protokoll | Should -Contain "docker compose down"
            @($protokoll | Where-Object { $_ -like "*app.kern.sicherung wiederherstellen /sicherungen/finanzmanager-*" }).Count |
                Should -Be 1
        }

        It "startet die Vorversion ohne Zurueckspielen, wenn die neue nicht migriert hat" {
            $env:ATTRAPPE_FASSUNG = "1.0.0"
            $env:ATTRAPPE_EINRICHTUNG = $Altes
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Not -Match "Die neue Fassung lief schon an der Datenbank"
            $protokoll = Get-Protokoll
            $protokoll | Where-Object { $_ -like "*wiederherstellen*" } | Should -BeNullOrEmpty
            $protokoll[-1] | Should -Be "docker compose up --detach --wait"
            (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash | Should -Be $EnvVorher
        }

        It "aendert nichts bei <Fall>" -ForEach @(
            @{ Fall = "falscher Pruefsumme"; Vorbereitung = { Set-Content -LiteralPath "$Archiv.sha256" -Value ("0" * 64) }; Meldung = "Die Pruefsumme stimmt nicht" }
            @{ Fall = "fehlender Pruefsumme"; Vorbereitung = { Remove-Item -LiteralPath "$Archiv.sha256" }; Meldung = "Die Pruefsumme fehlt" }
            @{ Fall = "fehlender Markierung"; Vorbereitung = { Remove-Item -LiteralPath (Join-Path $Ziel "finanzmanager-sicherungsziel.txt") }; Meldung = "Ziel nicht eingehaengt oder falsch gewaehlt" }
            @{ Fall = "Heimnetz-Betrieb"; Vorbereitung = { Add-Content -LiteralPath (Join-Path $Ordner ".env") -Value "COMPOSE_PROFILES=heimnetz"; $script:EnvVorher = (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash }; Meldung = "Heimnetz-Betrieb gibt es unter Windows noch nicht" }
            @{ Fall = "unvollendetem Update"; Vorbereitung = { New-Item -ItemType Directory -Path (Join-Path $Ordner ".aktualisierung") | Out-Null }; Meldung = "Ein frueheres Update ist nicht abgeschlossen" }
        ) {
            . $Vorbereitung
            $arbeit = Test-Path -LiteralPath (Join-Path $Ordner ".aktualisierung")
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match $Meldung
            Test-Path -LiteralPath (Join-Path $Ordner ".aktualisierung") | Should -Be $arbeit
            Get-Protokoll | Where-Object { $_ -like "docker compose*" } | Should -BeNullOrEmpty
            (Get-FileHash -LiteralPath (Join-Path $Ordner ".env")).Hash | Should -Be $EnvVorher
            Join-Path $Ordner "nur-neu.txt" | Should -Not -Exist
        }

        It "laeuft weiter, wenn die Sicherung scheitert" {
            $env:ATTRAPPE_SICHERN = "1"
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "Die Sicherung ist gescheitert; nichts wurde geaendert"
            (Get-Protokoll)[-1] | Should -Be "docker compose up --detach --wait"
            Join-Path $Ordner ".aktualisierung" | Should -Not -Exist
            Join-Path $Ordner "nur-neu.txt" | Should -Not -Exist
        }

        It "lehnt ein Archiv ohne bilder.env ab" {
            $quelle = Join-Path $Basis "ohne"
            $fassung = Join-Path $quelle "finanzmanager-v9.9.9"
            Copy-Fassung $fassung
            & $Tar -czf $Archiv -C $quelle "finanzmanager-v9.9.9"
            $hash = (Get-FileHash -LiteralPath $Archiv -Algorithm SHA256).Hash.ToLowerInvariant()
            Set-Content -LiteralPath "$Archiv.sha256" -Value "$hash  finanzmanager-v9.9.9.tar.gz"
            $lauf = Invoke-Skript "update.ps1" @($Archiv)
            $lauf.Code | Should -Be 1
            $lauf.Ausgabe | Should -Match "keine veroeffentlichte Fassung"
            Join-Path $Ordner ".aktualisierung" | Should -Not -Exist
        }
    }
}
