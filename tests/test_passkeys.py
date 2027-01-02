"""Passkeys als zweiter Faktor (FV-11, Stufe A): gleichwertig zur Authenticator-App,
das Passwort bleibt immer der erste Schritt."""

import re
import time

import pytest
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret, hotp_value
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse

from tests.passkey_geraet import Geraet, js_daten

pytestmark = pytest.mark.django_db

PW = "Gutes-Passwort-2026"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15"


@pytest.fixture
def pflicht(settings):
    settings.FV_ZWEI_FAKTOR_PFLICHT = True


def konto(name, gruppe="Vorstand"):
    u = User.objects.create_user(name, f"{name}@example.org", PW)
    u.groups.add(Group.objects.get(name=gruppe))
    return u


def anmelden(client, name="vera"):
    return client.post(reverse("account_login"), {"login": name, "password": PW})


def passkey_anlegen(client, geraet, name="", **kopf):
    html = client.get(reverse("mfa_add_webauthn"), **kopf).content.decode()
    optionen = js_daten(html)["creation_options"]
    return client.post(reverse("mfa_add_webauthn"),
                       {"name": name, "credential": geraet.anlegen(optionen)}, **kopf)


def mit_passkey_bestaetigen(client, geraet):
    html = client.get(reverse("mfa_authenticate")).content.decode()
    optionen = js_daten(html)["request_options"]
    return client.post(reverse("mfa_authenticate"), {"credential": geraet.bestaetigen(optionen)})


def test_einstellungen():
    assert settings.MFA_SUPPORTED_TYPES == ["totp", "webauthn", "recovery_codes"]
    assert settings.MFA_PASSKEY_LOGIN_ENABLED is False      # immer mit Passwort
    assert settings.MFA_PASSKEY_SIGNUP_ENABLED is False
    assert settings.MFA_WEBAUTHN_USER_VERIFICATION == "required"


def test_anmeldeseite_ohne_passkey_anmeldung(client):
    html = client.get(reverse("account_login")).content.decode()
    assert "passkey_login" not in html and 'name="password"' in html


def test_pflicht_fuehrt_zur_auswahl(client, pflicht):
    konto("vera")
    anmelden(client)
    r = client.get("/", follow=True)
    html = r.content.decode()
    assert r.redirect_chain[-1][0] == reverse("mfa_index")
    assert "Authenticator-App" in html and "Passkey hinzufügen" in html
    assert "Sicherheitsschlüssel" not in html


def test_passkey_anlegen_und_damit_anmelden(client, pflicht):
    vera = konto("vera")
    geraet = Geraet()
    anmelden(client)
    r = passkey_anlegen(client, geraet, HTTP_USER_AGENT=IPHONE)
    assert r.status_code == 302 and r["Location"] == reverse("mfa_view_recovery_codes")
    a = Authenticator.objects.get(user=vera, type="webauthn")
    assert a.wrap().name == "iPhone"                         # Name aus dem Gerät
    assert Authenticator.objects.filter(user=vera, type="recovery_codes").exists()
    assert client.get("/").status_code == 200                # Pflicht erfüllt

    client.logout()
    r = anmelden(client)
    assert r["Location"] == reverse("mfa_authenticate")      # Passwort allein genügt nicht
    html = client.get(reverse("mfa_authenticate")).content.decode()
    assert "Mit Passkey bestätigen" in html and "Wiederherstellungscode" in html
    r = mit_passkey_bestaetigen(client, geraet)
    assert r.status_code == 302
    assert client.get(reverse("konto")).status_code == 200


def test_fremder_passkey_wird_abgelehnt(client, pflicht):
    konto("vera")
    anmelden(client)
    passkey_anlegen(client, Geraet())
    client.logout()
    anmelden(client)
    mit_passkey_bestaetigen(client, Geraet())                # anderes Gerät, unbekannter Schlüssel
    assert client.get(reverse("konto")).status_code == 302


