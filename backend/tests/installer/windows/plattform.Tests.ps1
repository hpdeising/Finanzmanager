# SPDX-License-Identifier: AGPL-3.0-or-later
# Pester-Tests fuer die Windows-Plattformschicht (installer/windows/plattform.ps1; Fachkonzept
# Kap. 11.1, 11.2): Docker Desktop mit WSL2 pruefen und Anleitungen nennen, BitLocker pruefen,
# Rechte nur fuer den Benutzer. Nur unter Windows (CI-Job auf windows-latest, Windows PowerShell
# 5.1 und PowerShell 7). Docker ist eine Attrappe (docker-attrappe.ps1); Virtualisierung, WSL
# und BitLocker sind je Fall nachgebildet, zusaetzlich laeuft die BitLocker-Pruefung des Runners
# echt. Am Ende laeuft install.ps1 mit der echten plattform.ps1 und Docker als Attrappe.

BeforeAll {
    $script:Repo = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($PSScriptRoot, "..", "..", "..", ".."))
    $script:Windows = [System.IO.Path]::Combine($Repo, "installer", "windows")
    . ([System.IO.Path]::Combine($Windows, "gemeinsam.ps1"))
    . ([System.IO.Path]::Combine($Windows, "plattform.ps1"))
    # Ohne das BitLocker-Modul (Windows Server ohne die Funktion) gibt es nichts nachzubilden;
    # dann steht hier eine Funktion, die wie ohne Rechte scheitert.
    if (-not (Get-Command Get-BitLockerVolume -ErrorAction SilentlyContinue)) {
        function global:Get-BitLockerVolume {
            param([string]$MountPoint)
            throw "Zugriff verweigert ($MountPoint)"
        }
    }
    $script:Wsl2 = "Docker Desktop|linux|5.15.167.4-microsoft-standard-WSL2"
}

