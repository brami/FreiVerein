"""Strukturprüfungen für das Installationsskript (ergänzend zu shellcheck).

shellcheck kann nicht erkennen, wenn das Skript auf dem Server eine Funktion aufruft,
die nur im eingebetteten Befehl fv-web-update definiert ist – genau so ein Fehler
hätte einmal die Erstinstallation abgebrochen.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

SKRIPT = Path(__file__).resolve().parent.parent / "deploy" / "setup-server-fv-web.sh"
TEXT = SKRIPT.read_text()


def zwischen(text, start, ende):
    return text.split(start, 1)[1].split(ende, 1)[0]


REMOTE = zwischen(TEXT, "REMOTE_SCRIPT=$(cat <<'REMOTE'\n", "\nREMOTE\n)")
UPDATE = zwischen(REMOTE, "<<'UPDATE'\n", "\nUPDATE\n")
BACKUP = zwischen(REMOTE, "<<'BACKUP'\n", "\nBACKUP\n")
RESTORE = zwischen(REMOTE, "<<'RESTORE'\n", "\nRESTORE\n")
# Server-Skript ohne die eingebetteten Programme
REMOTE_SELBST = REMOTE
for teil in (UPDATE, BACKUP, RESTORE):
    REMOTE_SELBST = REMOTE_SELBST.replace(teil, "")


def funktionen(text):
    return set(re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\(\)\s*\{", text, re.M))


def test_syntax():
    for name, text in [("Skript", TEXT), ("fv-web-update", UPDATE)]:
        r = subprocess.run(["bash", "-n"], input=text, text=True, capture_output=True)
        assert r.returncode == 0, (name, r.stderr)


def test_server_skript_ruft_keine_funktionen_von_fv_web_update_auf():
    nur_im_update = funktionen(UPDATE) - funktionen(REMOTE_SELBST)
    for name in sorted(nur_im_update):
        # nur Aufrufe am Anfang eines Befehls (nicht z. B. "ufw status")
        befehl = rf"(^\s*|[;&|(]\s*|\b(then|do|else)\s+){name}(\s|;|$)"
        assert not re.search(befehl, REMOTE_SELBST, re.M), \
            f"{name} ist nur in fv-web-update definiert, wird aber im Server-Skript aufgerufen"


def test_alle_phasen_definiert():
    aufrufe = set(re.findall(r"^\s+\w+\)\s+(phase_\w+) ;;", REMOTE_SELBST, re.M))
    assert aufrufe and aufrufe <= funktionen(REMOTE_SELBST)


@pytest.mark.parametrize("paket", ["git", "postgresql", "caddy", "python3-venv", "restic"])
def test_benoetigte_pakete(paket):
    pakete = zwischen(REMOTE_SELBST, "apt_install ca-certificates", "\n  log ")
    assert re.search(rf"\b{re.escape(paket)}\b", pakete), f"Paket {paket} wird nicht installiert"


def test_update_braucht_git_und_holt_per_git():
    assert "git -C \"$WORK\" fetch" in UPDATE


def _funktion(text, name):
    """Quelltext einer Bash-Funktion: vom Kopf bis zur nächsten Funktionsdefinition
    (Heredocs wie die Caddy-Konfiguration enthalten selbst "}" am Zeilenanfang)."""
    m = re.search(rf"^{name}\(\) \{{", text, re.M)
    assert m, name
    weiter = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\(\) \{", re.M).search(text, m.end())
    return text[m.start():weiter.start() if weiter else len(text)]


def _caddy_funktionen(tmp_path):
    text = (_funktion(UPDATE, "wartungsseite") + _funktion(UPDATE, "write_caddyfile")
            + _funktion(UPDATE, "proxy_eintrag"))
    # in eine Sandbox umlenken: Zielpfade, Dienstverwaltung, Besitzrechte
    return (text.replace("/etc/caddy/Caddyfile", str(tmp_path / "Caddyfile"))
                .replace("/etc/fv-web/proxy-caddy.txt", str(tmp_path / "proxy-caddy.txt"))
                .replace("install -d -o root -g root -m 755", "install -d -m 755"))


@pytest.mark.skipif(subprocess.run(["which", "caddy"], capture_output=True).returncode != 0,
                    reason="caddy nicht installiert")
@pytest.mark.parametrize("mail", [False, True])
@pytest.mark.parametrize("modus", ["app", "platzhalter"])
def test_caddyfile_gueltig_und_mit_wartungsseite(tmp_path, modus, mail):
    """Die von fv-web-update erzeugte Caddy-Konfiguration ist gültig (echtes caddy validate);
    im Anwendungsbetrieb zeigt sie bei 502/503/504 die Wartungsseite."""
    funktionen_text = _caddy_funktionen(tmp_path)
    skript = f"""
