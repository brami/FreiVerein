#!/usr/bin/env bash
# =============================================================================
#  drupal-export.sh – bisherige Drupal-Seite sichern und Inhalte auflisten
#
#  Auf dem Drupal-Server als root ausführen:
#      sudo bash drupal-export.sh                 (Drupal-Verzeichnis wird gesucht)
#      sudo bash drupal-export.sh -r /var/www/drupal
#
#  Das Skript ÄNDERT NICHTS an Drupal: Es liest nur (SELECT, mysqldump, tar).
#  Ergebnis in /root/drupal-export-<zeitstempel>/:
#
#    sicherung/          VOLLSTÄNDIGE Sicherung zum Aufbewahren – NICHT weitergeben
#                        (enthält Benutzerkonten, Passwort-Hashes, Zugangsdaten):
#      datenbank.sql.gz    kompletter Datenbank-Dump
#      dateien.tar.gz      sites/default/files (ohne erzeugte Caches)
#      dateien-privat.tar.gz  private Dateien (falls eingerichtet)
#      settings.php        Konfiguration
#    uebersicht.txt      Bericht: Seiten mit Tags und Anhängen, Adressen, Dateien, Menü
#    inhalte/            Inhalte der Seiten für die Übernahme (ohne Benutzerkonten):
#      seiten.tsv          nid, Typ, veröffentlicht, erstellt, geändert, Titel
#      adressen.tsv        Systempfad (/node/5) -> Adresse (/satzung)
#      dateien.tsv         Dateien mit Zuordnung (file_usage)
#      anhaenge.tsv        Dateien je Seite: Bild-/Dateifelder und Medien (auch privat)
#      tags.tsv            Schlagworte je Seite (bestimmen oft, wer eine Seite sieht)
#      zugriff.tsv         Zugriffsrechte je Seite (node_access, falls nicht „alle“)
#      tag-rechte.tsv      Rollen je Schlagwort (Modul permissions_by_term, falls vorhanden)
#      menue.tsv           Menüeinträge
#      weiterleitungen.tsv vorhandene Weiterleitungen (Modul "redirect")
#      node-<nid>.html     Text jeder Seite
#      dateien/            Dateien der Seiten (<fid>-<name>), auch private
#
#  Zum Weitergeben (für die Übernahme) nur:  inhalte.tar.gz (uebersicht.txt + inhalte/).
#  Es enthält auch Anhänge nicht öffentlicher Seiten (z. B. Protokolle): vertraulich behandeln.
#
#  Voraussetzungen auf dem Server: php (CLI), mysql/mariadb-Client, mysqldump, tar
# =============================================================================
set -Eeuo pipefail

DRUPAL_ROOT=""
SITE="sites/default"
while getopts ":r:s:h" opt; do
  case "$opt" in
    r) DRUPAL_ROOT="$OPTARG" ;;
    s) SITE="$OPTARG" ;;
    h) sed -n '3,33p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unbekannte Option. Hilfe: $0 -h" >&2; exit 2 ;;
  esac
done

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausführen (sudo)." >&2; exit 1; }
for t in php tar gzip; do
  command -v "$t" >/dev/null || { echo "Programm fehlt: $t" >&2; exit 1; }
done
MYSQL="$(command -v mariadb || command -v mysql || true)"
DUMP="$(command -v mariadb-dump || command -v mysqldump || true)"
[[ -n "$MYSQL" && -n "$DUMP" ]] || { echo "mysql/mariadb-Client oder mysqldump fehlt." >&2; exit 1; }

log() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }

# ----------------------------------------------------------- Drupal finden
if [[ -z "$DRUPAL_ROOT" ]]; then
  kandidat="$(find /var/www /srv /opt /home -maxdepth 5 -path '*/core/lib/Drupal.php' -print -quit 2>/dev/null || true)"
  [[ -n "$kandidat" ]] && DRUPAL_ROOT="$(dirname "$(dirname "$(dirname "$kandidat")")")"
fi
[[ -n "$DRUPAL_ROOT" && -f "$DRUPAL_ROOT/core/lib/Drupal.php" ]] \
  || { echo "Drupal nicht gefunden. Bitte mit -r <verzeichnis> angeben (das Verzeichnis mit core/)." >&2; exit 1; }
