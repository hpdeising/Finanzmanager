#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Prüft im Heimnetz-Betrieb (Fachkonzept 11.1, E-49), ob die Oberfläche über den Dienst „https“
# antwortet: TLS-Handschlag mit dem Rechnernamen, Antwort 200 und HSTS. Aufgerufen von
# installer/gemeinsam/installieren.sh nach dem Start und von aktualisieren.sh in der
# Funktionsprüfung; läuft im Installationsordner.
#
# Die Anfrage stellt ein kurzlebiger Container mit dem Image des Backends (Python, ssl) im Netz
# des Dienstes „https“, damit der Rechner außer Docker nichts braucht. Das Backend selbst hängt
# nicht in diesem Netz (Sperre je Gerät, docker-compose.yml). Mit der eigenen Zertifizierungsstelle prüft sie die Kette gegen
# das Stammzertifikat finanzmanager-stammzertifikat.crt im Installationsordner, einschließlich
# des Namens; mit eigenen Zertifikatsdateien nur, dass HTTPS antwortet (die Dateien hat
# install.sh vor dem Start geprüft). Caddy holt das Zertifikat kurz nach dem Start; deshalb
# versucht das Skript es bis zu einer Minute lang.
#
# Exit-Code 0: antwortet; 1: nicht, mit Meldung auf stderr.
set -eu
cd "$(dirname "$0")/../.."

STAMMZERTIFIKAT="finanzmanager-stammzertifikat.crt"

# Wert wie in docker-compose.yml: aus der Umgebung, sonst aus der .env (letzte Zeile gilt).
wert() {
    eval "w=\${$1-}"
    if [ -n "$w" ]; then
        printf '%s\n' "$w"
    else
        sed -n "s/^$1=//p" .env 2> /dev/null | tail -n 1
    fi
}

name="$(wert FINANZMANAGER_RECHNERNAME)"
art="$(wert FINANZMANAGER_ZERTIFIKAT)"
art="${art:-eigene-ca}"
if [ -z "$name" ]; then
    echo "FINANZMANAGER_RECHNERNAME fehlt in der .env; install.sh mit --netz heimnetz erneut starten." >&2
    exit 1
fi
stamm=""
if [ "$art" = eigene-ca ]; then
    if [ ! -s "$STAMMZERTIFIKAT" ]; then
        echo "$STAMMZERTIFIKAT fehlt im Installationsordner; install.sh erneut starten." >&2
        exit 1
    fi
    stamm="$(cat "$STAMMZERTIFIKAT")"
fi

# Das Stammzertifikat steht als Text im Skript für Python; PEM enthält nur Base64, Bindestriche
# und Leerzeichen und beendet die Anführung deshalb nie.
probe() {
    printf 'STAMM = """%s"""\n' "$stamm"
    cat << 'PY'
import socket
import ssl
import sys

name, art = sys.argv[1], sys.argv[2]
if art == "eigene-ca":
    kontext = ssl.create_default_context(cadata=STAMM)
else:
    kontext = ssl.create_default_context()
    kontext.check_hostname = False
    kontext.verify_mode = ssl.CERT_NONE
kontext.minimum_version = ssl.TLSVersion.TLSv1_2
try:
    with socket.create_connection(("https", 443), timeout=10) as roh:
        with kontext.wrap_socket(roh, server_hostname=name) as tls:
            anfrage = f"GET / HTTP/1.1\r\nHost: {name}\r\nConnection: close\r\n\r\n"
            tls.sendall(anfrage.encode("ascii"))
            daten = b""
            while b"\r\n\r\n" not in daten and len(daten) < 65536:
                teil = tls.recv(4096)
                if not teil:
                    break
                daten += teil
except (OSError, ssl.SSLError) as fehler:
    sys.exit(f"keine Verbindung über HTTPS: {fehler}")
kopf = daten.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
if kopf[0].split()[1:2] != ["200"]:
    sys.exit(f"Antwort über HTTPS: {kopf[0] or 'keine'}")
if not any(z.lower().startswith("strict-transport-security:") for z in kopf[1:]):
    sys.exit("Die Antwort über HTTPS trägt kein HSTS.")
PY
}

# Netz des Dienstes „https“ und Image des Backends, wie sie gerade laufen.
anfrage() {
    https_id="$(docker compose ps --quiet https)"
    backend_id="$(docker compose ps --quiet backend)"
    if [ -z "$https_id" ] || [ -z "$backend_id" ]; then
        echo "keine Verbindung über HTTPS: Dienst https oder backend läuft nicht"
        return 1
    fi
    netz="$(docker inspect --format '{{range $n, $_ := .NetworkSettings.Networks}}{{$n}}{{end}}' "$https_id")"
    bild="$(docker inspect --format '{{.Config.Image}}' "$backend_id")"
    probe | docker run --rm -i --network "$netz" --entrypoint python "$bild" - "$name" "$art"
}
versuch=1
while :; do
    if meldung="$(anfrage 2>&1)"; then
        exit 0
    fi
    if [ "$versuch" -ge 30 ]; then
        printf '%s\n' "Die Oberfläche antwortet nicht über HTTPS an $name:" "  $meldung" >&2
        exit 1
    fi
    versuch=$((versuch + 1))
    sleep 2 || true
done
