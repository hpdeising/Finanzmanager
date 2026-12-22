# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Einmalcode für die Einrichtung des Haushalts (Fachkonzept 11.1, 11.2). Bis der Haushalt
# eingerichtet ist, könnte ihn jeder einrichten, der die Oberfläche erreicht, etwa ein anderes
# Gerät im Heimnetz. Deshalb fragt die Oberfläche nach diesem Code. Er steht in der .env neben
# den Passwörtern der Datenbank; die Skripte zeigen ihn nur im Terminal an. Mit der
# Einrichtung verfällt er: Danach nimmt der Server keine weitere an.
#
# Eingebunden von installer/gemeinsam/installieren.sh und ausprobieren.sh; nur POSIX sh.

# Neuer Code: zwölf Zeichen aus 32 ohne 0, 1, I und O (60 Bit), in drei Gruppen zu vier.
neuer_einmalcode() {
    roh="$(LC_ALL=C tr -dc 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789' < /dev/urandom | head -c 12)"
    [ "${#roh}" -eq 12 ] || return 1
    printf '%s\n' "$roh" | sed 's/^\(....\)\(....\)\(....\)$/\1-\2-\3/'
}

# Code der Installation wie in docker-compose.yml: aus der Umgebung, sonst die letzte Zeile der
# .env; leer, wenn es keinen gibt.
einmalcode_der_installation() {
    if [ -n "${FINANZMANAGER_EINMALCODE:-}" ]; then
        printf '%s\n' "$FINANZMANAGER_EINMALCODE"
    elif [ -f .env ]; then
        sed -n 's/^FINANZMANAGER_EINMALCODE=//p' .env | tail -n 1
    fi
}

# Ob der Haushalt der laufenden Installation schon eingerichtet ist: ja, nein oder unbekannt.
# Das Backend sagt es ohne Anmeldung (/api/sitzung). Gefragt wird im Container, damit weder Port
# noch Zertifikat stören; die Standardeingabe bleibt für die Rückfragen des Skripts.
haushalt_eingerichtet() {
    case "$(docker compose exec -T backend python -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/sitzung", timeout=10))["eingerichtet"])' 2> /dev/null < /dev/null || true)" in
        True) echo ja ;;
        False) echo nein ;;
        *) echo unbekannt ;;
    esac
}

zeige_einmalcode() {
    echo "Einmalcode für die Einrichtung des Haushalts: $1"
    echo "Die Oberfläche fragt danach, bis der Haushalt eingerichtet ist. Gib ihn nicht weiter."
}
