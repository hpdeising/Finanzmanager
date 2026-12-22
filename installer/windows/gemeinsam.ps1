# SPDX-License-Identifier: AGPL-3.0-or-later
# Gemeinsamer Teil von install.ps1 und update.ps1 unter Windows (Fachkonzept Kap. 11.2, README
# "Installieren unter Windows"). Gegenstueck zu installer/gemeinsam/installieren.sh und
# aktualisieren.sh; wird eingebunden, nicht selbst gestartet. Was nur Windows betrifft (Docker
# Desktop, WSL2, BitLocker, Rechte), steht in installer/windows/plattform.ps1; die CI prueft
# diesen Teil zusaetzlich mit pwsh unter Linux gegen den echten Testbetrieb und ersetzt dort nur
# plattform.ps1 durch eine Attrappe.
#
# Das einbindende Skript setzt vorher $script:FmOrdner (Installationsordner, absolut) und bindet
# plattform.ps1 ein. Fehler meldet Stop-Fm als Ausnahme; install.ps1 und update.ps1 geben sie
# aus und enden mit Exit-Code 1.
#
# Nur ASCII: Windows PowerShell 5.1 liest Skripte ohne BOM in der Codepage des Systems. Laeuft
# unter Windows PowerShell 5.1 und PowerShell 7.
#
# Kein Heimnetz-Betrieb unter Windows (E-49): Nennt die Umgebung oder die .env das Profil
# heimnetz, hoeren beide Skripte auf, bevor sie etwas aendern.

$script:FmMarkierung = "finanzmanager-sicherungsziel.txt"
$script:FmVorUpdate = "finanzmanager-vor-update.txt"
$script:FmOhneRueckfragen = $false

# --- Hilfen ------------------------------------------------------------------------------------

# Bricht mit einer oder mehreren Zeilen ab. Die Ausnahme traegt die Markierung FmFehler, damit
# die Skripte sie ohne Stapel ausgeben.
function Stop-Fm {
    param([Parameter(Position = 0, ValueFromRemainingArguments = $true)]$Zeilen)
    $text = @($Zeilen | ForEach-Object { $_ }) -join [Environment]::NewLine
    $fehler = New-Object System.Exception($text)
    $fehler.Data["FmFehler"] = $true
    throw $fehler
}

# Fuehrt einen Block mit externen Befehlen aus, deren Fehlerausgabe umgeleitet wird. Windows
# PowerShell 5.1 macht sonst mit ErrorActionPreference Stop aus der ersten Zeile auf stderr
# einen Abbruch.
function Invoke-FmNativ {
    param([scriptblock]$Befehl)
    $alt = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Befehl
    } finally {
        $ErrorActionPreference = $alt
    }
}

# Pfad im Installationsordner; .NET kennt den Ort von Set-Location nicht.
function Get-FmPfad {
    param([string]$Pfad)
    [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($script:FmOrdner, $Pfad))
}

