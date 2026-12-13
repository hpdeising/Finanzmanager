# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb unter Windows starten (README, Abschnitt Ausprobieren): legt beim ersten Mal eine .env mit
# zufaelligen Passwoertern und dem Einmalcode fuer die Einrichtung an, baut die Images aus dem
# Quellcode und startet alles im Hintergrund.
# Aufruf: powershell -ExecutionPolicy Bypass -File .\ausprobieren.ps1
# (die Ausfuehrungsrichtlinie blockiert sonst das heruntergeladene Skript).
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker fehlt. Bitte Docker Desktop installieren (README, Abschnitt Ausprobieren)."
}

# Der Testbetrieb baut aus dem Quellcode. Stehen Images einer veroeffentlichten Fassung in der
# Umgebung oder der .env, ist das eine Installation; sie startet und aktualisiert install.ps1
# (unter Linux und macOS install.sh).
foreach ($name in @("FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD")) {
    $wert = [Environment]::GetEnvironmentVariable($name)
    if (-not $wert -and (Test-Path .env)) {
        $treffer = Select-String -Path .env -Pattern "^$name=(.*)$" | Select-Object -Last 1
        if ($treffer) { $wert = $treffer.Matches.Groups[1].Value }
    }
    if ($wert) {
        Write-Error ("$name ist gesetzt: Das ist eine Installation mit Images einer veroeffentlichten " +
            "Fassung, kein Testbetrieb. ausprobieren.ps1 baut aus dem Quellcode und hoert deshalb auf. " +
            "Starten: powershell -ExecutionPolicy Bypass -File .\installer\windows\install.ps1")
    }
}

