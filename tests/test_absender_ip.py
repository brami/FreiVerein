"""Absender-IP für die Sperre nach Fehlversuchen (allauth) hinter Caddy am Unix-Socket.

Caddy auf dem Server setzt X-Forwarded-For; direkt am Netz steht dort nur die
Absender-IP, hinter einem Reverse Proxy „Absender, Proxy“. REMOTE_ADDR ist leer.
"""

import pytest
from allauth.core.internal.httpkit import get_client_ip
from django.test import RequestFactory


@pytest.mark.parametrize("stufen, xff, erwartet", [
    (1, "203.0.113.5", "203.0.113.5"),                            # direkt am Netz
    (2, "203.0.113.5, 10.10.2.10", "203.0.113.5"),                # hinter Reverse Proxy
    (2, "6.6.6.6, 203.0.113.5, 10.10.2.10", "203.0.113.5"),       # vorgetäuschter Eintrag zählt nicht
])
def test_absender_ip_aus_x_forwarded_for(settings, stufen, xff, erwartet):
    settings.ALLAUTH_TRUSTED_PROXY_COUNT = stufen
    anfrage = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=xff, REMOTE_ADDR="")
    assert get_client_ip(anfrage) == erwartet


def test_ohne_kopfzeile_gilt_remote_addr(settings):
    """Entwicklung (runserver) und Tests: kein X-Forwarded-For, REMOTE_ADDR ist gesetzt."""
    settings.ALLAUTH_TRUSTED_PROXY_COUNT = 1
    assert get_client_ip(RequestFactory().get("/", REMOTE_ADDR="127.0.0.1")) == "127.0.0.1"


def test_standard_ist_eine_stufe(settings):
    from django.conf import settings as echt
    assert echt.ALLAUTH_TRUSTED_PROXY_COUNT >= 1