# Ein anderes Skript des Finanzmanagers in einem eigenen Prozess derselben PowerShell, damit
# dessen exit und Fehler dieses Skript nicht beenden. Gibt den Exit-Code zurueck. Start-Process
# statt &: Der Prozess erbt Tastatur und Bildschirm unmittelbar; die Abfrage des
# Wiederherstellungsschluessels ohne Echo braucht ein Terminal, keine Pipeline. Argumente mit
# Leerzeichen setzt Start-Process nicht selbst in Anfuehrungszeichen.
function Invoke-FmSkript {
    param([string]$Skript, [string[]]$Argumente = @())
    $powershell = (Get-Process -Id $PID).Path
    $liste = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Get-FmPfad $Skript)) + $Argumente |
        ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }
    $prozess = Start-Process -FilePath $powershell -ArgumentList $liste -NoNewWindow -Wait -PassThru `
        -WorkingDirectory $script:FmOrdner
    $prozess.ExitCode
}

# --- .env --------------------------------------------------------------------------------------

# Wert aus der .env; die letzte Zeile gilt wie bei Compose. Leer, wenn es keinen gibt.
function Get-FmEnvWert {
    param([string]$Name)
    $pfad = Get-FmPfad ".env"
    $wert = ""
    if (Test-Path -LiteralPath $pfad -PathType Leaf) {
        foreach ($zeile in [System.IO.File]::ReadAllLines($pfad)) {
            if ($zeile.StartsWith("$Name=")) { $wert = $zeile.Substring($Name.Length + 1) }
        }
    }
    $wert
}

# Wert wie in docker-compose.yml: aus der Umgebung, sonst aus der .env.
function Get-FmWert {
    param([string]$Name)
    $wert = [Environment]::GetEnvironmentVariable($Name)
    if ($wert) { return $wert }
    Get-FmEnvWert $Name
}

# Schreibt die .env in UTF-8 ohne BOM mit LF wie die Skripte unter Linux und macOS. Eine
# vorhandene Datei behaelt ihre Rechte.
function Write-FmEnv {
    param([string[]]$Zeilen)
    $text = ($Zeilen -join "`n") + "`n"
    [System.IO.File]::WriteAllText((Get-FmPfad ".env"), $text, (New-Object System.Text.UTF8Encoding($false)))
}

# Setzt NAME=WERT: ersetzt die erste Zeile mit dem Namen, streicht weitere und haengt die Zeile
# an, wenn es keine gibt.
function Set-FmEnvWert {
    param([string]$Name, [string]$Wert)
    $zeilen = New-Object System.Collections.Generic.List[string]
    $gesetzt = $false
    foreach ($zeile in [System.IO.File]::ReadAllLines((Get-FmPfad ".env"))) {
        if ($zeile.StartsWith("$Name=")) {
            if (-not $gesetzt) { $zeilen.Add("$Name=$Wert") }
            $gesetzt = $true
        } else {
            $zeilen.Add($zeile)
        }
    }
    if (-not $gesetzt) { $zeilen.Add("$Name=$Wert") }
    Write-FmEnv $zeilen.ToArray()
}

# --- Geheimnisse -------------------------------------------------------------------------------

function New-FmZufall {
    $bytes = New-Object byte[] 24
    $quelle = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $quelle.GetBytes($bytes) } finally { $quelle.Dispose() }
    ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

# Einmalcode fuer die Einrichtung des Haushalts (Fachkonzept 11.2, E-50): zwoelf Zeichen aus 32
# ohne 0, 1, I und O (60 Bit), in drei Gruppen zu vier. 256 ist ein Vielfaches von 32, also ist
# kein Zeichen haeufiger als ein anderes. Wie installer/gemeinsam/einmalcode.sh.
function New-FmEinmalcode {
    $zeichen = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    $bytes = New-Object byte[] 12
    $quelle = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $quelle.GetBytes($bytes) } finally { $quelle.Dispose() }
    $roh = -join ($bytes | ForEach-Object { $zeichen[$_ % 32] })
    "{0}-{1}-{2}" -f $roh.Substring(0, 4), $roh.Substring(4, 4), $roh.Substring(8, 4)
}

# --- Ziel der Sicherungen (Fachkonzept 11.1) ---------------------------------------------------

# Compose liest den Ordner aus der .env und haengt ihn als "ORDNER:/sicherungen" ein. Zeichen,
# die das zerlegen oder in der .env anders gelesen wuerden, lehnt das Skript ab; ein Doppelpunkt
# nur nach dem Laufwerksbuchstaben. Ohne . am Anfang hielte Compose einen relativen Ordner fuer
# ein Docker-Volume. Pfade im Netz (\\NAS\Freigabe) nimmt das Skript nicht an: Ob Docker Desktop
# sie einbindet, ist nicht geprueft.
function ConvertTo-FmComposeOrdner {
    param([string]$Beschreibung, [string]$Ordner)
    if ($Ordner -match "[`"'`$#`r`n]" -or $Ordner -match '^\s|\s$') {
        Stop-Fm ("$Beschreibung darf keine Anfuehrungszeichen, kein `$ oder # und keine Leerzeichen " +
            "am Anfang oder Ende enthalten: $Ordner")
    }
    if ($Ordner -match '^(\\\\|//)') {
        Stop-Fm ("$Beschreibung im Netz ($Ordner) nimmt install.ps1 nicht an. Bitte einen Ordner auf " +
            "einem Laufwerk dieses Rechners waehlen, etwa auf einer externen Platte (E:\Finanzmanager).")
    }
    $rest = $Ordner
    if ($Ordner -match '^[A-Za-z]:') {
        if ($Ordner -notmatch '^[A-Za-z]:[\\/]') {
            Stop-Fm "$Beschreibung braucht nach dem Laufwerk einen \, etwa E:\Finanzmanager: $Ordner"
        }
        $rest = $Ordner.Substring(2)
    }
    if ($rest.Contains(":")) {
        Stop-Fm "$Beschreibung darf einen Doppelpunkt nur nach dem Laufwerksbuchstaben enthalten: $Ordner"
    }
    if ($Ordner -eq "~") { return $HOME }
    if ($Ordner -match '^~[\\/]') { return [System.IO.Path]::Combine($HOME, $Ordner.Substring(2)) }
    if ($Ordner -match '^([A-Za-z]:)?[\\/]' -or $Ordner.StartsWith(".")) { return $Ordner }
    "./$Ordner"
}

