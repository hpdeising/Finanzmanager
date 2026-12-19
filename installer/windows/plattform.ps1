# SPDX-License-Identifier: AGPL-3.0-or-later
# Was nur Windows betrifft, fuer install.ps1 und update.ps1 (Fachkonzept Kap. 11.2, README
# "Installieren unter Windows"). Den Rest erledigt installer/windows/gemeinsam.ps1, der
# gemeinsame Teil, den die CI zusaetzlich mit pwsh unter Linux gegen den echten Testbetrieb
# prueft; dort ersetzt eine Attrappe diese Datei (backend/tests/installer/windows).
#
# Erwartet von hier:
#   $FmEmpfehlung                 Satz zur empfohlenen Systemverschluesselung
#   Test-FmVoraussetzung          prueft System und Docker; gibt den Ordner der Docker-Daten zurueck
#   Get-FmVerschluesselung PFAD   0: verschluesselt, 1: nicht, 2: nicht feststellbar
#   Set-FmNurBenutzer PFAD        Datei oder Ordner nur fuer den angemeldeten Benutzer
#   Show-FmSchlusshinweis         Hinweise nach dem Start, etwa zum Autostart von Docker Desktop
#   Get-FmTar                     tar zum Auspacken des Update-Archivs
#
# Docker Desktop wird nur geprueft, nie installiert (wie unter Linux und macOS). Nur ASCII: Windows
# PowerShell 5.1 liest Skripte ohne BOM in der Codepage des Systems.

$FmDownloadDockerDesktop = "https://docs.docker.com/desktop/setup/install/windows-install/"
$FmAnleitungWsl = "https://learn.microsoft.com/windows/wsl/install"
$FmAnleitungVirtualisierung = "https://support.microsoft.com/windows/enable-virtualization-on-windows-c5578302-6e43-4b4b-a449-8ced115f58e1"
$script:FmEmpfehlung = ("Empfohlen ist BitLocker (unter Windows Home: Geraeteverschluesselung): " +
    "Einstellungen > Datenschutz und Sicherheit > Geraeteverschluesselung bzw. Systemsteuerung > BitLocker.")

function Test-FmWindows {
    # Windows PowerShell 5.1 kennt $IsWindows nicht; sie laeuft nur unter Windows.
    ($PSVersionTable.PSEdition -eq "Desktop") -or ((Test-Path variable:IsWindows) -and $IsWindows)
}

# Docker Desktop legt docker.exe unter Programme ab; nach der Installation steht der Ordner erst
# in einer neuen Sitzung im PATH.
function Find-FmDocker {
    if (Get-Command docker -ErrorAction SilentlyContinue) { return $true }
    $programme = $env:ProgramFiles
    if (-not $programme) { return $false }
    $ort = [System.IO.Path]::Combine($programme, "Docker", "Docker", "resources", "bin")
    if (Test-Path -PathType Leaf ([System.IO.Path]::Combine($ort, "docker.exe"))) {
        $env:PATH = "$env:PATH;$ort"
        return $true
    }
    $false
}

# tar von Windows (ab Windows 10 1803 in System32). Ein tar von Git fuer Windows, das vorher im
# PATH stehen kann, hielte "C:" in einem Pfad fuer einen fremden Rechner.
function Get-FmTar {
    $tar = [System.IO.Path]::Combine([Environment]::GetFolderPath("System"), "tar.exe")
    if (-not (Test-Path -LiteralPath $tar -PathType Leaf)) {
        Stop-Fm "tar.exe fehlt in $([Environment]::GetFolderPath('System')). Es gehoert ab Windows 10 (1803) zum System."
    }
    $tar
}

# Ob WSL eingerichtet ist: wsl --status endet sonst mit einem Fehler.
function Test-FmWsl {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $false }
    $status = Invoke-FmNativ { wsl.exe --status 2>&1 | Out-Null; $LASTEXITCODE }
    $status -eq 0
}