SETTINGS="$DRUPAL_ROOT/$SITE/settings.php"
[[ -f "$SETTINGS" ]] || { echo "$SETTINGS nicht gefunden (anderes Site-Verzeichnis? -s sites/<name>)." >&2; exit 1; }
VERSION="$(grep -m1 "const VERSION" "$DRUPAL_ROOT/core/lib/Drupal.php" | grep -o "'[^']*'" | tr -d "'" || true)"
log "Drupal ${VERSION:-?} in $DRUPAL_ROOT ($SITE)"

# ------------------------------------------------- Datenbank-Zugang lesen
# settings.php mit PHP auswerten (ohne Drupal zu starten)
DB_JSON="$(cd "$DRUPAL_ROOT" && php -r '
  $app_root = getcwd(); $site_path = $argv[1]; $settings = []; $config = []; $databases = [];
  $class_loader = null;
  @include $argv[1] . "/settings.php";
  $db = $databases["default"]["default"] ?? null;
  if ($db) { $db["_privat"] = $settings["file_private_path"] ?? ""; }
  echo json_encode($db);
' "$SITE" 2>/dev/null || true)"
feld() { php -r '$d = json_decode($argv[1], true); echo $d[$argv[2]] ?? "";' "$DB_JSON" "$1"; }
DRIVER="$(feld driver)"
[[ "$DRIVER" == mysql ]] || { echo "Datenbanktreiber '${DRIVER:-unbekannt}' wird nicht unterstützt (nur MySQL/MariaDB)." >&2; exit 1; }
DB_NAME="$(feld database)"; DB_PREFIX="$(feld prefix)"
PRIVAT_DIR="$(feld _privat)"
# relativ zum Drupal-Verzeichnis, wie Drupal selbst
if [[ -n "$PRIVAT_DIR" ]]; then
  [[ "$PRIVAT_DIR" == /* ]] || PRIVAT_DIR="$DRUPAL_ROOT/$PRIVAT_DIR"
  PRIVAT_DIR="$(realpath -m "$PRIVAT_DIR")"
fi

AUS="/root/drupal-export-$(date +%Y%m%d-%H%M%S)"
install -d -m 700 "$AUS" "$AUS/sicherung" "$AUS/inhalte" "$AUS/inhalte/dateien"
ZUGANG="$(mktemp)"; chmod 600 "$ZUGANG"
trap 'rm -f "$ZUGANG"' EXIT
{
  echo "[client]"
  echo "user=$(feld username)"
  echo "password=$(feld password)"
  host="$(feld host)"; port="$(feld port)"
  [[ -n "$host" ]] && echo "host=$host"
  [[ -n "$port" ]] && echo "port=$port"
  echo "default-character-set=utf8mb4"
} > "$ZUGANG"

sql() { "$MYSQL" --defaults-extra-file="$ZUGANG" --batch --raw --skip-column-names "$DB_NAME" -e "$1"; }
sql_kopf() { "$MYSQL" --defaults-extra-file="$ZUGANG" --batch --raw "$DB_NAME" -e "$1"; }
t() { printf '%s%s' "$DB_PREFIX" "$1"; }   # Tabellenname mit Präfix
gibt_tabelle() {
  [[ "$(sql "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='$(t "$1")'")" == 1 ]]
}
sql "SELECT 1" >/dev/null || { echo "Anmeldung an der Datenbank $DB_NAME fehlgeschlagen." >&2; exit 1; }
log "Datenbank: $DB_NAME (Präfix: ${DB_PREFIX:-keins})"

# ---------------------------------------------------------- 1. Sicherung
log "Sicherung der Datenbank …"
"$DUMP" --defaults-extra-file="$ZUGANG" --single-transaction --quick --routines --triggers \
        --hex-blob "$DB_NAME" | gzip -9 > "$AUS/sicherung/datenbank.sql.gz"
log "Sicherung der Dateien …"
DATEIEN_DIR="$DRUPAL_ROOT/$SITE/files"
if [[ -d "$DATEIEN_DIR" ]]; then
  tar -czf "$AUS/sicherung/dateien.tar.gz" -C "$DRUPAL_ROOT/$SITE" \
      --exclude='files/css' --exclude='files/js' --exclude='files/php' --exclude='files/styles' files
fi
if [[ -n "$PRIVAT_DIR" && -d "$PRIVAT_DIR" ]]; then
  log "Sicherung der privaten Dateien ($PRIVAT_DIR) …"
  tar -czf "$AUS/sicherung/dateien-privat.tar.gz" -C "$(dirname "$PRIVAT_DIR")" "$(basename "$PRIVAT_DIR")"
fi
cp -p "$SETTINGS" "$AUS/sicherung/settings.php"
chmod -R go-rwx "$AUS/sicherung"

# --------------------------------------------------- 2. Inhalte auflisten
log "Inhalte auslesen (nur lesend) …"
sql_kopf "SELECT nid, type AS typ, status AS veroeffentlicht,
                 FROM_UNIXTIME(created) AS erstellt, FROM_UNIXTIME(changed) AS geaendert, title AS titel
          FROM $(t node_field_data) WHERE default_langcode = 1 ORDER BY created" > "$AUS/inhalte/seiten.tsv"

if gibt_tabelle path_alias; then
  sql_kopf "SELECT path AS systempfad, alias AS adresse, status FROM $(t path_alias) ORDER BY path" \
    > "$AUS/inhalte/adressen.tsv"
fi
if gibt_tabelle redirect; then
  sql_kopf "SELECT redirect_source__path AS von, redirect_redirect__uri AS nach, status_code
            FROM $(t redirect)" > "$AUS/inhalte/weiterleitungen.tsv"
fi
if gibt_tabelle menu_link_content_data; then
  sql_kopf "SELECT menu_name AS menue, title AS titel, link__uri AS ziel, enabled AS aktiv, weight AS reihenfolge
            FROM $(t menu_link_content_data) ORDER BY menu_name, weight" > "$AUS/inhalte/menue.tsv"
fi
sql_kopf "SELECT f.fid, f.filename AS dateiname, f.uri, f.filemime AS typ, f.filesize AS bytes,
                 u.type AS verwendet_von, u.id AS nid
          FROM $(t file_managed) f LEFT JOIN $(t file_usage) u ON u.fid = f.fid
          ORDER BY u.id, f.fid" > "$AUS/inhalte/dateien.tsv"

# Text jeder Seite
anzahl_texte=0
if gibt_tabelle node__body; then
  for nid in $(sql "SELECT entity_id FROM $(t node__body) WHERE deleted = 0 AND delta = 0"); do
    sql "SELECT body_value FROM $(t node__body) WHERE entity_id = $nid AND deleted = 0 AND delta = 0 LIMIT 1" \
      > "$AUS/inhalte/node-$nid.html"
    anzahl_texte=$((anzahl_texte + 1))
  done
fi

# Zieltyp eines Feldes (file, media, taxonomy_term …) aus der Feld-Konfiguration
zieltyp() {   # $1 = entity (node/media), $2 = Feldname
  sql "SELECT data FROM $(t config) WHERE name = 'field.storage.$1.$2'" 2>/dev/null \
    | grep -o 'target_type";s:[0-9]*:"[a-z_]*"' | head -1 | sed 's/.*:"\([a-z_]*\)"$/\1/'
}
# Referenzfelder einer Entität: Tabellen <entity>__field_* mit Spalte <feld>_target_id
referenzfelder() {   # $1 = entity
  sql "SELECT c.table_name FROM information_schema.columns c WHERE c.table_schema = DATABASE()
       AND c.table_name LIKE '$(t "$1__")field\\_%'
       AND c.column_name = CONCAT(SUBSTRING(c.table_name, $(( ${#DB_PREFIX} + ${#1} + 3 ))), '_target_id')" \
    | sed "s/^$(t "$1__")//"
}

# Dateien je Seite: Bild-/Dateifelder direkt, Medien über deren Dateifeld; Tags je Seite
printf 'nid\tfeld\tdelta\tfid\tdateiname\turi\ttyp\tbytes\n' > "$AUS/inhalte/anhaenge.tsv"
printf 'nid\tfeld\ttid\tname\n' > "$AUS/inhalte/tags.tsv"
MEDIA_DATEI=""     # UNION der Medien-Dateifelder: media_id -> fid
if gibt_tabelle media_field_data; then
  for mf in $(referenzfelder media); do
    [[ "$(zieltyp media "$mf")" == file ]] || continue
    MEDIA_DATEI+="${MEDIA_DATEI:+ UNION ALL }SELECT entity_id AS mid, ${mf}_target_id AS fid FROM $(t "media__$mf") WHERE deleted = 0"
  done
fi
for nf in $(referenzfelder node); do
  case "$(zieltyp node "$nf")" in
    file)
      sql "SELECT n.entity_id, '$nf', n.delta, f.fid, f.filename, f.uri, f.filemime, f.filesize
           FROM $(t "node__$nf") n JOIN $(t file_managed) f ON f.fid = n.${nf}_target_id
           WHERE n.deleted = 0" >> "$AUS/inhalte/anhaenge.tsv" ;;
    media)
      [[ -n "$MEDIA_DATEI" ]] || continue
      sql "SELECT n.entity_id, '$nf', n.delta, f.fid, f.filename, f.uri, f.filemime, f.filesize
           FROM $(t "node__$nf") n JOIN ($MEDIA_DATEI) m ON m.mid = n.${nf}_target_id
           JOIN $(t file_managed) f ON f.fid = m.fid WHERE n.deleted = 0" >> "$AUS/inhalte/anhaenge.tsv" ;;
    taxonomy_term)
      sql "SELECT n.entity_id, '$nf', t.tid, t.name FROM $(t "node__$nf") n
           JOIN $(t taxonomy_term_field_data) t ON t.tid = n.${nf}_target_id AND t.default_langcode = 1
           WHERE n.deleted = 0" >> "$AUS/inhalte/tags.tsv" ;;
  esac
done
if gibt_tabelle node_access; then
  sql_kopf "SELECT nid, langcode, realm, gid, grant_view FROM $(t node_access)
            WHERE NOT (nid = 0 AND realm = 'all') ORDER BY nid, realm, gid" > "$AUS/inhalte/zugriff.tsv"
fi
if gibt_tabelle permissions_by_term_role; then
  sql_kopf "SELECT r.tid, t.name, r.rid FROM $(t permissions_by_term_role) r
            LEFT JOIN $(t taxonomy_term_field_data) t ON t.tid = r.tid AND t.default_langcode = 1
            ORDER BY t.name, r.rid" > "$AUS/inhalte/tag-rechte.tsv"
fi

# Dateien der Seiten kopieren: Anhänge (auch private) und sonst von Seiten verwendete
anzahl_dateien=0; fehlend=()
while IFS=$'\t' read -r fid uri; do
  case "$uri" in
    public://*)  quelle="$DATEIEN_DIR/${uri#public://}" ;;
    private://*) [[ -n "$PRIVAT_DIR" ]] || { fehlend+=("$uri (privater Pfad unbekannt)"); continue; }
                 quelle="$PRIVAT_DIR/${uri#private://}" ;;
    *) continue ;;
  esac
  [[ -f "$quelle" ]] || { fehlend+=("$uri"); continue; }
  cp -p "$quelle" "$AUS/inhalte/dateien/$fid-$(basename "$quelle")"
  anzahl_dateien=$((anzahl_dateien + 1))
done < <({ tail -n +2 "$AUS/inhalte/anhaenge.tsv" | cut -f4,6
           sql "SELECT DISTINCT f.fid, f.uri FROM $(t file_managed) f
                JOIN $(t file_usage) u ON u.fid = f.fid WHERE u.type = 'node'"; } | sort -u)

# -------------------------------------------------------------- 3. Bericht
{
  echo "Drupal-Export $(date '+%F %T') – Drupal ${VERSION:-?}, Datenbank $DB_NAME"
  echo
  echo "== Seiten nach Typ (veröffentlicht/gesamt)"
  sql "SELECT type, SUM(status), COUNT(*) FROM $(t node_field_data) WHERE default_langcode=1 GROUP BY type" \
    | awk -F'\t' '{printf "  %-20s %s/%s\n", $1, $2, $3}'
  echo
  echo "== Alle Seiten"
  echo "  (veröffentlicht heißt nicht: für alle sichtbar – siehe Tags und zugriff.tsv)"
  sql "SELECT n.nid, n.type, IF(n.status=1,'veröff.','ENTWURF'), DATE(FROM_UNIXTIME(n.created)), n.title
       FROM $(t node_field_data) n WHERE n.default_langcode=1 ORDER BY n.created" \
    | while IFS=$'\t' read -r nid typ st datum titel; do
        printf '  %5s  %-8s %-8s %s  %s\n' "$nid" "$typ" "$st" "$datum" "$titel"
        tg="$(awk -F'\t' -v n="$nid" 'NR>1 && $1==n {printf "%s%s", s, $4; s=", "}' "$AUS/inhalte/tags.tsv")"
        [[ -n "$tg" ]] && printf '         Tags:   %s\n' "$tg"
        awk -F'\t' -v n="$nid" 'NR>1 && $1==n {printf "         Anhang: %s (%s)\n", $5, $2}' \
          "$AUS/inhalte/anhaenge.tsv"
      done
  if [[ -f "$AUS/inhalte/adressen.tsv" ]]; then
    echo
    echo "== Adressen (für Weiterleitungen)"
    tail -n +2 "$AUS/inhalte/adressen.tsv" | awk -F'\t' '{printf "  %-20s -> %s\n", $1, $2}'
  fi
  if [[ -f "$AUS/inhalte/menue.tsv" ]]; then
    echo
    echo "== Menü"
    tail -n +2 "$AUS/inhalte/menue.tsv" | awk -F'\t' '{printf "  %-12s %-30s %s\n", $1, $2, $3}'
  fi
  echo
  echo "== Felder an Seiten (Tabellen node__*)"
  sql "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()
       AND table_name LIKE '$(t node__)%' ORDER BY table_name" | sed 's/^/  /'
  echo
  if [[ -f "$AUS/inhalte/tag-rechte.tsv" ]]; then
    echo
    echo "== Rollen je Tag (permissions_by_term)"
    tail -n +2 "$AUS/inhalte/tag-rechte.tsv" | awk -F'\t' '{printf "  %-20s %s\n", $2, $3}'
  fi
  if [[ -f "$AUS/inhalte/zugriff.tsv" ]]; then
    echo
    echo "== Zugriffsregeln (node_access): $(tail -n +2 "$AUS/inhalte/zugriff.tsv" | wc -l) Einträge, Bereiche:" \
         "$(tail -n +2 "$AUS/inhalte/zugriff.tsv" | cut -f3 | sort -u | tr '\n' ' ')"
  fi
  echo
  echo "== Dateien: $(tail -n +2 "$AUS/inhalte/dateien.tsv" | cut -f1 | sort -u | wc -l) insgesamt, $anzahl_dateien von Seiten kopiert"
  echo "== Privater Dateipfad: ${PRIVAT_DIR:-nicht eingerichtet}"
  for f in "${fehlend[@]}"; do echo "   FEHLT: $f"; done
  echo "== Texte:   $anzahl_texte"
  echo "== Benutzerkonten in Drupal: $(sql "SELECT COUNT(*) FROM $(t users_field_data) WHERE uid > 0" 2>/dev/null || echo '?') (werden NICHT exportiert)"
} > "$AUS/uebersicht.txt"

tar -czf "$AUS/inhalte.tar.gz" -C "$AUS" uebersicht.txt inhalte
chmod -R go-rwx "$AUS"

cat "$AUS/uebersicht.txt"
echo
log "Fertig: $AUS"
log "  sicherung/        vollständige Sicherung – aufbewahren, NICHT weitergeben"
log "  inhalte.tar.gz    Inhalte + Übersicht – für die Übernahme (vertraulich: auch nicht öffentliche Anhänge)"
log "Größen: $(du -sh "$AUS/sicherung" | cut -f1) Sicherung, $(du -sh "$AUS/inhalte.tar.gz" | cut -f1) Inhalte"
