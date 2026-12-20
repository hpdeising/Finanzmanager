#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Belegt die Adresskette der Sperre je Gerät (Fachkonzept 11.1) mit den Images und
# Konfigurationsdateien, die Compose verwendet: Caddy (Dienst „https“, betrieb/Caddyfile) setzt
# X-Forwarded-For auf die Adresse des Clients und überschreibt, was der Client mitschickt; nginx
# (Oberfläche, betrieb/nginx.conf) übernimmt die Adresse nur von der festen Adresse des Dienstes
# „https“ und gibt sie dem Backend in X-Real-IP; jede andere Angabe kommt nicht beim Backend an.
#
# Statt des Backends antwortet ein Echo mit den empfangenen Headern. Die Clients sind Container
# mit fester Adresse im Netz „https“, damit der Test die erwartete Adresse genau kennt.
# Aufruf: .github/skripte/kette-pruefen.sh (braucht Docker, sonst nichts).
set -euo pipefail

cd "$(dirname "$0")/../.."
NAME=kette-pruefen
FALSCH_XFF="203.0.113.7"
FALSCH_REAL="203.0.113.8"
FALSCH_FORWARDED="for=203.0.113.9"

bild_aus_compose() {
  # Das Image des Dienstes „https“ steht in docker-compose.yml.
  sed -n '/^  https:/,/^  [a-z]/p' docker-compose.yml | sed -n 's/^    image: //p' | head -n 1
}
CADDY_BILD="$(bild_aus_compose)"
NGINX_BILD="$(sed -n 's/^FROM \(nginx:[^ ]*\).*/\1/p' frontend/Dockerfile | tail -n 1)"
PYTHON_BILD="$(sed -n 's/^FROM \(python:[^ ]*\).*/\1/p' backend/Dockerfile | tail -n 1)"
SUBNETZ="$(sed -n 's/^ *- subnet: //p' docker-compose.yml)"
BEREICH="$(sed -n 's/^ *ip_range: //p' docker-compose.yml)"
CADDY_IP="$(sed -n 's/^ *ipv4_address: //p' docker-compose.yml)"
for wert in "$CADDY_BILD" "$NGINX_BILD" "$PYTHON_BILD" "$SUBNETZ" "$BEREICH" "$CADDY_IP"; do
  if [ -z "$wert" ]; then
    echo "Image, Subnetz oder Adresse nicht gefunden." >&2
    exit 1
  fi
done
# Der Client bekommt die Adresse nach der von Caddy: außerhalb des Bereichs für dynamische
# Adressen, wie die von Caddy.
CLIENT_IP="${CADDY_IP%.*}.$(( ${CADDY_IP##*.} + 1 ))"

aufraeumen() {
  docker rm --force "$NAME-caddy" "$NAME-frontend" "$NAME-backend" > /dev/null 2>&1 || true
  docker network rm "$NAME-https" "$NAME-intern" > /dev/null 2>&1 || true
}
trap aufraeumen EXIT
aufraeumen

# Echo: antwortet auf jede Anfrage mit ihren Headern als JSON (Namen klein geschrieben).
ECHO='
import http.server, json, sys
class E(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        inhalt = json.dumps({k.lower(): v for k, v in self.headers.items()}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(inhalt)))
        self.end_headers()
        self.wfile.write(inhalt)
    def log_message(self, *a):
        pass
http.server.ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), E).serve_forever()
'

# Client: eine Anfrage mit gefälschten Angaben, Ausgabe der Header, die das Echo empfing.
CLIENT='
import http.client, ssl, sys
ziel, pfad = sys.argv[1], sys.argv[2]
kopf = {"X-Forwarded-For": sys.argv[3], "X-Real-IP": sys.argv[4], "Forwarded": sys.argv[5]}
if ziel.startswith("https:"):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    v = http.client.HTTPSConnection(ziel[6:], 443, context=ctx, timeout=90)
else:
    v = http.client.HTTPConnection(ziel[5:], 80, timeout=90)
kompression = len(sys.argv) > 7 and sys.argv[7] == "1"
if kompression:
    kopf["Accept-Encoding"] = "gzip"
v.request("GET", pfad, headers=kopf)
a = v.getresponse()
erwartet = sys.argv[6].split(",") if len(sys.argv) > 6 else ["200"]
assert str(a.status) in erwartet, a.status
inhalt = a.read()
if kompression:
    # Ausgabe: gzip oder ohne; ein komprimierter Inhalt muss sich entpacken lassen.
    kodierung = a.getheader("Content-Encoding") or "ohne"
    if kodierung == "gzip":
        import gzip
        assert gzip.decompress(inhalt), "leer"
    sys.stdout.write(kodierung)
else:
    sys.stdout.write(inhalt.decode())
'

docker network create --subnet "$SUBNETZ" --ip-range "$BEREICH" "$NAME-https" > /dev/null
docker network create --internal "$NAME-intern" > /dev/null