def test_passkey_ohne_entsperren_wird_abgelehnt(client):
    vera = konto("vera")
    anmelden(client)
    r = passkey_anlegen(client, Geraet(benutzerpruefung=False))
    assert r.status_code == 200
    assert not Authenticator.objects.filter(user=vera, type="webauthn").exists()


def test_app_und_passkey_gleichwertig(client, pflicht):
    vera = konto("vera")
    geraet = Geraet()
    anmelden(client)
    passkey_anlegen(client, geraet)
    geheim = generate_totp_secret()
    TOTP.activate(vera, geheim)
    client.logout()

    # Anmeldung bietet beides an, der App-Code genügt
    anmelden(client)
    html = client.get(reverse("mfa_authenticate")).content.decode()
    assert "Mit Passkey bestätigen" in html and "Authenticator-App" in html
    code = hotp_value(geheim, int(time.time()) // 30)
    client.post(reverse("mfa_authenticate"), {"code": f"{code:06d}"})
    assert client.get(reverse("konto")).status_code == 200
    client.logout()

    # … ebenso der Passkey
    anmelden(client)
    mit_passkey_bestaetigen(client, geraet)
    assert client.get(reverse("konto")).status_code == 200


def test_nur_app_zeigt_keinen_passkey_knopf(client):
    vera = konto("vera")
    TOTP.activate(vera, generate_totp_secret())
    anmelden(client)
    html = client.get(reverse("mfa_authenticate")).content.decode()
    assert "Mit Passkey bestätigen" not in html and 'name="code"' in html


def test_mehrere_passkeys(client):
    vera = konto("vera")
    handy, tablet = Geraet(), Geraet()
    anmelden(client)
    passkey_anlegen(client, handy, HTTP_USER_AGENT=IPHONE)
    passkey_anlegen(client, tablet, HTTP_USER_AGENT=IPHONE)
    namen = sorted(a.wrap().name for a in Authenticator.objects.filter(user=vera, type="webauthn"))
    assert namen == ["iPhone", "iPhone 2"]
    html = client.get(reverse("mfa_list_webauthn")).content.decode()
    assert "iPhone 2" in html and "umbenennen" in html
    assert "2 Passkeys eingerichtet" in client.get(reverse("mfa_index")).content.decode()
    assert "2 Passkeys" in client.get(reverse("konto")).content.decode()

    client.logout()
    anmelden(client)
    mit_passkey_bestaetigen(client, tablet)
    assert client.get(reverse("konto")).status_code == 200


def test_letzten_passkey_entfernen_warnt(client):
    vera = konto("vera")
    anmelden(client)
    passkey_anlegen(client, Geraet())
    a = Authenticator.objects.get(user=vera, type="webauthn")
    html = client.get(reverse("mfa_remove_webauthn", args=[a.pk])).content.decode()
    assert "letzter zweiter Faktor" in html


def test_zuruecksetzen_entfernt_passkeys(client, capsys):
    vera = konto("vera")
    anmelden(client)
    passkey_anlegen(client, Geraet())
    call_command("zwei_faktor_zuruecksetzen", "vera")
    assert "Passkey" in capsys.readouterr().out
    assert not Authenticator.objects.filter(user=vera).exists()


@pytest.mark.parametrize("name", ["mfa_index", "mfa_add_webauthn", "mfa_list_webauthn"])
def test_keine_inline_skripte(client, name):
    """Strenge CSP (script-src 'self' + Nonce): ausführbare Skripte nur als Datei."""
    vera = konto("vera")
    client.force_login(vera)
    html = client.get(reverse(name)).content.decode()
    for tag in re.findall(r"<script[^>]*>", html):
        assert "src=" in tag or 'type="application/json"' in tag or "nonce=" in tag, tag


def test_anmeldeschritt_ohne_inline_skripte(client):
    vera = konto("vera")
    anmelden(client)
    passkey_anlegen(client, Geraet())
    client.logout()
    anmelden(client)
    html = client.get(reverse("mfa_authenticate")).content.decode()
    assert "js/passkey.js" in html
    for tag in re.findall(r"<script[^>]*>", html):
        assert "src=" in tag or 'type="application/json"' in tag or "nonce=" in tag, tag
