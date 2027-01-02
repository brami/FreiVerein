"""Bildschirmfotos zur Zwei-Faktor-Anmeldung mit App und Passkey (headless Chrome).

Passkeys verlangen einen „sicheren Kontext“ und einen Hostnamen (keine IP-Adresse):
Die Testinstanz muss daher unter http://localhost:8123 laufen (FV_BASIS_URL ebenso).
Das Gerät simuliert Chrome selbst (virtueller Authenticator über DevTools).

Aufruf (Daten aus demo_daten.py + vorstand_daten.py):
    python manage.py runserver localhost:8123 --noreload &
    python fotos_passkey.py <Zielordner>
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASIS = "http://localhost:8123"
ZIEL = Path(sys.argv[1])
ZIEL.mkdir(parents=True, exist_ok=True)
PW = "Anleitung-2026!"
GEHEIM = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def totp_code(versatz=0):
    import base64, hashlib, hmac, struct
    key = base64.b32decode(GEHEIM)
    zaehler = int(time.time()) // 30 + versatz
    h = hmac.new(key, struct.pack(">Q", zaehler), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def foto(page, name, ganz=True):
    page.wait_for_load_state("networkidle")
    page.screenshot(path=ZIEL / f"{name}.png", full_page=ganz)
    print("✓", name)


def anmelden(page, name):
    page.goto(BASIS + "/konto/login/")
    page.fill("input[name=login]", name)
    page.fill("input[name=password]", PW)
    page.click("button[type=submit]")
    page.wait_for_load_state("networkidle")


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    def neu():
        ctx = browser.new_context(viewport={"width": 1100, "height": 760}, device_scale_factor=2,
                                  locale="de-DE")
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True,
            "hasUserVerification": True, "isUserVerified": True}})
        return page

    # --- Neues Vorstandsmitglied: Pflicht führt zur Auswahl App / Passkey
    n = neu()
    anmelden(n, "victor.neu")
    n.goto(BASIS + "/")
    foto(n, "v01_zwei_faktor_pflicht")

    # --- Passkey hinzufügen
    n.click("text=Passkey hinzufügen")
    n.wait_for_load_state("networkidle")
    n.fill("input[name=name]", "iPhone")
    foto(n, "v01b_passkey_hinzufuegen")
    n.click("#mfa_webauthn_add")
    n.wait_for_url("**/recovery-codes/**")
    foto(n, "v01c_wiederherstellungscodes")
    n.goto(BASIS + "/konto/2fa/")
    foto(n, "v01d_zwei_faktor_uebersicht")

    # --- Anmeldung mit Passkey
    n.context.clear_cookies()                    # abmelden
    anmelden(n, "victor.neu")
    foto(n, "v02b_passkey_bestaetigen")
    n.click("#mfa_webauthn_authenticate")
    n.wait_for_url(lambda url: "/konto/2fa/authenticate" not in url)   # angemeldet

    # --- Anmeldung mit Code (nur App eingerichtet)
    v = neu()
    anmelden(v, "vera.vorsitz")
    foto(v, "v02_code_eingeben", ganz=False)
    browser.close()