# Warum antwortet Docker nicht? Virtualisierung und WSL2 sind die haeufigsten Gruende unter
# Windows (Fachkonzept 11.2: "bei fehlender Virtualisierung folgt eine Anleitung"). Beide
# Abfragen gehen ohne Administratorrechte.
function Get-FmDockerGrund {
    $hypervisor = $null
    $firmware = $null
    try {
        $hypervisor = (Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop).HypervisorPresent
        $firmware = @(Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop)[0].VirtualizationFirmwareEnabled
    } catch {
        $hypervisor = $null
    }
    if (($hypervisor -eq $false) -and ($firmware -eq $false)) {
        return @(
            "Die Virtualisierung ist im BIOS/UEFI des Rechners ausgeschaltet; ohne sie laeuft Docker Desktop nicht.",
            "Anleitung zum Einschalten: $FmAnleitungVirtualisierung",
            "Danach den Rechner neu starten, Docker Desktop starten und install.ps1 erneut aufrufen."
        )
    }
    if (-not (Test-FmWsl)) {
        return @(
            "WSL2 fehlt oder ist nicht eingerichtet; Docker Desktop braucht es.",
            "In PowerShell als Administrator: wsl --install   Anleitung: $FmAnleitungWsl",
            "Danach den Rechner neu starten, Docker Desktop starten und install.ps1 erneut aufrufen."
        )
    }
    @(
        "Docker antwortet nicht. Bitte Docker Desktop starten und warten, bis es bereit ist.",
        "Danach install.ps1 erneut aufrufen."
    )
}

# Mindestfassungen fuer start_interval in den Gesundheitspruefungen (docker-compose.yml). Aeltere
# Fassungen von Docker Compose weisen den Schluessel ab oder uebergehen ihn, dann dauert jeder
# Start eine Minute laenger; neuere brechen mit einer Docker Engine vor 25 ab.
$FmMindestEngine = [version]"25.0"
$FmMindestCompose = [version]"2.24"

# Hauptnummer und Nebennummer einer Fassung wie "v2.24.6" oder "2.31.0-desktop.2"; $null, wenn
# keine Fassung zu erkennen ist.
function ConvertTo-FmFassung {
    param([string]$Text)
    if ("$Text" -match '(\d+)\.(\d+)') { return [version]"$($Matches[1]).$($Matches[2])" }
    return $null
}

function Test-FmDockerFassung {
    $antwort = Invoke-FmNativ {
        $engine = docker version --format "{{.Server.Version}}" 2>$null
        $compose = docker compose version --short 2>$null
        @{ Engine = "$(@($engine)[0])".Trim(); Compose = "$(@($compose)[0])".Trim() }
    }
    $engine = ConvertTo-FmFassung $antwort.Engine
    $compose = ConvertTo-FmFassung $antwort.Compose
    $noetig = "Noetig sind Docker Engine $($FmMindestEngine.Major) und Docker Compose $FmMindestCompose oder neuer."
    if (-not $engine -or -not $compose) {
        Write-Host "   HINWEIS: Die Fassung von Docker liess sich nicht feststellen. $noetig"
        return
    }
    if ($engine -lt $FmMindestEngine -or $compose -lt $FmMindestCompose) {
        Stop-Fm ("Docker ist zu alt: Docker Engine $($antwort.Engine), Docker Compose $($antwort.Compose). " +
            "$noetig Bitte Docker Desktop auf die aktuelle Fassung aktualisieren.") "Danach install.ps1 erneut aufrufen."
    }
}