Describe "Windows-Plattformschicht" {
    BeforeEach {
        $script:AltPfad = $env:PATH
        $script:AltProgramme = $env:ProgramFiles
        $script:AltInfo = $env:ATTRAPPE_INFO
        $script:AltProtokoll = $env:ATTRAPPE_PROTOKOLL
        $script:Bin = Join-Path $TestDrive ([guid]::NewGuid().ToString("n"))
        New-Item -ItemType Directory -Path $Bin | Out-Null
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot "docker-attrappe.ps1") -Destination (Join-Path $Bin "docker.ps1")
        $env:PATH = "$Bin;$env:PATH"
        $env:ATTRAPPE_PROTOKOLL = Join-Path $Bin "protokoll.txt"
        $env:ATTRAPPE_INFO = $Wsl2
        $script:FmOhneRueckfragen = $true
    }

    AfterEach {
        $env:PATH = $AltPfad
        $env:ProgramFiles = $AltProgramme
        $env:ATTRAPPE_INFO = $AltInfo
        $env:ATTRAPPE_PROTOKOLL = $AltProtokoll
        Remove-Item Env:ATTRAPPE_ENGINE, Env:ATTRAPPE_COMPOSE_FASSUNG -ErrorAction SilentlyContinue
    }

    Context "Docker Desktop" {
        It "findet Docker Desktop mit WSL2 und nennt den Ordner der Docker-Daten" {
            $daten = Test-FmVoraussetzung 6>&1 | Select-Object -Last 1
            "$daten" | Should -Not -BeNullOrEmpty
            Test-Path -LiteralPath "$daten" | Should -BeTrue
            Get-Content -LiteralPath $env:ATTRAPPE_PROTOKOLL | Should -Contain "docker compose version"
        }

        It "nennt die Mindestfassung, wenn Docker Engine oder Compose zu alt ist (<engine>, <compose>)" -ForEach @(
            @{ engine = "24.0.6"; compose = "2.31.0-desktop.2" }
            @{ engine = "27.4.0"; compose = "2.23.3-desktop.2" }
        ) {
            $env:ATTRAPPE_ENGINE = $engine
            $env:ATTRAPPE_COMPOSE_FASSUNG = $compose
            { Test-FmVoraussetzung } | Should -Throw ("*Docker ist zu alt: Docker Engine $engine, Docker Compose $compose. " +
                "Noetig sind Docker Engine 25 und Docker Compose 2.24 oder neuer.*")
        }

        It "nimmt Docker Engine 25 und Docker Compose 2.24" {
            $env:ATTRAPPE_ENGINE = "25.0.0"
            $env:ATTRAPPE_COMPOSE_FASSUNG = "v2.24.0"
            $ausgabe = Test-FmVoraussetzung 6>&1 | Out-String
            $ausgabe | Should -Not -Match "zu alt|nicht feststellen"
        }

        It "gibt nur einen Hinweis, wenn sich die Fassung nicht feststellen laesst" {
            $env:ATTRAPPE_ENGINE = "unbekannt"
            $ausgabe = Test-FmVoraussetzung 6>&1 | Out-String
            $ausgabe | Should -Match "Die Fassung von Docker liess sich nicht feststellen"
        }

        It "raet bei Windows-Containern zum Umschalten" {
            $env:ATTRAPPE_INFO = "Docker Desktop|windows|10.0 20348"
            { Test-FmVoraussetzung } | Should -Throw "*Linux-Container*"
        }

        It "weist ohne WSL2 auf WSL2 hin und macht weiter" {
            $env:ATTRAPPE_INFO = "Docker Desktop|linux|6.6.12-linuxkit"
            $ausgabe = Test-FmVoraussetzung 6>&1 | Out-String
            $ausgabe | Should -Match "nicht mit WSL2"
        }

        It "nennt die Downloadseite, wenn Docker Desktop fehlt, und installiert nichts" {
            # Nur ein leerer Ordner: Auf dem Runner liegt ein docker.exe in System32.
            $env:PATH = (New-Item -ItemType Directory -Path (Join-Path $TestDrive ([guid]::NewGuid().ToString("n")))).FullName
            $env:ProgramFiles = Join-Path $TestDrive "leer"
            { Test-FmVoraussetzung } | Should -Throw "*Docker Desktop einmal starten*"
        }

        It "findet docker.exe unter Programme, auch wenn der Ordner nicht im PATH steht" {
            # Nur ein leerer Ordner: Auf dem Runner liegt ein docker.exe in System32.
            $env:PATH = (New-Item -ItemType Directory -Path (Join-Path $TestDrive ([guid]::NewGuid().ToString("n")))).FullName
            $env:ProgramFiles = Join-Path $TestDrive "programme"
            $ort = [System.IO.Path]::Combine($env:ProgramFiles, "Docker", "Docker", "resources", "bin")
            New-Item -ItemType Directory -Path $ort -Force | Out-Null
            Set-Content -LiteralPath (Join-Path $ort "docker.exe") -Value ""
            Find-FmDocker | Should -BeTrue
            $env:PATH | Should -BeLike "*$ort"
        }

        It "nennt die Anleitung zur Virtualisierung, wenn sie ausgeschaltet ist" {
            $env:ATTRAPPE_INFO = "kaputt"
            Mock Get-CimInstance -ParameterFilter { $ClassName -eq "Win32_ComputerSystem" } {
                [pscustomobject]@{ HypervisorPresent = $false }
            }
            Mock Get-CimInstance -ParameterFilter { $ClassName -eq "Win32_Processor" } {
                [pscustomobject]@{ VirtualizationFirmwareEnabled = $false }
            }
            { Test-FmVoraussetzung } | Should -Throw "*Virtualisierung ist im BIOS/UEFI*$FmAnleitungVirtualisierung*"
        }

        It "nennt wsl --install, wenn WSL2 fehlt" {
            $env:ATTRAPPE_INFO = "kaputt"
            Mock Get-CimInstance { [pscustomobject]@{ HypervisorPresent = $true; VirtualizationFirmwareEnabled = $true } }
            Mock Test-FmWsl { $false }
            { Test-FmVoraussetzung } | Should -Throw "*wsl --install*"
        }

        It "bittet sonst, Docker Desktop zu starten" {
            $env:ATTRAPPE_INFO = "kaputt"
            Mock Get-CimInstance { [pscustomobject]@{ HypervisorPresent = $true; VirtualizationFirmwareEnabled = $true } }
            Mock Test-FmWsl { $true }
            { Test-FmVoraussetzung } | Should -Throw "*Bitte Docker Desktop starten*"
        }
    }

    Context "tar" {
        It "nimmt das tar des Systems, nicht das erste im PATH" {
            Set-Content -LiteralPath (Join-Path $Bin "tar.ps1") -Value 'exit 99'
            $tar = Get-FmTar
            $tar | Should -BeLike "*\System32\tar.exe"
            & $tar --version | Out-Null
            $LASTEXITCODE | Should -Be 0
        }
    }

    Context "BitLocker" {
        It "BitLocker <Status> -> <Erwartet>" -ForEach @(
            @{ Status = "On"; Erwartet = 0 }
            @{ Status = "Off"; Erwartet = 1 }
            @{ Status = "Unknown"; Erwartet = 2 }
        ) {
            Mock Get-BitLockerVolume { [pscustomobject]@{ ProtectionStatus = $Status } }
            Get-FmVerschluesselung $env:SystemRoot | Should -Be $Erwartet
            Should -Invoke Get-BitLockerVolume -ParameterFilter { $MountPoint -eq $env:SystemDrive }
        }

        It "liest ohne Rechte die Angabe des Explorers" {
            Mock Get-BitLockerVolume { throw "Zugriff verweigert" }
            Get-FmVerschluesselung $env:SystemRoot | Should -BeIn @(0, 1, 2)
        }

        It "nennt Laufwerke im Netz nicht feststellbar" {
            Get-FmVerschluesselung "\\nas\freigabe\finanzmanager" | Should -Be 2
        }
    }

    Context "Rechte" {
        It "gibt eine Datei nur dem Benutzer frei, ohne geerbte Rechte" {
            $datei = Join-Path $TestDrive "geheim.env"
            Set-Content -LiteralPath $datei -Value "x"
            Set-FmNurBenutzer $datei
            $acl = Get-Acl -LiteralPath $datei
            $acl.AreAccessRulesProtected | Should -BeTrue
            $regeln = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
            $regeln.Count | Should -Be 1
            $regeln[0].IdentityReference.Value | Should -Be ([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
            $regeln[0].FileSystemRights | Should -Be ([System.Security.AccessControl.FileSystemRights]::FullControl)
            Get-Content -LiteralPath $datei | Should -Be "x"
        }

        It "gibt einen Ordner samt Inhalt nur dem Benutzer frei" {
            $ordner = Join-Path $TestDrive "arbeit"
            New-Item -ItemType Directory -Path $ordner | Out-Null
            Set-FmNurBenutzer $ordner
            Set-Content -LiteralPath (Join-Path $ordner "neu.txt") -Value "x"
            $regeln = @((Get-Acl -LiteralPath (Join-Path $ordner "neu.txt")).GetAccessRules($true, $true,
                    [System.Security.Principal.SecurityIdentifier]))
            $regeln.Count | Should -Be 1
            $regeln[0].IdentityReference.Value | Should -Be ([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
        }
    }

    Context "install.ps1 mit der echten Plattformschicht" {
        It "installiert mit Docker als Attrappe und prueft BitLocker" {
            $ordner = Join-Path $TestDrive "fm"
            $ziel = [System.IO.Path]::Combine($ordner, "installer", "windows")
            New-Item -ItemType Directory -Path $ziel -Force | Out-Null
            foreach ($name in @("gemeinsam.ps1", "plattform.ps1", "install.ps1")) {
                Copy-Item -LiteralPath (Join-Path $Windows $name) -Destination $ziel
            }
            Set-Content -LiteralPath (Join-Path $ordner "docker-compose.yml") -Value "services: {}"
            $powershell = (Get-Process -Id $PID).Path
            # Unter Windows PowerShell 5.1 braeche eine Zeile auf stderr sonst den Test ab.
            $ErrorActionPreference = "Continue"
            $ausgabe = & $powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ziel "install.ps1") `
                -OhneRueckfragen 2>&1 | ForEach-Object { "$_" } | Out-String
            $code = $LASTEXITCODE
            $ausgabe | Write-Host
            $code | Should -Be 0
            $ausgabe | Should -Match "Docker \(Docker Desktop\) und Compose sind da"
            $ausgabe | Should -Match "6\. Systemverschluesselung pruefen"
            $ausgabe | Should -Match "(WARNUNG: Nicht verschluesselt|HINWEIS: Ob diese Ordner|liegen auf verschluesselten Laufwerken)"
            $ausgabe | Should -Match "Start Docker Desktop when you sign in"
            $acl = Get-Acl -LiteralPath (Join-Path $ordner ".env")
            $acl.AreAccessRulesProtected | Should -BeTrue
            @($acl.Access).Count | Should -Be 1
            Get-Content -LiteralPath $env:ATTRAPPE_PROTOKOLL | Should -Contain "docker compose up --build --detach --wait"
        }
    }
}