set -euo pipefail
DATA={tmp_path}/data; DOMAIN=foerderverein.example; WITH_WWW=1; ACME_EMAIL=a@example.org
MAIL_HOST={"mail.foerderverein.example" if mail else '""'}; MAIL_WEB={"mta-sts.foerderverein.example" if mail else '""'}
ZUSATZ_DOMAINS={'"xn--frderverein-yrc.example kurz.example"' if mail else '""'}; WEB_PROXY=""
log() {{ echo "$*"; }}
systemctl() {{ :; }}
{funktionen_text}
write_caddyfile {modus}
"""
    r = subprocess.run(["bash", "-c", skript], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    caddyfile = (tmp_path / "Caddyfile").read_text()
    v = subprocess.run(["caddy", "validate", "--adapter", "caddyfile",
                        "--config", str(tmp_path / "Caddyfile")], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr
    if modus == "app":
        assert "handle_errors" in caddyfile and "/var/lib/fv-web/wartung" in caddyfile
        seite = (tmp_path / "data" / "wartung" / "index.html").read_text()
        assert "wird gerade aktualisiert" in seite
    else:
        assert "handle_errors" not in caddyfile
    assert "@@VERTRAUEN@@" not in caddyfile and "trusted_proxies" not in caddyfile
    if mail:
        assert "http://mail.foerderverein.example {" in caddyfile
        assert "/var/lib/fv-mail/acme" in caddyfile
        assert "mta-sts.foerderverein.example {" in caddyfile
        assert ("/.well-known/autoconfig/*" in caddyfile) == (modus == "app")
        # weitere Domains (mit und ohne www) leiten auf die Hauptdomain um
        assert "xn--frderverein-yrc.example, www.xn--frderverein-yrc.example {" in caddyfile
        assert "kurz.example, www.kurz.example {" in caddyfile
    else:
        assert "fv-mail" not in caddyfile


@pytest.mark.skipif(subprocess.run(["which", "caddy"], capture_output=True).returncode != 0,
                    reason="caddy nicht installiert")
def test_caddyfile_hinter_reverse_proxy(tmp_path):
    """-x: Caddy spricht nur HTTP, glaubt dem Proxy die X-Forwarded-Kopfzeilen; der Eintrag
    für den Proxy enthält alle Namen und ist selbst gültige Caddy-Konfiguration."""
    skript = f"""