starte_caddy() {
  docker run --detach --name "$NAME-caddy" --network "$NAME-https" --ip "$CADDY_IP" \
    --env FINANZMANAGER_RECHNERNAME=finanzen.test --env FINANZMANAGER_RECHNER_IP= \
    --env FINANZMANAGER_STANDARD_SNI=finanzen.test --env FINANZMANAGER_ZERTIFIKAT=eigene-ca \
    --volume "$PWD/betrieb/Caddyfile:/etc/caddy/Caddyfile:ro" \
    "$CADDY_BILD" > /dev/null
}

anfrage() {
  # $1 Ziel (https:finanzen.test oder http:frontend), $2 Pfad, $3 erwarteter Status (200).
  # Absender ist der Client mit fester Adresse, mit ABSENDER=dynamisch einer ohne. Mit
  # KOMPRESSION=1 bietet er gzip an und gibt statt des Inhalts die Kodierung aus (gzip, ohne).
  local i adresse=(--ip "$CLIENT_IP")
  [ "${ABSENDER:-}" != dynamisch ] || adresse=()
  for i in $(seq 1 30); do
    if docker run --rm --network "$NAME-https" "${adresse[@]}" \
      --add-host "finanzen.test:$CADDY_IP" "$PYTHON_BILD" python3 -c "$CLIENT" \
      "$1" "$2" "$FALSCH_XFF" "$FALSCH_REAL" "$FALSCH_FORWARDED" "${3:-200}" \
      "${KOMPRESSION:-0}" 2> /dev/null; then
      return 0
    fi
    sleep 1
  done
  echo "Keine Antwort von $1$2." >&2
  docker logs "$NAME-caddy" >&2 || true
  docker logs "$NAME-frontend" >&2 || true
  return 1
}

fehler_nach_hinten() {
  # $1 erwartete Status, durch Komma getrennt. Genau eine Anfrage über Caddy, ohne Wiederholung:
  # Hinten fehlt ein Dienst, die Antwort ist ein Fehler.
  if ! docker run --rm --network "$NAME-https" --ip "$CLIENT_IP" \
    --add-host "finanzen.test:$CADDY_IP" "$PYTHON_BILD" python3 -c "$CLIENT" \
    https:finanzen.test /api/echo "$FALSCH_XFF" "$FALSCH_REAL" "$FALSCH_FORWARDED" "$1" \
    > /dev/null; then
    echo "Kein Fehler nach hinten mit Status $1." >&2
    docker logs "$NAME-caddy" >&2 || true
    docker logs "$NAME-frontend" >&2 || true
    return 1
  fi
}

warte_auf_protokoll() {
  # $1 Container, $2 erweiterter regulärer Ausdruck, $3 Beschreibung für die Meldung. Wartet bis zu
  # 15 Sekunden auf eine passende Zeile, weil docker logs eine eben geschriebene Zeile nicht immer
  # sofort liefert. Bei Fehlschlag steht das ganze Protokoll des Containers in der Ausgabe.
  local i
  for i in $(seq 1 15); do
    if docker logs "$1" 2>&1 | grep -qE "$2"; then
      return 0
    fi
    sleep 1
  done
  echo "$3" >&2
  echo "Protokoll von $1:" >&2
  docker logs "$1" >&2 || true
  return 1
}

kopfwert() {
  # $1 JSON, $2 Name; leer, wenn der Header fehlt
  python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2"
}

# 1. Caddy allein: Hinter Caddy antwortet das Echo als „frontend“. Es startet wie in Compose vor
#    Caddy und ohne feste Adresse; Caddy bekommt seine feste Adresse trotzdem. X-Forwarded-For
#    enthält genau die Adresse des Clients; die gefälschte Angabe ist überschrieben, nicht ergänzt.
docker run --detach --name "$NAME-frontend" --network "$NAME-https" --network-alias frontend \
  "$PYTHON_BILD" python3 -c "$ECHO" 80 > /dev/null
starte_caddy
antwort="$(anfrage https:finanzen.test /)"
xff="$(kopfwert "$antwort" x-forwarded-for)"
echo "Caddy gibt weiter: X-Forwarded-For=$xff"
if [ "$xff" != "$CLIENT_IP" ]; then
  echo "Caddy überschreibt X-Forwarded-For nicht: „$xff“ statt „$CLIENT_IP“." >&2
  exit 1
fi
docker rm --force "$NAME-caddy" "$NAME-frontend" > /dev/null

# 2. Die ganze Kette: Caddy, nginx mit betrieb/nginx.conf, dahinter das Echo als „backend“.
docker run --detach --name "$NAME-backend" --network "$NAME-intern" --network-alias backend \
  "$PYTHON_BILD" python3 -c "$ECHO" 8000 > /dev/null
docker create --name "$NAME-frontend" --network "$NAME-intern" \
  --volume "$PWD/betrieb/nginx.conf:/etc/nginx/conf.d/default.conf:ro" "$NGINX_BILD" > /dev/null
docker network connect --alias frontend "$NAME-https" "$NAME-frontend"
docker start "$NAME-frontend" > /dev/null
starte_caddy