function Test-FmVoraussetzung {
    if (-not (Test-FmWindows)) {
        Stop-Fm "install.ps1 ist fuer Windows. Fuer Linux und macOS: README."
    }
    if (-not (Find-FmDocker)) {
        [Console]::Error.WriteLine("Docker Desktop fehlt. Der Finanzmanager laeuft unter Windows in Docker Desktop mit WSL2:")
        [Console]::Error.WriteLine("  $FmDownloadDockerDesktop")
        if (-not $script:FmOhneRueckfragen -and -not [Console]::IsInputRedirected) {
            $wahl = Read-Host "Downloadseite oeffnen? j oder Eingabetaste fuer nein"
            if ($wahl -match '^[jJ]') {
                try { Start-Process $FmDownloadDockerDesktop } catch { Write-Verbose "Browser nicht gestartet" }
            }
        }
        Stop-Fm "Nach der Installation Docker Desktop einmal starten, dann install.ps1 erneut aufrufen."
    }
    $compose = Invoke-FmNativ { docker compose version 2>&1 | Out-Null; $LASTEXITCODE }
    if ($compose -ne 0) {
        Stop-Fm ("Docker Compose fehlt. Docker Desktop bringt es mit; bitte Docker Desktop auf die " +
            "aktuelle Fassung aktualisieren.") "Danach install.ps1 erneut aufrufen."
    }
    $info = Invoke-FmNativ {
        $zeilen = docker info --format "{{.OperatingSystem}}|{{.OSType}}|{{.KernelVersion}}" 2>$null
        @{ Zeilen = $zeilen; Status = $LASTEXITCODE }
    }
    if ($info.Status -ne 0) {
        Stop-Fm (Get-FmDockerGrund)
    }
    Test-FmDockerFassung
    $teile = "$(@($info.Zeilen)[0])".Split("|")
    $system = $teile[0]
    $art = if ($teile.Count -gt 1) { $teile[1] } else { "" }
    $kern = if ($teile.Count -gt 2) { $teile[2] } else { "" }
    if ($art -eq "windows") {
        Stop-Fm ("Docker Desktop laeuft mit Windows-Containern. Der Finanzmanager braucht Linux-Container: " +
            "Rechtsklick auf das Docker-Symbol in der Taskleiste > 'Switch to Linux containers'.") `
            "Danach install.ps1 erneut aufrufen."
    }
    $daten = $null
    if ($kern -match "WSL2") {
        # Docker Desktop mit WSL2 haelt Images, Container und Datenbank in einer virtuellen Platte
        # unter %LOCALAPPDATA%\Docker\wsl, solange sie in den Einstellungen nicht verlegt ist.
        $daten = [System.IO.Path]::Combine($env:LOCALAPPDATA, "Docker", "wsl")
    } else {
        Write-Host "   HINWEIS: Docker Desktop laeuft nicht mit WSL2 ($kern). Empfohlen ist WSL2:"
        Write-Host "   Docker Desktop > Einstellungen > General > 'Use the WSL 2 based engine'."
        $daten = [System.IO.Path]::Combine($env:ProgramData, "DockerDesktop")
    }
    if (-not $daten -or -not (Test-Path $daten)) { $daten = $env:LOCALAPPDATA }
    $name = if ($system) { $system } else { "unbekannt" }
    Write-Host "   Docker ($name) und Compose sind da."
    $daten
}

# BitLocker (unter Windows Home "Geraeteverschluesselung", ebenfalls BitLocker) je Laufwerk.
# Get-BitLockerVolume braucht meist Administratorrechte; ohne sie liest das Skript die Angabe,
# die auch der Explorer zeigt (Eigenschaft System.Volume.BitLockerProtection: 1 an, 2 aus).
# Alles andere, auch Laufwerke im Netz, gilt als nicht feststellbar.
function Get-FmVerschluesselung {
    param([string]$Pfad)
    try {
        $voll = [System.IO.Path]::GetFullPath($Pfad)
    } catch {
        return 2
    }
    $wurzel = [System.IO.Path]::GetPathRoot($voll)
    if ($wurzel -notmatch '^[A-Za-z]:\\?$') { return 2 }
    $laufwerk = $wurzel.Substring(0, 2)
    try {
        $volume = Get-BitLockerVolume -MountPoint $laufwerk -ErrorAction Stop
        switch ("$($volume.ProtectionStatus)") {
            "On" { return 0 }
            "Off" { return 1 }
            default { return 2 }
        }
    } catch {
        Write-Verbose "Get-BitLockerVolume nicht verfuegbar; weiter ueber den Explorer"
    }
    try {
        $shell = New-Object -ComObject Shell.Application
        $wert = $shell.NameSpace("$laufwerk\").Self.ExtendedProperty("System.Volume.BitLockerProtection")
        switch ("$wert") {
            "1" { return 0 }
            "2" { return 1 }
            default { return 2 }
        }
    } catch {
        return 2
    }
}

# Nur der angemeldete Benutzer darf lesen und schreiben, ohne geerbte Rechte (Gegenstueck zu
# umask 077 unter Linux). Ein Ordner gibt die Rechte an seinen Inhalt weiter.
function Set-FmNurBenutzer {
    param([string]$Pfad)
    $benutzer = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $ordner = Test-Path -PathType Container $Pfad
    if ($ordner) {
        $acl = New-Object System.Security.AccessControl.DirectorySecurity
        $vererbung = [System.Security.AccessControl.InheritanceFlags]"ContainerInherit, ObjectInherit"
    } else {
        $acl = New-Object System.Security.AccessControl.FileSecurity
        $vererbung = [System.Security.AccessControl.InheritanceFlags]::None
    }
    $acl.SetAccessRuleProtection($true, $false)
    $regel = New-Object System.Security.AccessControl.FileSystemAccessRule($benutzer,
        [System.Security.AccessControl.FileSystemRights]::FullControl, $vererbung,
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Allow)
    $acl.AddAccessRule($regel)
    Set-Acl -LiteralPath $Pfad -AclObject $acl
}

function Show-FmSchlusshinweis {
    Write-Host "Die taegliche Sicherung laeuft nur, solange Docker Desktop laeuft; eine verpasste"
    Write-Host "Sicherung holt der Finanzmanager nach, sobald Docker Desktop wieder laeuft. Damit es"
    Write-Host "mit der Anmeldung startet: Docker Desktop > Einstellungen > General >"
    Write-Host "'Start Docker Desktop when you sign in to your computer' einschalten."
}