# Ein Laufwerk, das gerade nicht verbunden ist (externe Platte): Dann gaebe es das Ziel nicht.
function Test-FmLaufwerk {
    param([string]$Ziel)
    $wurzel = [System.IO.Path]::GetPathRoot((Get-FmPfad $Ziel))
    if ($wurzel -and -not (Test-Path -LiteralPath $wurzel)) {
        Stop-Fm "Unter $wurzel ist kein Laufwerk verbunden: $Ziel" `
            "Schliess die Platte an und starte install.ps1 erneut."
    }
}

# Gesichert wird nur in ein Ziel, in dem die Markierung liegt (Fachkonzept 11.1). Ohne
# personenbezogene Daten; eine vorhandene bleibt. Text wie in installer/gemeinsam/sicherungsziel.sh.
function Set-FmMarkierung {
    param([string]$Ziel)
    $pfad = [System.IO.Path]::Combine((Get-FmPfad $Ziel), $script:FmMarkierung)
    if (Test-Path -LiteralPath $pfad -PathType Leaf) { return }
    $text = @(
        "Ziel der Sicherungen des Finanzmanagers (README, Sichern)."
        "Der Finanzmanager sichert nur in einen Ordner, in dem diese Datei liegt. Fehlt sie,"
        "gilt das Ziel als nicht eingehaengt oder falsch gewaehlt, und es wird nicht gesichert."
        "Bitte nicht loeschen."
    ) -join "`n"
    [System.IO.File]::WriteAllText($pfad, $text + "`n", (New-Object System.Text.UTF8Encoding($false)))
}

# Juengste Sicherung im Ziel, nur der Name; leer, wenn es keine gibt. Der Zeitstempel im Namen
# sortiert wie die Zeit; eine Sicherung im Entstehen heisst .finanzmanager-....neu.
function Get-FmJuengsteSicherung {
    param([string]$Ziel)
    $ordner = Get-FmPfad $Ziel
    if (-not (Test-Path -LiteralPath $ordner -PathType Container)) { return "" }
    $datei = Get-ChildItem -LiteralPath $ordner -File -Force |
        Where-Object { $_.Name -match '^finanzmanager-.+\.sicherung$' } |
        Sort-Object Name | Select-Object -Last 1
    if ($datei) { $datei.Name } else { "" }
}

# Kennzeichnet die Sicherung von vor dem Update (Fachkonzept 11.1, Aufbewahrung; Gegenstueck zu
# installer/gemeinsam/vor-update.sh): Ihr Dateiname kommt in finanzmanager-vor-update.txt im
# Ziel. Die Aufbewahrung behaelt sie, bis ein neueres Update eine neue kennzeichnet. Die Datei
# nennt nur den Dateinamen. $true: gekennzeichnet; sonst $false, der Aufrufer warnt.
function Set-FmVorUpdate {
    param([string]$Ziel, [string]$Name)
    if ($Name -notmatch '^finanzmanager-.+\.sicherung$' -or $Name -match '[\\/]') { return $false }
    $ordner = Get-FmPfad $Ziel
    if (-not (Test-Path -LiteralPath ([System.IO.Path]::Combine($ordner, $Name)) -PathType Leaf)) { return $false }
    $datei = [System.IO.Path]::Combine($ordner, $script:FmVorUpdate)
    # Ein Verzeichnis oder Verweis an ihrer Stelle bleibt unangetastet.
    $vorhanden = Get-Item -LiteralPath $datei -Force -ErrorAction SilentlyContinue
    if ($vorhanden -and ($vorhanden.PSIsContainer -or
            ($vorhanden.Attributes -band [System.IO.FileAttributes]::ReparsePoint))) {
        return $false
    }
    # Erst unter einem Zwischennamen, dann umbenannt: Die Aufbewahrung liest nie eine halbe Datei.
    $neu = [System.IO.Path]::Combine($ordner, ".finanzmanager-vor-update.$PID")
    try {
        [System.IO.File]::WriteAllText($neu, "$Name`n", (New-Object System.Text.UTF8Encoding($false)))
        Move-Item -LiteralPath $neu -Destination $datei -Force -ErrorAction Stop
        return $true
    } catch {
        Remove-Item -LiteralPath $neu -Force -ErrorAction SilentlyContinue
        return $false
    }
}

# --- Images einer veroeffentlichten Fassung ----------------------------------------------------

# bilder.env aus dem Archiv einer Fassung (.github/workflows/veroeffentlichen.yml): nur die vier
# bekannten Zeilen, Images nur von ghcr.io mit Digest. Alles andere bricht ab, bevor etwas
# geaendert ist.
function Read-FmBilder {
    param([string]$Pfad)
    $bilder = @{}
    foreach ($zeile in [System.IO.File]::ReadAllLines($Pfad)) {
        if ($zeile -eq "" -or $zeile.StartsWith("#")) { continue }
        $teile = $zeile.Split("=", 2)
        $wert = if ($teile.Count -eq 2) { $teile[1] } else { "" }
        switch -CaseSensitive ($teile[0]) {
            "FINANZMANAGER_VERSION" {
                if ($wert -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?$') {
                    Stop-Fm "bilder.env: ungueltige Fassung: $wert"
                }
            }
            { $_ -in @("FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD") } {
                if ($wert -cnotmatch '^ghcr\.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}$') {
                    Stop-Fm "bilder.env: ungueltiges Image: $wert"
                }
            }
            "FINANZMANAGER_QUELLCODE_URL" {
                if ($wert -cnotmatch '^https://[A-Za-z0-9./_+-]+$') {
                    Stop-Fm "bilder.env: ungueltiger Link auf den Quellcode: $wert"
                }
            }
            default { Stop-Fm "bilder.env: unbekannte Zeile: $zeile" }
        }
        $bilder[$teile[0]] = $wert
    }
    foreach ($name in @("FINANZMANAGER_VERSION", "FINANZMANAGER_BACKEND_BILD",
            "FINANZMANAGER_FRONTEND_BILD", "FINANZMANAGER_QUELLCODE_URL")) {
        if (-not $bilder[$name]) {
            Stop-Fm ("bilder.env ist unvollstaendig. Bitte das Archiv der Fassung neu laden oder " +
                "mit -AusQuellcode bauen.")
        }
    }
    $bilder
}

# Laeuft die Installation im Heimnetz (E-49)? Unter Windows gibt es das nicht.
function Test-FmHeimnetz {
    $profile_ = Get-FmWert "COMPOSE_PROFILES"
    $profile_ -and (@($profile_.Split(",") | ForEach-Object { $_.Trim() }) -contains "heimnetz")
}

# --- Installation ------------------------------------------------------------------------------

# Fragt mit Vorgabe; ohne Eingabe, am Ende der Eingabe oder mit -OhneRueckfragen gilt die Vorgabe.
function Read-FmAntwort {
    param([string]$Frage, [string]$Vorgabe)
    if ($script:FmOhneRueckfragen) { return $Vorgabe }
    $antwort = Read-Host "$Frage [$Vorgabe]"
    if ($antwort) { $antwort } else { $Vorgabe }
}

<#
.SYNOPSIS
Installation unter Windows (Fachkonzept Kap. 11.2), Schritte wie unter Linux und macOS.
#>
function Invoke-FmInstallation {
    param(
        [string]$Ziel = "",
        [string]$Uhrzeit = "",
        [switch]$OhneRueckfragen,
        [switch]$AusQuellcode
    )
    $script:FmOhneRueckfragen = [bool]$OhneRueckfragen
    if (-not (Test-Path -LiteralPath (Get-FmPfad "docker-compose.yml") -PathType Leaf)) {
        Stop-Fm "docker-compose.yml fehlt. Das Skript gehoert in den Ordner installer\windows des Finanzmanagers."
    }

    Write-Host "1. Voraussetzungen pruefen"
    $dockerDaten = Test-FmVoraussetzung
    if (Test-FmHeimnetz) {
        Stop-Fm ("Diese Installation laeuft im Heimnetz ueber HTTPS (COMPOSE_PROFILES=heimnetz). " +
            "Den Heimnetz-Betrieb gibt es unter Windows noch nicht; install.ps1 hoert deshalb auf, " +
            "ohne etwas zu aendern (README, Betrieb im Heimnetz).")
    }
    $bilder = $null
    if (-not $AusQuellcode -and (Test-Path -LiteralPath (Get-FmPfad "bilder.env") -PathType Leaf)) {
        $bilder = Read-FmBilder (Get-FmPfad "bilder.env")
        Write-Host "   Fassung $($bilder.FINANZMANAGER_VERSION) mit Images von ghcr.io."
    }

    Write-Host "2. Geheimnisse erzeugen"
    # Einmalcode wie Ziel und Uhrzeit: aus der Umgebung in die .env; ein vorhandener bleibt.
    $einmalcode = Get-FmWert "FINANZMANAGER_EINMALCODE"
    if (-not $einmalcode) { $einmalcode = New-FmEinmalcode }
    $envPfad = Get-FmPfad ".env"
    if (Test-Path -LiteralPath $envPfad -PathType Leaf) {
        Write-Host "   Die vorhandene .env bleibt; ihre Passwoerter passen zur Datenbank."
        Set-FmNurBenutzer $envPfad
        # Auch eine .env aus der Zeit vor dem Einmalcode bekommt ihn.
        if ((Get-FmEnvWert "FINANZMANAGER_EINMALCODE") -ne $einmalcode) {
            Set-FmEnvWert "FINANZMANAGER_EINMALCODE" $einmalcode
        }
    } else {
        # Erst leer und nur fuer diesen Benutzer, dann mit den Passwoertern.
        [System.IO.File]::WriteAllText($envPfad, "")
        Set-FmNurBenutzer $envPfad
        Write-FmEnv @(
            "# Erzeugt von installer\windows\install.ps1. Nicht weitergeben."
            "POSTGRES_PASSWORT=$(New-FmZufall)"
            "FINANZMANAGER_OWNER_PASSWORT=$(New-FmZufall)"
            "FINANZMANAGER_APP_PASSWORT=$(New-FmZufall)"
            "# Ordner fuer die Sicherungen (ohne Anfuehrungszeichen) und Uhrzeit der taeglichen"
            "# Sicherung (README, Sichern). Aendern: install.ps1 erneut starten."
            "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen"
            "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30"
            "# Einmalcode fuer die Einrichtung des Haushalts; gilt, bis er eingerichtet ist."
            "FINANZMANAGER_EINMALCODE=$einmalcode"
        )
        Write-Host "   Neue .env mit zufaelligen Passwoertern und dem Einmalcode angelegt."
    }

    Write-Host "3. Sicherung festlegen"
    $bisherZiel = Get-FmWert "FINANZMANAGER_SICHERUNGSZIEL"
    $bisherUhrzeit = Get-FmWert "FINANZMANAGER_SICHERUNG_UHRZEIT"
    if (-not $bisherZiel) { $bisherZiel = "./sicherungen" }
    if (-not $bisherUhrzeit) { $bisherUhrzeit = "03:30" }
    if (-not $Ziel) { $Ziel = Read-FmAntwort "   Ordner fuer die Sicherungen" $bisherZiel }
    if (-not $Uhrzeit) { $Uhrzeit = Read-FmAntwort "   Uhrzeit der taeglichen Sicherung" $bisherUhrzeit }
    if ($Uhrzeit -notmatch '^([01][0-9]|2[0-3]):[0-5][0-9]$') {
        Stop-Fm "Uhrzeit im Format HH:MM erwartet, etwa 03:30: $Uhrzeit"
    }
    $Ziel = ConvertTo-FmComposeOrdner "Der Ordner fuer die Sicherungen" $Ziel
    Test-FmLaufwerk $Ziel
    $zielPfad = Get-FmPfad $Ziel
    if (-not (Test-Path -LiteralPath $zielPfad -PathType Container)) {
        try {
            New-Item -ItemType Directory -Path $zielPfad -Force -ErrorAction Stop | Out-Null
        } catch {
            Stop-Fm "Der Ordner $Ziel laesst sich nicht anlegen."
        }
    }
    $schreibprobe = [System.IO.Path]::Combine($zielPfad, ".finanzmanager-schreibprobe.$PID")
    try {
        [System.IO.File]::WriteAllText($schreibprobe, "")
        Remove-Item -LiteralPath $schreibprobe -Force
    } catch {
        Stop-Fm "In $Ziel darf dein Benutzer nicht schreiben."
    }
    Set-FmMarkierung $Ziel
    Set-FmEnvWert "FINANZMANAGER_SICHERUNGSZIEL" $Ziel
    Set-FmEnvWert "FINANZMANAGER_SICHERUNG_UHRZEIT" $Uhrzeit
    # Fuer Compose in diesem Aufruf: Eine abweichende Angabe aus der Umgebung gilt nicht mehr.
    $env:FINANZMANAGER_SICHERUNGSZIEL = $Ziel
    $env:FINANZMANAGER_SICHERUNG_UHRZEIT = $Uhrzeit
    Write-Host "   Sicherungen taeglich um $Uhrzeit Uhr nach $Ziel"

    Write-Host "4. Erreichbarkeit festlegen"
    $port = Get-FmWert "FINANZMANAGER_PORT"
    if (-not $port) { $port = "8080" }
    $adresse = "http://127.0.0.1:$port"
    Write-Host "   Nur auf diesem Rechner: $adresse"
    Write-Host "   Den Heimnetz-Betrieb ueber HTTPS gibt es unter Windows noch nicht."

    Write-Host "5. Container starten"
    if ($bilder) {
        foreach ($name in @("FINANZMANAGER_VERSION", "FINANZMANAGER_BACKEND_BILD",
                "FINANZMANAGER_FRONTEND_BILD", "FINANZMANAGER_QUELLCODE_URL")) {
            Set-FmEnvWert $name $bilder[$name]
        }
        $env:FINANZMANAGER_BACKEND_BILD = $bilder.FINANZMANAGER_BACKEND_BILD
        $env:FINANZMANAGER_FRONTEND_BILD = $bilder.FINANZMANAGER_FRONTEND_BILD
        $env:FINANZMANAGER_QUELLCODE_URL = $bilder.FINANZMANAGER_QUELLCODE_URL
        docker compose pull --quiet
        if ($LASTEXITCODE -ne 0) {
            Stop-Fm "Die Images liessen sich nicht laden. Ist der Rechner online? Sonst: -AusQuellcode"
        }
        $start = "--no-build"
    } else {
        # Images einer frueheren Fassung in der .env gelten nicht mehr; Compose baut lokal.
        foreach ($name in @("FINANZMANAGER_VERSION", "FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD")) {
            if (Get-FmEnvWert $name) { Set-FmEnvWert $name "" }
        }
        $env:FINANZMANAGER_BACKEND_BILD = $null
        $env:FINANZMANAGER_FRONTEND_BILD = $null
        $start = "--build"
    }
    docker compose up $start --detach --wait
    if ($LASTEXITCODE -ne 0) {
        Stop-Fm "Der Start ist gescheitert. Protokolle: docker compose logs"
    }

    Write-Host "6. Systemverschluesselung pruefen"
    $ungeschuetzt = @()
    $unklar = @()
    foreach ($pfad in @($dockerDaten, $script:FmOrdner)) {
        switch (Get-FmVerschluesselung $pfad) {
            0 { }
            1 { $ungeschuetzt += $pfad }
            default { $unklar += $pfad }
        }
    }
    if ($ungeschuetzt) {
        Write-Host "   WARNUNG: Nicht verschluesselt: $($ungeschuetzt -join ', ')"
        Write-Host "   Die Datenbank liegt dort im Klartext; der Finanzmanager verschluesselt nur die"
        Write-Host "   Dokumente und die Sicherungen selbst (Fachkonzept Kap. 11.1)."
        Write-Host "   $($script:FmEmpfehlung)"
    }
    if ($unklar) {
        Write-Host "   HINWEIS: Ob diese Ordner verschluesselt liegen, liess sich nicht feststellen: $($unklar -join ', ')"
        Write-Host "   Bitte selbst pruefen. $($script:FmEmpfehlung)"
    }
    if (-not $ungeschuetzt -and -not $unklar) {
        Write-Host "   Datenbank und .env liegen auf verschluesselten Laufwerken."
    }

    Write-Host ""
    Write-Host "Der Finanzmanager laeuft: $adresse"
    # Einmalcode und Hinweis zur Einrichtung nur, solange es noch etwas einzurichten gibt, auch im
    # Update, das install.ps1 aufruft. Wortlaut der Zusaetze: Vorschlag.
    $eingerichtet = Get-FmHaushaltEingerichtet
    if ($eingerichtet -ne "ja") {
        Write-Host "Einmalcode fuer die Einrichtung des Haushalts: $einmalcode"
        Write-Host "Die Oberflaeche fragt danach, bis der Haushalt eingerichtet ist. Gib ihn nicht weiter."
        Write-Host "Dort legst du den Haushalt und deinen Zugang an. Den Wiederherstellungsschluessel zeigt"
        Write-Host "die Oberflaeche einmal; schreib ihn auf und bewahre ihn getrennt vom Rechner auf."
    }
    if ($eingerichtet -eq "unbekannt") {
        Write-Host "Ob der Haushalt schon eingerichtet ist, liess sich nicht feststellen. Der Einmalcode gilt"
        Write-Host "nur fuer die Ersteinrichtung; danach brauchst du ihn nicht mehr."
    }
    Show-FmSchlusshinweis
    Show-FmSprachmodellHinweis
    Write-Host ""
    Invoke-FmProbe -Ziel $Ziel -Adresse $adresse -Einmalcode $einmalcode -Eingerichtet $eingerichtet
}

# Ob der Haushalt der laufenden Installation schon eingerichtet ist: ja, nein oder unbekannt. Das
# Backend sagt es ohne Anmeldung (/api/sitzung). Wie installer/gemeinsam/einmalcode.sh.
function Get-FmHaushaltEingerichtet {
    $antwort = Invoke-FmNativ {
        docker compose exec -T backend python -c "import json, urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/sitzung', timeout=10))['eingerichtet'])" 2>$null
    }
    switch ("$(@($antwort)[0])".Trim()) {
        "True" { "ja" }
        "False" { "nein" }
        default { "unbekannt" }
    }
}

# Pfad fuer die Konfiguration einer MCP-App (M9c, Fachkonzept 11.1, E-64): der Ordner dieser
# Installation, mit Schraegstrichen, damit er ohne Maskierung in die JSON-Datei der App passt.
# Wortlaut: Vorschlag (M9c PR 8).
function Show-FmSprachmodellHinweis {
    Write-Host "Sprachmodelle (optional, bis zum Freischalten aus): Den Eintrag fuer die MCP-App zeigt"
    Write-Host "die Seite 'Zugang' nach dem Freischalten. <Installationsverzeichnis> ist dieser Ordner:"
    Write-Host "  $($script:FmOrdner -replace '\\', '/')"
    Write-Host "Von einem anderen Rechner ueber SSH: README, Abschnitt 'Sprachmodelle anbinden (MCP)'."
}

# Beweis, dass der aufgeschriebene Wiederherstellungsschluessel die Sicherung oeffnet (Kap. 11.1):
# Probe ueber die juengste Sicherung, die nur den Schluessel annimmt, nicht das Passwort. Der
# Schluessel geht ueber die Tastatur ohne Echo an den Dienst werkzeug (wiederherstellen.ps1), nie
# als Argument und nie in eine Datei. Ohne Rueckfragen oder ohne Terminal entfaellt die Probe.
function Invoke-FmProbe {
    param([string]$Ziel, [string]$Adresse, [string]$Einmalcode, [string]$Eingerichtet)
    $probe = "powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 -NurPruefen -NurSchluessel"
    Write-Host "7. Wiederherstellungsprobe"
    if ($script:FmOhneRueckfragen -or [Console]::IsInputRedirected) {
        Write-Host "   Entfaellt hier. Sobald die erste Sicherung im Ziel liegt, prueft dieser Befehl, ob"
        Write-Host "   dein aufgeschriebener Wiederherstellungsschluessel sie oeffnet:"
        Write-Host "     $probe"
        return
    }
    $fertig = $false
    try {
        $name = Get-FmJuengsteSicherung $Ziel
        if ($name) {
            $antwort = Read-FmAntwort "   Probe mit deinem Wiederherstellungsschluessel ueber die juengste Sicherung? (j/n)" "j"
            if ($antwort -notmatch '^[jJ]') {
                $fertig = $true
                Write-Host "   Spaeter mit: $probe"
                return
            }
        } else {
            if ($Eingerichtet -eq "ja") {
                Write-Host "   Der Haushalt ist eingerichtet, aber in $Ziel liegt noch keine Sicherung;"
                Write-Host "   darauf wartet das Skript. Ist dein Wiederherstellungsschluessel noch nicht bestaetigt,"
                Write-Host "   hol das im Browser ($Adresse) nach; danach sichert der Finanzmanager von selbst."
                Write-Host "   Sonst sicherst du sofort in einem zweiten Fenster in diesem Ordner:"
                Write-Host "   powershell -ExecutionPolicy Bypass -File .\sichern.ps1"
            } else {
                Write-Host "   Leg jetzt im Browser ($Adresse) den Haushalt und deinen Zugang an, mit dem"
                Write-Host "   Einmalcode $Einmalcode, und bestaetige den Wiederherstellungsschluessel. Danach"
                Write-Host "   sichert der Finanzmanager zum ersten Mal nach $Ziel; darauf wartet das Skript."
                if ($Eingerichtet -ne "nein") {
                    Write-Host "   Der Einmalcode gilt nur fuer die Ersteinrichtung."
                }
            }
            Write-Host "   Abbrechen mit Strg+C; die Probe dann spaeter mit: $probe"
            while (-not $name) {
                Start-Sleep -Seconds 5
                $name = Get-FmJuengsteSicherung $Ziel
            }
            Write-Host "   Erste Sicherung: $name"
        }
        Write-Host "   Gib deinen aufgeschriebenen Wiederherstellungsschluessel ein; er erscheint nicht am Bildschirm."
        # Exit-Code 3: Der Schluessel oeffnet die Sicherung nicht (python -m app.kern.sicherung).
        # Jeder andere Fehlschlag liegt nicht am Schluessel; dann kein Rat zu einem neuen.
        $status = Invoke-FmSkript "wiederherstellen.ps1" @($name, "-NurPruefen", "-NurSchluessel")
        $fertig = $true
    } finally {
        if (-not $fertig) {
            [Console]::Error.WriteLine("")
            [Console]::Error.WriteLine("Probe abgebrochen. Spaeter, im Ordner $($script:FmOrdner):")
            [Console]::Error.WriteLine("  $probe")
        }
    }
    if ($status -eq 3) {
        Stop-Fm ("Die Probe ist gescheitert: Der eingegebene Wiederherstellungsschluessel oeffnet die " +
            "Sicherung nicht.") "Bitte den aufgeschriebenen Schluessel pruefen und die Probe wiederholen:" `
            "  $probe" "Stimmt er nicht, im Browser unter 'Zugang' einen neuen Wiederherstellungsschluessel anlegen."
    } elseif ($status -ne 0) {
        Stop-Fm ("Die Probe ist gescheitert, siehe Meldung oben. Das liegt nicht an deinem " +
            "Wiederherstellungsschluessel.") "Wiederholen mit:" "  $probe"
    }
    Write-Host "   Probe bestanden: Dein Wiederherstellungsschluessel oeffnet die Sicherung."
}

# --- Update ------------------------------------------------------------------------------------

# Kopiert den Inhalt eines Ordners in einen anderen, ohne die Pfade in $Ausnahmen. Copy-Item
# -Recurse legte einen vorhandenen Zielordner sonst in den Zielordner hinein.
function Copy-FmBaum {
    param([string]$Quelle, [string]$Ziel, [string[]]$Ausnahmen = @())
    foreach ($eintrag in Get-ChildItem -LiteralPath $Quelle -Force) {
        if ($Ausnahmen -contains $eintrag.FullName.TrimEnd("\", "/")) { continue }
        $neu = [System.IO.Path]::Combine($Ziel, $eintrag.Name)
        if ($eintrag.PSIsContainer) {
            if (-not (Test-Path -LiteralPath $neu -PathType Container)) {
                New-Item -ItemType Directory -Path $neu -ErrorAction Stop | Out-Null
            }
            Copy-FmBaum $eintrag.FullName $neu $Ausnahmen
        } else {
            Copy-Item -LiteralPath $eintrag.FullName -Destination $neu -Force -ErrorAction Stop
        }
    }
}

function Write-FmVorUpdateWarnung {
    [Console]::Error.WriteLine("   WARNUNG: Die Sicherung von vor dem Update ist nicht gekennzeichnet; die Aufbewahrung")
    [Console]::Error.WriteLine("   kann sie mit der naechsten Sicherung desselben Tages loeschen. Bitte selbst kopieren.")
}

<#
.SYNOPSIS
Update unter Windows (Fachkonzept Kap. 11.2, "Ablauf eines Updates"), wie
installer/gemeinsam/aktualisieren.sh:
  1. Archiv pruefen und auspacken; ohne gueltige Pruefsumme und bilder.env aendert sich nichts.
  2. Backend, Oberflaeche und Sicherungsdienst anhalten und sichern (sichern.ps1). Fehlt im
     Ziel die Markierung, bricht es vorher ab. Die Sicherung wird als die von vor dem Update
     gekennzeichnet.
  3. Die bisherigen Dateien zur Seite legen, die neuen einspielen.
  4. Neue Images laden und starten (install.ps1 der neuen Fassung); der Dienst einrichtung
     migriert dabei.
  5. Funktionspruefung: Fassung aus /api/info, Oberflaeche erreichbar.
Scheitert 3 bis 5, kehrt es zur Vorversion zurueck: alte Dateien, alte Images und, wenn der
Dienst einrichtung schon mit dem neuen Image lief, die Sicherung aus Schritt 2.
#>
function Invoke-FmAktualisierung {
    param([string]$Archiv, [string]$InstallSkript)
    if (-not (Test-Path -LiteralPath $Archiv -PathType Leaf)) { Stop-Fm "Das Archiv fehlt: $Archiv" }
    if (-not (Test-Path -LiteralPath "$Archiv.sha256" -PathType Leaf)) {
        Stop-Fm "Die Pruefsumme fehlt: $Archiv.sha256" "Sie liegt im Release neben dem Archiv."
    }
    if (-not (Test-Path -LiteralPath (Get-FmPfad "docker-compose.yml") -PathType Leaf) -or
        -not (Test-Path -LiteralPath (Get-FmPfad ".env") -PathType Leaf)) {
        Stop-Fm "In $($script:FmOrdner) ist kein Finanzmanager installiert (docker-compose.yml oder .env fehlt)." `
            "Zuerst $InstallSkript."
    }
    $arbeit = Get-FmPfad ".aktualisierung"
    if (Test-Path -LiteralPath $arbeit) {
        Stop-Fm "Ein frueheres Update ist nicht abgeschlossen: $arbeit" `
            "Dort liegen unter vorher die Dateien der Vorversion. Bitte erst klaeren, dann loeschen."
    }
    if (Test-FmHeimnetz) {
        Stop-Fm ("Diese Installation laeuft im Heimnetz ueber HTTPS (COMPOSE_PROFILES=heimnetz). Den " +
            "Heimnetz-Betrieb gibt es unter Windows noch nicht; nichts wurde geaendert.")
    }

    Write-Host "1. Archiv pruefen"
    $erwartet = ""
    $erste = @(Get-Content -LiteralPath "$Archiv.sha256" -TotalCount 1)
    if ($erste.Count -gt 0) { $erwartet = "$($erste[0])".Trim().Split(" ")[0].ToLowerInvariant() }
    $ist = (Get-FileHash -LiteralPath $Archiv -Algorithm SHA256).Hash.ToLowerInvariant()
    if (-not $erwartet -or $erwartet -ne $ist) {
        Stop-Fm "Die Pruefsumme stimmt nicht. Bitte Archiv und Pruefsumme neu laden."
    }
    New-Item -ItemType Directory -Path $arbeit -ErrorAction Stop | Out-Null
    # Unter vorher liegt auch die .env mit den Passwoertern.
    Set-FmNurBenutzer $arbeit
    $neuOrdner = [System.IO.Path]::Combine($arbeit, "neu")
    $vorher = [System.IO.Path]::Combine($arbeit, "vorher")
    New-Item -ItemType Directory -Path $neuOrdner, $vorher -ErrorAction Stop | Out-Null
    $tar = Get-FmTar
    $entpackt = Invoke-FmNativ { & $tar -xzf $Archiv -C $neuOrdner 2>$null; $LASTEXITCODE }
    if ($entpackt -ne 0) {
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "Das Archiv laesst sich nicht auspacken."
    }
    $kandidaten = @(Get-ChildItem -LiteralPath $neuOrdner -Directory | Where-Object { $_.Name -like "finanzmanager-v*" })
    if ($kandidaten.Count -ne 1 -or
        -not (Test-Path -LiteralPath ([System.IO.Path]::Combine($kandidaten[0].FullName, "bilder.env")) -PathType Leaf) -or
        -not (Test-Path -LiteralPath ([System.IO.Path]::Combine($kandidaten[0].FullName, $InstallSkript)) -PathType Leaf)) {
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "Das Archiv ist keine veroeffentlichte Fassung (bilder.env oder install.ps1 fehlt)."
    }
    $neu = $kandidaten[0].FullName
    try {
        $bilder = Read-FmBilder ([System.IO.Path]::Combine($neu, "bilder.env"))
    } catch {
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        throw
    }
    $neuFassung = $bilder.FINANZMANAGER_VERSION
    $neuBackend = $bilder.FINANZMANAGER_BACKEND_BILD
    $altFassung = Get-FmEnvWert "FINANZMANAGER_VERSION"
    $alt = if ($altFassung) { $altFassung } else { "aus dem Quellcode gebaut" }
    Write-Host "   $alt -> $neuFassung"

    Write-Host "2. Sichern"
    $ziel = Get-FmWert "FINANZMANAGER_SICHERUNGSZIEL"
    if (-not $ziel) { $ziel = "./sicherungen" }
    # Ohne Markierung sichert sichern.ps1 nicht (Fachkonzept 11.1); dann aufhoeren, bevor etwas
    # angehalten ist.
    if (-not (Test-Path -LiteralPath ([System.IO.Path]::Combine((Get-FmPfad $ziel), $script:FmMarkierung)) -PathType Leaf)) {
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "Ziel nicht eingehaengt oder falsch gewaehlt: In $ziel fehlt die Markierung" `
            "finanzmanager-sicherungsziel.txt. Ohne Sicherung kein Update; nichts wurde geaendert." `
            "Ist die Platte verbunden? Sonst das Ziel mit $InstallSkript neu festlegen."
    }
    $bisher = Get-FmJuengsteSicherung $ziel
    # Nach der Sicherung soll niemand mehr etwas aendern, was das Zurueckspielen verloere.
    docker compose stop frontend backend sicherung
    $status = Invoke-FmSkript "sichern.ps1"
    if ($status -ne 0) {
        docker compose up --detach --wait
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "Die Sicherung ist gescheitert; nichts wurde geaendert, der Finanzmanager laeuft weiter."
    }
    $sicherung = Get-FmJuengsteSicherung $ziel
    if (-not $sicherung -or $sicherung -eq $bisher) {
        docker compose up --detach --wait
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "In $ziel liegt keine neue Sicherung; nichts wurde geaendert."
    }
    $sicherungPfad = [System.IO.Path]::Combine($ziel, $sicherung)
    Write-Host "   $sicherungPfad"
    # Die Aufbewahrung behaelt diese Sicherung, bis ein neueres Update eine neue kennzeichnet.
    if (-not (Set-FmVorUpdate $ziel $sicherung)) { Write-FmVorUpdateWarnung }

    Write-Host "3. Neue Fassung einspielen"
    # Alles ausser dem Arbeitsordner und einem Ziel der Sicherungen im Installationsordner.
    $ausnahmen = @($arbeit, (Get-FmPfad $ziel).TrimEnd("\", "/"))
    try {
        Copy-FmBaum $script:FmOrdner $vorher $ausnahmen
    } catch {
        docker compose up --detach --wait
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Stop-Fm "Die bisherigen Dateien liessen sich nicht zur Seite legen; nichts wurde geaendert."
    }
    $grund = ""
    try {
        Copy-FmBaum $neu $script:FmOrdner
    } catch {
        $grund = "Die neuen Dateien liessen sich nicht einspielen"
    }

    if (-not $grund) {
        Write-Host "4. Images laden und starten"
        if ((Invoke-FmSkript $InstallSkript @("-OhneRueckfragen")) -ne 0) {
            $grund = "Laden oder Start der neuen Fassung ist gescheitert"
        }
    }

    if (-not $grund) {
        Write-Host "5. Funktionspruefung"
        $laufend = Invoke-FmNativ {
            docker compose exec -T backend python -c "import json, urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/info', timeout=10))['version'])" 2>$null
        }
        $laufend = "$(@($laufend)[0])".Trim()
        $oberflaeche = Invoke-FmNativ {
            docker compose exec -T frontend wget -q -O /dev/null http://127.0.0.1/ 2>$null | Out-Null
            $LASTEXITCODE
        }
        if ("v$laufend" -ne $neuFassung) {
            $anzeige = if ($laufend) { $laufend } else { "keine" }
            $grund = "Das Backend meldet die Fassung '$anzeige' statt $($neuFassung.Substring(1))"
        } elseif ($oberflaeche -ne 0) {
            $grund = "Die Oberflaeche antwortet nicht"
        }
    }

    if (-not $grund) {
        Remove-Item -LiteralPath $arbeit -Recurse -Force
        Write-Host ""
        Write-Host "Aktualisiert auf $neuFassung. Die Sicherung von vorher: $sicherungPfad"
        return
    }

    Write-Host ""
    [Console]::Error.WriteLine("$grund. Zurueck zur Vorversion.")
    # Lief der Dienst einrichtung mit dem neuen Image, kann er migriert haben. Laesst sich das
    # nicht feststellen, gilt es als migriert.
    $migriert = $true
    $einrichtung = Invoke-FmNativ { docker compose ps --all --quiet einrichtung 2>$null }
    $einrichtung = "$(@($einrichtung)[0])".Trim()
    if ($einrichtung) {
        $bild = Invoke-FmNativ { docker inspect --format "{{.Config.Image}}" $einrichtung 2>$null }
        $bild = "$(@($bild)[0])".Trim()
        if ($bild -and $bild -ne $neuBackend) { $migriert = $false }
    }
    docker compose down
    # Dateien, die erst die neue Fassung mitbrachte (etwa bilder.env), gehoeren nicht zur
    # Vorversion; Docker Compose laese sonst zum Beispiel eine neue Override-Datei mit.
    foreach ($datei in Get-ChildItem -LiteralPath $neu -Recurse -Force -File) {
        $relativ = $datei.FullName.Substring($neu.Length).TrimStart("\", "/")
        if (-not (Test-Path -LiteralPath ([System.IO.Path]::Combine($vorher, $relativ)))) {
            Remove-Item -LiteralPath (Get-FmPfad $relativ) -Force -ErrorAction SilentlyContinue
        }
    }
    Copy-FmBaum $vorher $script:FmOrdner
    Set-FmNurBenutzer (Get-FmPfad ".env")
    if ($migriert) {
        [Console]::Error.WriteLine("Die neue Fassung lief schon an der Datenbank; die Sicherung von vorher wird zurueckgespielt.")
        if ((Invoke-FmSkript "wiederherstellen.ps1" @($sicherung)) -ne 0) {
            Stop-Fm "Das Zurueckspielen ist gescheitert. Die Dateien der Vorversion sind zurueck." `
                "Bitte erneut: powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 $sicherungPfad" `
                "Die alten Dateien liegen zusaetzlich unter $vorher."
        }
    } else {
        docker compose up --detach --wait
        if ($LASTEXITCODE -ne 0) {
            Stop-Fm "Die Vorversion startet nicht. Protokolle: docker compose logs" `
                "Die alten Dateien liegen zusaetzlich unter $vorher."
        }
    }
    Remove-Item -LiteralPath $arbeit -Recurse -Force
    $altText = if ($altFassung) { "$altFassung " } else { "" }
    Stop-Fm "Das Update ist gescheitert; die Vorversion ${altText}laeuft wieder."
}