antwort="$(anfrage https:finanzen.test /api/echo)"
echo "Über Caddy und nginx beim Backend: $antwort"
test "$(kopfwert "$antwort" x-real-ip)" = "$CLIENT_IP"
test -z "$(kopfwert "$antwort" x-forwarded-for)"
test -z "$(kopfwert "$antwort" forwarded)"
# Die Protokolle von nginx nennen die Adresse des Clients nicht.
if docker logs "$NAME-frontend" 2>&1 | grep -F "$CLIENT_IP"; then
  echo "nginx protokolliert die Adresse des Clients." >&2
  exit 1
fi

# 2a. Komprimierung (Fachkonzept 11.1): gzip nur für /api/lizenzen und statische Dateien, nie
#     für eine andere Antwort von /api (BREACH), über Caddy wie direkt an nginx. Die statische
#     Datei ist hier die Startseite des nginx-Images.
for ziel in https:finanzen.test http:frontend; do
  for pruefung in /api/lizenzen=gzip /=gzip /api/echo=ohne /api/sitzung=ohne; do
    pfad="${pruefung%=*}"
    erwartet="${pruefung#*=}"
    kodierung="$(KOMPRESSION=1 ABSENDER=dynamisch anfrage "$ziel" "$pfad")"
    echo "Komprimierung $ziel$pfad: $kodierung"
    if [ "$kodierung" != "$erwartet" ]; then
      echo "Erwartet war „$erwartet“." >&2
      exit 1
    fi
  done
done

# 3. Direkt an nginx, an Caddy vorbei: Keine Angabe des Clients kommt beim Backend an. Im Betrieb
#    erreicht kein Gerät nginx so; der Absender hat deshalb eine andere Adresse als der Client,
#    dessen Adresse Schritt 4 in den Protokollen sucht.
antwort="$(ABSENDER=dynamisch anfrage http:frontend /api/echo)"
echo "Direkt über nginx beim Backend: $antwort"
test -z "$(kopfwert "$antwort" x-real-ip)"
test -z "$(kopfwert "$antwort" x-forwarded-for)"
test -z "$(kopfwert "$antwort" forwarded)"

# 4. Fehler nach hinten (Protokolle ohne Adressen, CLAUDE.md): Backend weg, dann Oberfläche weg,
#    dazu unverschlüsseltes HTTP und kaputtes TLS am HTTPS-Port. Danach nennt kein Protokoll
#    die Adresse des Clients oder eine der gefälschten Angaben.
#    Backend weg: nginx hat die Adresse des Backends beim Start aufgelöst und verbindet sich
#    weiter dorthin. Ob die Verbindung mit „No route to host“ scheitert (502) oder erst nach
#    proxy_connect_timeout (504, 60 s), hängt vom ARP-Cache des Containers ab; beides ist der
#    Fehler nach hinten, und beide Male steht er im Fehlerprotokoll von nginx.
#    nginx beschreibt einen Fehler beim Verbinden je nach Ursache verschieden („connect() failed
#    (113: No route to host)“, „(111: Connection refused)“, „upstream timed out (110: …)“, „no live
#    upstreams“); jede dieser Formen gilt.
docker stop "$NAME-backend" > /dev/null
fehler_nach_hinten 502,504
NGINX_VERBINDEN='while connecting to upstream|connect\(\) (to [^ ]+ )?failed|upstream timed out|no live upstreams'
warte_auf_protokoll "$NAME-frontend" "$NGINX_VERBINDEN" \
  "nginx hat den Fehler nach hinten nicht protokolliert."
#    Oberfläche weg: Caddy löst „frontend“ bei jeder Verbindung neu auf; der Name ist mit dem
#    Container verschwunden, die Antwort ist immer 502.
docker stop "$NAME-frontend" > /dev/null
fehler_nach_hinten 502
docker run --rm --network "$NAME-https" --ip "$CLIENT_IP" "$PYTHON_BILD" python3 -c '
import socket, sys
for daten in (b"GET / HTTP/1.1\r\nHost: finanzen.test\r\nX-Forwarded-For: 203.0.113.7\r\n\r\n",
              b"\x16\x03\x01\x00\x05kaputt"):
    with socket.create_connection((sys.argv[1], 443), timeout=10) as s:
        s.sendall(daten)
        try:
            s.recv(4096)
        except OSError:
            pass
' "$CADDY_IP"
# Der Fehler nach hinten steht im Protokoll von Caddy, sonst belegt der Schritt nichts.
warte_auf_protokoll "$NAME-caddy" '"logger":"http\.log\.error".*"status":502|"status":502.*"logger":"http\.log\.error"' \
  "Caddy hat den Fehler nach hinten nicht protokolliert."
protokolle="$(docker logs "$NAME-caddy" 2>&1; docker logs "$NAME-frontend" 2>&1)"
for adresse in "$CLIENT_IP" "$FALSCH_XFF" "$FALSCH_REAL" "${FALSCH_FORWARDED#for=}"; do
  if printf '%s\n' "$protokolle" | grep -F "$adresse"; then
    echo "Ein Protokoll nennt die Adresse $adresse." >&2
    exit 1
  fi
done
echo "Protokolle von Caddy und nginx ohne Adressen, auch nach Fehlern nach hinten."

echo "Adresskette geprüft: Caddy überschreibt X-Forwarded-For, nginx übernimmt nur von $CADDY_IP."