# Der Testbetrieb laeuft nur an 127.0.0.1. Den Heimnetz-Betrieb ueber HTTPS (E-49) richtet
# install.sh unter Linux und macOS ein; ausprobieren.ps1 liesse sonst den Dienst https mitlaufen.
$profile_ = $env:COMPOSE_PROFILES
if (-not $profile_ -and (Test-Path .env)) {
    $treffer = Select-String -Path .env -Pattern '^COMPOSE_PROFILES=(.*)$' | Select-Object -Last 1
    if ($treffer) { $profile_ = $treffer.Matches.Groups[1].Value }
}
if ($profile_ -and ($profile_ -split ',' -contains 'heimnetz')) {
    Write-Error ("Diese Installation laeuft im Heimnetz ueber HTTPS (COMPOSE_PROFILES=heimnetz). Der " +
        "Testbetrieb mit ausprobieren.ps1 laeuft nur an 127.0.0.1 und hoert deshalb auf. " +
        "Starten: das install.sh der Installation (Linux, macOS).")
}

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# .\sicherungen. Ohne Markierung (Fachkonzept 11.1) prueft das Skript, bevor es etwas aendert:
# Anlegen darf es nur die Vorgabe .\sicherungen. Fehlt ein selbst gewaehltes Ziel oder sein
# Laufwerk, ist wohl die Platte oder das NAS gerade nicht verbunden; dann hoert es auf.
$ziel = $env:FINANZMANAGER_SICHERUNGSZIEL
if (-not $ziel -and (Test-Path .env)) {
    $treffer = Select-String -Path .env -Pattern '^FINANZMANAGER_SICHERUNGSZIEL=(.+)$' | Select-Object -Last 1
    if ($treffer) { $ziel = $treffer.Matches.Groups[1].Value }
}
if (-not $ziel) { $ziel = "./sicherungen" }
$vorgabe = $ziel -in @("./sicherungen", "./sicherungen/", ".\sicherungen", ".\sicherungen\", "sicherungen")
# Path.Combine statt Join-Path: Join-Path bricht bei einem fehlenden Laufwerk mit eigener Meldung ab.
$markierung = [System.IO.Path]::Combine($ziel, "finanzmanager-sicherungsziel.txt")
if (-not $vorgabe -and -not (Test-Path -PathType Leaf $markierung)) {
    # Unter Windows genuegt die Pruefung, ob das Laufwerk da ist (D:\, \\NAS\Freigabe).
    $laufwerk = [System.IO.Path]::GetPathRoot($ziel)
    if (($laufwerk -and -not (Test-Path $laufwerk)) -or -not (Test-Path -PathType Container $ziel)) {
        Write-Error ("Ziel fehlt: Ist die Platte oder das NAS eingehaengt? " +
            "FINANZMANAGER_SICHERUNGSZIEL=$ziel. Ein neues Ziel bitte selbst anlegen; " +
            "ausprobieren.ps1 legt nur .\sicherungen an.")
    }
}

function Zufall {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

# Einmalcode fuer die Einrichtung des Haushalts (Fachkonzept 11.2): zwoelf Zeichen aus 32 ohne
# 0, 1, I und O (60 Bit), in drei Gruppen zu vier. 256 ist ein Vielfaches von 32, also ist kein
# Zeichen haeufiger als ein anderes.
function NeuerEinmalcode {
    $zeichen = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    $bytes = New-Object byte[] 12
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $roh = -join ($bytes | ForEach-Object { $zeichen[$_ % 32] })
    "{0}-{1}-{2}" -f $roh.Substring(0, 4), $roh.Substring(4, 4), $roh.Substring(8, 4)
}

if (-not (Test-Path .env)) {
    @(
        "# Erzeugt von ausprobieren.ps1; nur fuer den Testbetrieb auf diesem Rechner."
        "POSTGRES_PASSWORT=$(Zufall)"
        "FINANZMANAGER_OWNER_PASSWORT=$(Zufall)"
        "FINANZMANAGER_APP_PASSWORT=$(Zufall)"
        "# Ordner fuer die Sicherungen, etwa auf einer externen Platte oder einem NAS (ohne"
        "# Anfuehrungszeichen), und Uhrzeit der taeglichen Sicherung (README, Sichern)."
        "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen"
        "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30"
    ) | Set-Content -Path .env -Encoding ascii
    Write-Host "Neue .env mit zufaelligen Passwoertern angelegt."
}
# Einmalcode wie in docker-compose.yml: aus der Umgebung, sonst die letzte Zeile der .env. Auch
# eine .env aus der Zeit vor dem Einmalcode bekommt ihn; ein vorhandener bleibt.
$einmalcode = $env:FINANZMANAGER_EINMALCODE
if (-not $einmalcode) {
    $treffer = Select-String -Path .env -Pattern '^FINANZMANAGER_EINMALCODE=(.*)$' | Select-Object -Last 1
    if ($treffer) { $einmalcode = $treffer.Matches.Groups[1].Value }
}
if (-not $einmalcode) {
    $einmalcode = NeuerEinmalcode
    @(
        "# Einmalcode fuer die Einrichtung des Haushalts; gilt, bis er eingerichtet ist."
        "FINANZMANAGER_EINMALCODE=$einmalcode"
    ) | Add-Content -Path .env -Encoding ascii
}

# Fehlt die Vorgabe .\sicherungen, anlegen, damit Docker sie nicht anlegt.
if (-not (Test-Path -PathType Container $ziel)) {
    New-Item -ItemType Directory -Force -Path $ziel | Out-Null
}
# Markierung des Sicherungsziels (Fachkonzept 11.1): Gesichert wird nur in ein Ziel, in dem sie
# liegt. Ohne personenbezogene Daten; eine vorhandene bleibt.
if (-not (Test-Path -PathType Leaf $markierung)) {
    @(
        "Ziel der Sicherungen des Finanzmanagers (README, Sichern)."
        "Der Finanzmanager sichert nur in einen Ordner, in dem diese Datei liegt. Fehlt sie,"
        "gilt das Ziel als nicht eingehaengt oder falsch gewaehlt, und es wird nicht gesichert."
        "Bitte nicht loeschen."
    ) | Set-Content -Path $markierung -Encoding ascii
}
docker compose up --build --detach --wait
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Port wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst 8080. Ohne Zeile in der
# .env liefert Select-String nichts; darauf darf nicht zugegriffen werden.
$port = $env:FINANZMANAGER_PORT
if (-not $port) {
    $treffer = Select-String -Path .env -Pattern '^FINANZMANAGER_PORT=(.+)$' | Select-Object -Last 1
    if ($treffer) { $port = $treffer.Matches.Groups[1].Value }
}
if (-not $port) { $port = "8080" }
Write-Host ""
Write-Host "Der Finanzmanager laeuft: http://127.0.0.1:$port"
Write-Host "Einmalcode fuer die Einrichtung des Haushalts: $einmalcode"
Write-Host "Die Oberflaeche fragt danach, bis der Haushalt eingerichtet ist. Gib ihn nicht weiter."
Write-Host "Sicherungen: taeglich und nach jeder Aenderung an Passwort oder Wiederherstellungsschluessel nach $ziel"
Write-Host "Beispielakte GK-0001 (nach Wahl des Bundeslands): docker compose exec backend python -m app.module.verbindlichkeiten.beispiel"
Write-Host "Stoppen: docker compose down   Daten loeschen: docker compose down --volumes"
Write-Host "Naechster Start: powershell -ExecutionPolicy Bypass -File .\ausprobieren.ps1"