set -euo pipefail
DATA={tmp_path}/data; DOMAIN=foerderverein.example; WITH_WWW=1; ACME_EMAIL=a@example.org
MAIL_HOST=mail.foerderverein.example; MAIL_WEB=mta-sts.foerderverein.example
ZUSATZ_DOMAINS="kurz.example"; WEB_PROXY=10.10.2.10
log() {{ echo "$*"; }}
systemctl() {{ :; }}
{_caddy_funktionen(tmp_path)}
write_caddyfile app
"""
    r = subprocess.run(["bash", "-c", skript], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    caddyfile = (tmp_path / "Caddyfile").read_text()
    v = subprocess.run(["caddy", "validate", "--adapter", "caddyfile",
                        "--config", str(tmp_path / "Caddyfile")], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr
    assert "trusted_proxies 10.10.2.10/32" in caddyfile
    assert "@@VERTRAUEN@@" not in caddyfile
    assert "email" not in caddyfile                         # kein eigenes Zertifikat
    # jeder Website-Block nur HTTP
    for zeile in caddyfile.splitlines():
        if zeile.endswith("{") and not zeile.startswith(("\t", " ", "(", "{", "#")) \
                and "." in zeile:
            assert zeile.startswith("http://"), zeile
    assert "http://foerderverein.example {" in caddyfile
    assert "http://www.foerderverein.example {" in caddyfile
    assert "http://kurz.example, http://www.kurz.example {" in caddyfile
    assert "http://mta-sts.foerderverein.example {" in caddyfile
    eintrag = (tmp_path / "proxy-caddy.txt").read_text()
    assert ("foerderverein.example, www.foerderverein.example, kurz.example, www.kurz.example, "
            "mta-sts.foerderverein.example {") in eintrag
    assert "http://mail.foerderverein.example {" in eintrag and ":80" in eintrag
    v = subprocess.run(["caddy", "validate", "--adapter", "caddyfile",
                        "--config", str(tmp_path / "proxy-caddy.txt")], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr


def test_proxy_modus_firewall_und_status():
    werkzeug = zwischen(REMOTE, "phase_tool() {\n", "# --------------------------------------------------------------- Phase app")
    assert 'ufw allow proto tcp from "$WEB_PROXY" to any port 80' in werkzeug
    assert "if [[ -n \"$DOMAIN\" && -z \"$WEB_PROXY\" ]]" in _heredoc(REMOTE, "STATUS")
    assert '[[ -n "$PUBLIC_IP" ]] && ip4="$PUBLIC_IP"' in MAIL


def test_absender_ip_proxy_stufen():
    """Hinter -x kommen zwei Einträge in X-Forwarded-For an (Proxy + Caddy hier), sonst einer.
    Ohne die Angabe verweigert allauth jede Anmeldung (REMOTE_ADDR am Unix-Socket leer)."""
    werkzeug = zwischen(REMOTE, "phase_tool() {\n", "# --------------------------------------------------------------- Phase app")
    assert 'set_kv "$ENVF" FV_TRUSTED_PROXY_COUNT "$proxys"' in werkzeug
    assert '[[ -n "$WEB_PROXY" ]] && proxys=2' in werkzeug


def test_eigene_mail_adresse_hinter_nat():
    """-J: Mail über eine eigene öffentliche IPv4, Webseite (mta-sts., weitere Domains)
    über -I; Prüfung der ausgehenden Adresse (SNAT) hinter NAT."""
    assert '[[ -n "$MAIL_IP" ]] && ip4="$MAIL_IP"' in MAIL
    assert MAIL.index('webip="$ip4"') < MAIL.index('[[ -n "$MAIL_IP" ]] && ip4="$MAIL_IP"')
    assert 'set_kv "$MENV" WEB_IPV4 "$webip"' in MAIL
    assert 'dns_a A "mta-sts.$MAIL_DOMAIN" | grep -qx "$webip"' in MAIL
    assert "myip.opendns.com" in MAIL and "SNAT" in MAIL
    fvmail = _heredoc(REMOTE, "FVMAIL")
    assert 'web="$(getkv WEB_IPV4)"; web="${web:-$ip4}"' in fvmail
    assert "mta-sts.$DOMAIN.            A      $web" in fvmail
    assert "$z.          A      $web" in fvmail
    assert "$HOST.                      A      $ip4" in fvmail


# ------------------------------------------------------------- Mailserver (-M)

def _heredoc(text, marke):
    m = re.search(rf"<<'{marke}'\n(.*?)\n{marke}\n", text, re.S)
    assert m, marke
    return m.group(1)


MAIL = zwischen(REMOTE, "phase_mail() {\n", "# ------------------------------------------------------------ Phase summary")


def test_mail_phase_eingebunden():
    assert "M) WITH_MAIL=1" in TEXT and "P) POSTMASTER=" in TEXT
    assert "mail)    phase_mail ;;" in REMOTE
    assert 'run_remote mail <<<"$REMOTE_SCRIPT"' in TEXT
    for paket in ("exim4-daemon-heavy", "dovecot-pgsql", "dovecot-sieve", "dovecot-lmtpd",
                  "dovecot-managesieved", "rspamd", "redis-server", "unbound", "certbot"):
        assert paket in MAIL, paket


def test_mail_rechte_in_update_und_phase_gleich():
    """Die Leserechte auf die Sichten stehen in fv-web-update und in phase_mail gleich."""
    rechte = _heredoc(_funktion(REMOTE, "mail_rechte_sql"), "SQL")
    assert rechte in UPDATE
    for sicht in ("dovecot_benutzer", "exim_adressen", "exim_verteiler", "exim_absender",
                  "exim_plus_gesperrt", "mail_archive"):
        assert sicht in rechte


def test_datensicherung_mit_postfaechern():
    assert "/var/vmail" in BACKUP and "/etc/fv-mail" in BACKUP


def test_mail_konfigurationen_ohne_platzhalterreste():
    for marke in ("EXIM", "DOVECOT", "FILTER"):
        text = _heredoc(MAIL, marke)
        assert set(re.findall(r"@[A-Z_]+@", text)) <= {"@DOMAIN@", "@HOST@", "@VMAIL_UID@",
                                                         "@QUOTA@", "@LISTEN@", "@ZUSATZ@"}, marke
    dovecot = _heredoc(MAIL, "DOVECOT")
    assert "dovecot_config_version = 2.4" in dovecot
    assert "passwort IS NOT NULL" in dovecot          # Postfach ohne Passwort: Zustellung ja, Anmeldung nein
    assert "autoexpunge = 90d" in dovecot


def test_fv_mail_werkzeug_shellcheck(tmp_path):
    datei = tmp_path / "fv-mail"
    datei.write_text(_heredoc(MAIL, "FVMAIL"))
    r = subprocess.run(["bash", "-n", str(datei)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    if subprocess.run(["which", "shellcheck"], capture_output=True).returncode == 0:
        r = subprocess.run(["shellcheck", "-S", "warning", "-s", "bash", str(datei)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout


EXIM_DA = subprocess.run(["which", "exim"], capture_output=True).returncode == 0


def _exim_konfig(tmp_path, zusatz=""):
    makros = tmp_path / "fv-makros.conf"
    makros.write_text("FV_DOMAIN = verein.example\nFV_HOST = mail.verein.example\n"
                      "FV_DKIM_SELEKTOR = fv2026\nFV_SRS_GEHEIMNIS = geheim\n"
                      f"FV_ZUSATZ = {zusatz}\n")
    konfig = tmp_path / "exim4.conf"
    konfig.write_text(_heredoc(MAIL, "EXIM").replace("/etc/exim4/fv-makros.conf", str(makros)))
    return konfig


@pytest.mark.skipif(not EXIM_DA, reason="exim nicht installiert")
def test_exim_konfiguration_gueltig(tmp_path):
    konfig = _exim_konfig(tmp_path)
    r = subprocess.run(["exim", "-C", str(konfig), "-bV"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    # SRS hin und zurück mit dem Geheimnis aus den Makros
    r = subprocess.run(["exim", "-C", str(konfig), "-be",
                        "${if inbound_srs{${local_part:${srs_encode{geheim}{a@b.example}{verein.example}}}}"
                        "{geheim}{$srs_recipient}{nein}}"], capture_output=True, text=True)
    assert r.stdout.strip() == "a@b.example", r.stdout + r.stderr


@pytest.mark.skipif(not EXIM_DA, reason="exim nicht installiert")
@pytest.mark.parametrize("zusatz", ["", "kurz.example : xn--frderverein-yrc.example"])
def test_exim_relay_und_anmeldung(tmp_path, zusatz):
    """Ohne Datenbank prüfbar: kein offenes Relay; Mailprogramm-Ports nur mit Anmeldung;
    weitere Domains (-A) gelten als eigene, Archiv bleibt auch dort gesperrt."""
    konfig = _exim_konfig(tmp_path, zusatz)

    def sitzung(port, ziel):
        r = subprocess.run(["exim", "-C", str(konfig), "-bh", "192.0.2.10", "-oMi", f"192.0.2.1.{port}"],
                           input=f"HELO t.example\r\nMAIL FROM:<x@extern.example>\r\nRCPT TO:<{ziel}>\r\nQUIT\r\n",
                           capture_output=True, text=True)
        return [z for z in r.stdout.splitlines() if re.match(r"^\d{3} ", z)]

    assert "550 Weiterleitung nicht erlaubt" in sitzung(25, "a@anders.example")
    assert "550 Bitte zuerst anmelden" in sitzung(587, "a@anders.example")
    assert "550 Unbekannte Adresse" in sitzung(25, "fv-archiv+vorstand@verein.example")
    if zusatz:
        assert "550 Weiterleitung nicht erlaubt" not in sitzung(25, "vera@kurz.example")
        assert "550 Unbekannte Adresse" in sitzung(25, "fv-archiv+vorstand@kurz.example")
    else:
        assert "550 Weiterleitung nicht erlaubt" in sitzung(25, "vera@kurz.example")


@pytest.mark.skipif(subprocess.run(["which", "rspamadm"], capture_output=True).returncode != 0,
                    reason="rspamd nicht installiert")
def test_rspamd_force_actions_syntax(tmp_path):
    datei = tmp_path / "force_actions.conf"
    m = re.search(r"cat > /etc/rspamd/local.d/force_actions.conf <<'RSPAMD'\n(.*?)\nRSPAMD\n", MAIL, re.S)
    assert m
    datei.write_text(m.group(1))
    assert 'action = "reject"' in m.group(1) and "MIME_BAD_EXTENSION" in m.group(1)


# ------------------------------------------------------- Einstellungsdatei (-f)

def _aufruf(tmp_path, *argumente, umgebung=None):
    """Skript mit einem ssh, das immer scheitert: läuft bis zur Verbindung, d. h.
    Optionen, Einstellungsdatei und Prüfungen werden echt ausgeführt."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "ssh").write_text("#!/bin/sh\nexit 255\n")
    (bindir / "ssh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "MAIL_HOST"}
    env.update({"PATH": f"{bindir}:{os.environ['PATH']}", **(umgebung or {})})
    return subprocess.run(["bash", str(SKRIPT), *argumente, "-y"], cwd=tmp_path,
                          capture_output=True, text=True, env=env)


def _werte(datei):
    return dict(re.findall(r'^([A-Z_]+)="(.*)"$', datei.read_text(), re.M))


PUNY = "förderverein.example".encode("idna").decode()   # xn--frderverein-rfb.example


def test_einstellungsdatei_merkt_sich_optionen(tmp_path):
    datei = tmp_path / "kreuzau.env"
    _aufruf(tmp_path, "-f", str(datei), "-H", "203.0.113.10", "-d", "verein.example",
            "-W", "-M", "-P", "betreuung@example.org", "-B", "sftp://u@h:23/fv")
    w = _werte(datei)
    assert w["SERVER"] == "203.0.113.10" and w["DOMAIN"] == "verein.example"
    assert w["WITH_WWW"] == "1" and w["WITH_MAIL"] == "1"
    assert w["POSTMASTER"] == "betreuung@example.org" and w["BACKUP_REPO"] == "sftp://u@h:23/fv"
    assert w["MAIL_HOST"] == ""                     # Standard mail.<domain> wird nicht festgeschrieben
    # weitere Domains: mehrfach, Umlaut als Punycode, ohne Doppelte, kommen dazu
    r = _aufruf(tmp_path, "-f", str(datei), "-A", "Förderverein.example", "-A", "kurz.example",
                "-A", "kurz.example")
    assert _werte(datei)["ZUSATZ_DOMAINS"] == f"{PUNY} kurz.example"
    _aufruf(tmp_path, "-f", str(datei), "-A", "noch.example")
    assert _werte(datei)["ZUSATZ_DOMAINS"] == f"{PUNY} kurz.example noch.example"
    # Proxy-Modus wird gespeichert, ungültige Adressen abgelehnt
    _aufruf(tmp_path, "-f", str(datei), "-x", "10.10.2.10", "-I", "5.9.152.26", "-J", "198.51.100.25")
    w = _werte(datei)
    assert w["WEB_PROXY"] == "10.10.2.10" and w["PUBLIC_IP"] == "5.9.152.26"
    assert w["MAIL_IP"] == "198.51.100.25"
    r = _aufruf(tmp_path, "-f", str(datei), "-J", "mail.example")
    assert r.returncode == 2 and "MAIL_IP muss eine IPv4-Adresse sein" in r.stderr
    r = _aufruf(tmp_path, "-f", str(datei), "-x", "proxy.example")
    assert r.returncode == 2 and "WEB_PROXY muss eine IPv4-Adresse sein" in r.stderr
    r = _aufruf(tmp_path, "-f", str(datei), "-A", "verein.example")
    assert r.returncode == 2 and "gleich der Domain" in r.stderr
    datei.write_text(datei.read_text().replace(" noch.example", ""))
    # reine Mail-Domains (-D): eigene Liste, Umlaut als Punycode, nicht doppelt zu -A
    r = _aufruf(tmp_path, "-f", str(datei), "-D", "bramer.example", "-D", "kurz.example",
                "-D", "Bramer.example")
    w = _werte(datei)
    assert w["MAIL_DOMAINS"] == "bramer.example" and w["ZUSATZ_DOMAINS"] == f"{PUNY} kurz.example"
    assert "schon Zusatzdomain (-A)" in r.stdout
    r = _aufruf(tmp_path, "-f", str(datei), "-D", "verein.example")
    assert r.returncode == 2 and "gleich der Domain" in r.stderr
    # später nur -U: nichts geht verloren, Datei bleibt gleich
    vorher = datei.read_text()
    r = _aufruf(tmp_path, "-f", str(datei), "-U")
    assert datei.read_text() == vorher
    assert "Einstellungen aktualisiert" not in r.stdout
    # Änderung per Option wird gemeldet und gespeichert
    r = _aufruf(tmp_path, "-f", str(datei), "-X", "smtp.verein.example")
    assert 'geändert: MAIL_HOST "" → "smtp.verein.example"' in r.stdout
    assert _werte(datei)["MAIL_HOST"] == "smtp.verein.example"
    # -c ändert die Datei nicht
    vorher = datei.read_text()
    _aufruf(tmp_path, "-f", str(datei), "-t", "UTC", "-c")
    assert datei.read_text() == vorher


def test_einstellungsdatei_wird_geprueft(tmp_path):
    datei = tmp_path / "x.env"
    datei.write_text('SERVER="203.0.113.10"\nDOMAIN="verein.example"\nWITH_WWW="ja"\n')
    r = _aufruf(tmp_path, "-f", str(datei))
    assert r.returncode == 2 and "WITH_WWW muss 0 oder 1 sein" in r.stderr
    datei.write_text('SERVER="203.0.113.10"\nDOMAIN="verein.example"\nRM="$(rm -rf /)"\n')
    r = _aufruf(tmp_path, "-f", str(datei))
    assert r.returncode == 2 and "unbekannte Einstellung RM" in r.stderr
    datei.write_text('SERVER="203.0.113.10"\nDOMAIN="$(touch boese)"\n')
    _aufruf(tmp_path, "-f", str(datei))
    assert not (tmp_path / "boese").exists()        # Datei wird gelesen, nicht ausgeführt


def test_vorhandenes_www_bleibt_erhalten():
    """Ohne -W wird ein auf dem Server eingerichtetes www nicht stillschweigend entfernt."""
    assert "grep -q '^WITH_WWW=\"1\"' /etc/fv-web/deploy.env" in TEXT
    assert "bleibt erhalten (wie -W)" in TEXT


# ------------------------------------------------------------ Überwachung (/health)

def test_fv_web_status_eingerichtet(tmp_path):
    werkzeug = zwischen(REMOTE, "phase_tool() {\n", "# --------------------------------------------------------------- Phase app")
    assert 'set_kv "$ENVF" FV_STATUS_DATEI "/var/lib/fv-web-status/status.json"' in werkzeug
    assert "fv-web-status.timer" in werkzeug and "OnUnitActiveSec=5min" in werkzeug
    assert "/var/lib/fv-web-status/sicherung" in BACKUP       # Marke der letzten Sicherung
    datei = tmp_path / "fv-web-status"
    datei.write_text(_heredoc(REMOTE, "STATUS"))
    r = subprocess.run(["bash", "-n", str(datei)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    if subprocess.run(["which", "shellcheck"], capture_output=True).returncode == 0:
        r = subprocess.run(["shellcheck", "-S", "warning", "-s", "bash", str(datei)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout


def test_swap_nur_ohne_vorhandenen():
    """Phase base legt 1 GB Swap an (Ballooning, Lastspitzen), lässt vorhandenen aber in Ruhe."""
    basis = zwischen(REMOTE, "phase_base() {\n", 'step "Automatische Sicherheitsupdates"')
    assert 'if [[ -n "$(swapon --noheadings 2>/dev/null)" ]]; then' in basis
    assert "fallocate -l 1G /swapfile" in basis and "'/swapfile none swap sw 0 0'" in basis
    assert "vm.swappiness = 10" in basis


def test_sicherung_raeumt_formular_antworten_vorher_auf():
    """FV-3: Löschfrist der Formulare täglich durchsetzen, vor dem Dump und ohne die Sicherung abzubrechen."""
    zeile = "/usr/local/sbin/fv-manage formulare_aufraeumen ||"
    assert zeile in BACKUP
    assert BACKUP.index(zeile) < BACKUP.index("runuser -u postgres -- pg_dump")


# ------------------------------------------------------- Mail-Domains (-D)

def test_mail_domains_nur_fuer_mail():
    """-D: Adressen gelten auch unter der Domain (Exim, Archiv, Plus-Adressen), aber keine
    Webseite: Caddy, Proxy-Eintrag und DNS-Prüfung der Webseite kennen nur -A."""
    assert "D) MAIL_NEU+=(\"$OPTARG\")" in TEXT and "MAIL_DOMAINS=%q" in TEXT
    assert "MAIL_DOMAINS" not in _funktion(UPDATE, "write_caddyfile")
    assert "MAIL_DOMAINS" not in _funktion(UPDATE, "proxy_eintrag")
    assert "MAIL_DOMAINS" not in zwischen(TEXT, "dns_preflight() {", "\n}\n")
    # phase_mail vereinigt beide Listen, bevor Exim/Filter/mail.env sie verwenden
    vereinigt = MAIL.index('ZUSATZ_DOMAINS="$(printf')
    assert vereinigt < MAIL.index('set_kv "$MENV" ZUSATZ_DOMAINS') < MAIL.index("FV_ZUSATZ = ")
    assert 'set_kv "$MENV" MAIL_DOMAINS' in MAIL
    fvmail = _heredoc(MAIL, "FVMAIL")
    assert 'NUR_MAIL="$(getkv MAIL_DOMAINS || true)"' in fvmail and "(nur Mail, keine Webseite" in fvmail


def test_mail_domains_vereinigung():
    zeile = next(z for z in MAIL.splitlines() if 'ZUSATZ_DOMAINS="$(printf' in z)
    r = subprocess.run(["bash", "-c", f'set -u; ZUSATZ_DOMAINS="a.example b.example"; '
                        f'MAIL_DOMAINS="c.example a.example"; {zeile.strip()}; echo "$ZUSATZ_DOMAINS"'],
                       capture_output=True, text=True)
    assert r.stdout.strip() == "a.example b.example c.example", r.stderr
    r = subprocess.run(["bash", "-c", f'set -u; ZUSATZ_DOMAINS=""; MAIL_DOMAINS=""; '
                        f'{zeile.strip()}; echo "[$ZUSATZ_DOMAINS]"'], capture_output=True, text=True)
    assert r.stdout.strip() == "[]", r.stderr


# ------------------------------------------------------- Tagesbericht des Mailservers

BERICHT_LOG = """\
2027-01-01 10:00:00 1a-000001-AB <= a@x.example H=mx.x.example [192.0.2.1] P=esmtps S=1000
2027-01-01 10:00:01 1a-000001-AB => vera@verein.example R=fv_postfach T=fv_dovecot
2027-01-01 10:00:01 1a-000001-AB Completed
2027-01-01 11:00:00 1a-000002-AB <= vera@verein.example H=(laptop) [192.0.2.2] P=esmtpsa A=plain:vera@verein.example S=500
2027-01-01 11:00:01 1a-000002-AB => b@y.example R=dnslookup T=remote_smtp H=mx.y.example [192.0.2.3]
2027-01-01 12:00:00 H=spam.example [192.0.2.9] F=<s@spam.example> rejected after DATA: Nachricht abgelehnt (Spamverdacht oder unzulässiger Anhang).
2027-01-01 12:05:00 H=grey.example [192.0.2.8] F=<g@grey.example> temporarily rejected after DATA: Bitte später erneut versuchen (Greylisting)
2027-01-01 12:06:00 H=x.example [192.0.2.7] F=<q@q.example> rejected RCPT <niemand@verein.example>: Unbekannte Adresse
2027-01-01 13:00:00 1a-000003-AB fv: als Spam markiert (Punkte 7.5)
2027-01-01 13:00:00 1a-000003-AB <= s2@z.example H=mx.z.example [192.0.2.6] P=esmtps S=3000
2027-01-01 13:00:01 1a-000003-AB => vera@verein.example R=fv_postfach T=fv_dovecot
"""
BERICHT_ALT = """\
2027-01-01 14:00:00 1a-000004-AB ** c@weg.example R=dnslookup: Unrouteable address
2026-12-31 23:59:59 1a-000000-AB <= alt@x.example H=mx.x.example [192.0.2.1] P=esmtps S=10
"""


def _bericht_lauf(tmp_path, *args, modus="taeglich", rotiert=True):
    import gzip
    logs = tmp_path / "log"; logs.mkdir(exist_ok=True)
    (logs / "mainlog").write_text(BERICHT_LOG)
    if rotiert:
        with gzip.open(logs / "mainlog.2.gz", "wt") as f:
            f.write(BERICHT_ALT)
    tls = tmp_path / "tls"; tls.mkdir(exist_ok=True)
    if not (tls / "fullchain.pem").exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "10",
                        "-subj", "/CN=mail.verein.example", "-keyout", str(tls / "k.pem"),
                        "-out", str(tls / "fullchain.pem")], check=True, capture_output=True)
    stubs = tmp_path / "bin"; stubs.mkdir(exist_ok=True)
    for name, inhalt in {"exim": "echo 2", "exiqgrep": "echo '0 matches out of 2 messages'",
                         "systemctl": "exit 0", "eximstats": "exit 0",
                         "sendmail": f'cat > "{tmp_path}/gesendet.txt"; echo "$@" > "{tmp_path}/an.txt"'}.items():
        (stubs / name).write_text(f"#!/bin/bash\n{inhalt}\n"); (stubs / name).chmod(0o755)
    menv = tmp_path / "mail.env"
    menv.write_text(f'MAIL_DOMAIN="verein.example"\nPOSTMASTER="betreuung@extern.example"\nMAIL_BERICHT="{modus}"\n')
    fvmail = _heredoc(MAIL, "FVMAIL")
    funktion = (_funktion(fvmail, "bericht").replace("/var/log/exim4", str(logs))
                .replace("/etc/fv-mail/tls", str(tls)).replace("/usr/sbin/sendmail", str(stubs / "sendmail")))
    kopf = "\n".join(z for z in fvmail.splitlines() if z.startswith(("getkv()", "log()")))
    skript = (f'set -Eeuo pipefail\nPATH="{stubs}:$PATH"\nMENV="{menv}"\nSTAND="{tmp_path}/stand"\n'
              f'DOMAIN=verein.example\nHOST=mail.verein.example\n{kopf}\n{funktion}\nbericht {" ".join(args)}\n')
    return subprocess.run(["bash", "-c", skript], capture_output=True, text=True)


def test_mail_bericht_zaehlt_den_tag(tmp_path):
    r = _bericht_lauf(tmp_path, "2027-01-01", "--ausgeben")
    assert r.returncode == 0, r.stderr
    werte = dict(z.split("=", 1) for z in (tmp_path / "stand" / "bericht.env").read_text().splitlines())
    assert werte["DATUM"] == "2027-01-01"
    assert {k: werte[k] for k in ("ANGENOMMEN", "VERSCHICKT", "ZUGESTELLT", "FEHLER", "SPAM_ABGELEHNT",
                                  "ABGELEHNT", "GREYLISTING", "SPAM_MARKIERT", "WARTESCHLANGE", "EINGEFROREN")} == {
        "ANGENOMMEN": "3", "VERSCHICKT": "1", "ZUGESTELLT": "3", "FEHLER": "1", "SPAM_ABGELEHNT": "1",
        "ABGELEHNT": "1", "GREYLISTING": "1", "SPAM_MARKIERT": "1", "WARTESCHLANGE": "2", "EINGEFROREN": "0"}
    assert werte["ZERT_TAGE"] in ("9", "10") and werte["WARNUNGEN"] == "1"      # Zertifikat 10 Tage
    assert "Mailserver mail.verein.example – Bericht für 2027-01-01" in r.stdout
    assert "Zertifikat läuft in" in r.stdout and "abgelehnt: Spam oder Anhang" in r.stdout
    assert not (tmp_path / "gesendet.txt").exists()                            # --ausgeben: keine Mail


def test_mail_bericht_per_mail_und_abbestellen(tmp_path):
    r = _bericht_lauf(tmp_path, "2027-01-01")
    assert r.returncode == 0, r.stderr
    mail = (tmp_path / "gesendet.txt").read_text()
    assert "To: betreuung@extern.example" in mail
    assert "Subject: [fv-mail] mail.verein.example 2027-01-01: 3 angenommen, 2 abgelehnt - 1 Warnung(en)" in mail
    assert "Auto-Submitted: auto-generated" in mail
    assert "-f postmaster@verein.example betreuung@extern.example" in (tmp_path / "an.txt").read_text()
    (tmp_path / "gesendet.txt").unlink()
    assert _bericht_lauf(tmp_path, "2027-01-01", modus="aus").returncode == 0
    assert not (tmp_path / "gesendet.txt").exists()
    assert (tmp_path / "stand" / "bericht.env").exists()                       # Zahlen trotzdem


def test_mail_bericht_eingebunden():
    assert "bericht) shift; bericht \"$@\" ;;" in MAIL
    assert "fv-mail-bericht.timer" in MAIL and "OnCalendar=*-*-* 06:40" in MAIL
    assert 'ensure_kv "$MENV" MAIL_BERICHT "taeglich"' in MAIL
    assert "logwrite = fv: als Spam markiert" in MAIL
    fvmail = _heredoc(MAIL, "FVMAIL")
    kopf = "\n".join(fvmail.splitlines()[2:16])
    assert "fv-mail bericht" in kopf and "sudo fv-mail dns" in kopf              # Hilfe vollständig


def test_profil_signatur_eigenes_zertifikat():
    """Einrichtungsprofile: eigenes Zertifikat/eigener Schlüssel, nicht der des Mailservers."""
    assert "--cert-name fv-profil" in MAIL and "--reuse-key" not in MAIL.split("--cert-name fv-profil")[1][:200]
    teile = re.findall(r"<<'HOOK'\n(.*?)\nHOOK\n", MAIL, re.S)
    profil = next(t for t in teile if "fv-profil" in t)
    assert "/etc/fv-web/profil-signatur/privkey.pem" in profil and "-m 640 -o root -g fvweb" in profil
    assert "/etc/fv-mail/tls" not in profil


def test_mail_ablage_im_mailserver():
    exim = _heredoc(MAIL, "EXIM")
    router = exim.split("fv_ablage_kopie:")[1].split("\n\n")[0]
    assert "unseen" in router and "mail_ablage WHERE adresse = 'FV_RCPT'" in router
    assert "data = fv-archiv+ablage@FV_DOMAIN" in router and "acl_m_spam" in router
    assert exim.index("fv_ablage_kopie:") < exim.index("fv_postfach:")
    filt = _heredoc(MAIL, "FILTER")
    assert "mail_ablage WHERE adresse = '${quote_pgsql:${lc:$authenticated_id}}'" in filt
    assert 'unseen deliver "fv-archiv+ablage@@DOMAIN@"' in filt
    assert TEXT.count("'exim_plus_gesperrt', 'mail_archive', 'mail_ablage') LOOP") == 2
    fvmail = _heredoc(MAIL, "FVMAIL")
    rechte = _funktion(fvmail, "archiv_rechte")
    assert 'rechte[ablage]=""' in rechte and "dovecot_ablage_leser" in rechte
    assert "mailbox ablage savedbefore" in _funktion(fvmail, "taeglich")
    assert '"$adresse" == ablage' in _funktion(fvmail, "uebernehmen")


def test_mail_ohne_ipv6_route_bricht_nicht_ab():
    """01.01.2027: VM ohne IPv6-Route – „ip -6 route get“ endet mit 2, pipefail brach das Setup ab."""
    zeile = next(z for z in MAIL.splitlines() if "ip -6 route get" in z)
    assert zeile.rstrip().endswith('|| true)"')
    r = subprocess.run(["bash", "-c", "set -Eeuo pipefail\nip() { return 2; }\n" + zeile.strip() + '\necho "[$ip6]"'],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "[]", r.stderr


def test_unbound_vertrauensanker_vor_checkconf():
    """01.01.2027: frisch installiertes unbound – root.key fehlt, unbound-checkconf brach ab."""
    teil = MAIL.split('step "Mailserver: DNS-Resolver (unbound, DNSSEC)"')[1]
    assert teil.index("if [[ ! -s /var/lib/unbound/root.key ]]") < teil.index("\n  unbound-checkconf >/dev/null")
    assert "unbound-anchor -a /var/lib/unbound/root.key || true" in teil
    assert "command -v unbound-anchor" in teil                          # eigenes Paket in Debian 13
    assert " unbound dns-root-data " in MAIL                             # Anker aus dem Paket


def test_dovecot24_sieve_plugins_als_block():
    """01.01.2027: „sieve_plugins = a b“ lud unter Dovecot 2.4 weder imapsieve noch extprograms."""
    dovecot = _heredoc(MAIL, "DOVECOT") if "<<'DOVECOT'" in MAIL else MAIL
    assert "sieve_plugins = " not in dovecot
    assert "sieve_plugins {\n  sieve_imapsieve = yes\n  sieve_extprograms = yes\n}" in MAIL


def test_doveadm_ohne_option_m():
    """Dovecot 2.4 kennt „doveadm user -m“ nicht mehr – die Prüfung meldete fälschlich „findet nicht“."""
    assert "doveadm user -m" not in TEXT


def test_import_abonniert_ordner():
    f = _funktion(_heredoc(MAIL, "FVMAIL"), "uebernehmen")
    assert 'doveadm mailbox subscribe -u "$adresse" "$m"' in f and "-e '^Archiv/'" in f


def test_archiv_rechte_ohne_ordner_kein_stern():
    """01.01.2027: leeres Archiv – das unaufgelöste Muster ".*/" wurde zum Ordner „*“."""
    f = _funktion(_heredoc(MAIL, "FVMAIL"), "archiv_rechte")
    schleife = f.split('for datei in "$ARCHIV"/.*/; do')[1]
    assert schleife.index('[[ -d "$datei" ]] || continue') < schleife.index("basename")


def test_mail_bericht_ohne_rotierte_protokolle(tmp_path):
    """02.01.2027: neuer Server ohne mainlog.1 – der Bericht brach mit Code 1 ohne Meldung ab."""
    r = _bericht_lauf(tmp_path, "2027-01-01", "--ausgeben", rotiert=False)
    assert r.returncode == 0, r.stderr
    assert "Bericht für 2027-01-01" in r.stdout


def test_apt_wartet_auf_automatische_updates():
    """02.01.2027: unattended-upgrades hielt die Sperre, das Setup brach sofort ab (Code 100)."""
    assert "APT_SPERRE=(-o DPkg::Lock::Timeout=600)" in TEXT
    inst = next(z for z in TEXT.splitlines() if z.startswith("apt_install()"))
    assert "apt_warten;" in inst and '"${APT_SPERRE[@]}"' in inst
    for z in TEXT.splitlines():
        if z.strip().startswith("apt-get ") and "install" not in z:
            assert '"${APT_SPERRE[@]}"' in z, z
    r = subprocess.run(["bash", "-c", "set -Eeuo pipefail\nlog(){ :; }\npgrep(){ return 1; }\n"
                        + _funktion(TEXT, "apt_warten") + "\napt_warten && echo frei"],
                       capture_output=True, text=True)
    assert r.stdout.strip() == "frei", r.stderr
