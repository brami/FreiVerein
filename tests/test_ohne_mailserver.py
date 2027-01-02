"""Webseite ohne eigenen Mailserver (kein FV_MAIL_DOMAIN, z. B. biko): alles Mail-Bezogene
ist ausgeblendet – Menüpunkt, Mail-Übersicht, Mail-Verwaltung, Postfach beim Benutzer."""

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

pytestmark = pytest.mark.django_db

MAIL_ADMIN = ["seiten_verteiler", "seiten_ablage", "seiten_adresssperre"]


def vorstand(name="vera", admin=False):
    if admin:
        u = User.objects.create_superuser(name, f"{name}@example.org", "pw")
    else:
        u = User.objects.create_user(name, f"{name}@example.org", "pw")
    u.groups.add(Group.objects.get(name="Vorstand"))
    return u


@pytest.mark.parametrize("domain, sichtbar", [("", False), ("verein.example", True)])
def test_menuepunkt_mail(client, settings, domain, sichtbar):
    settings.FV_MAIL_DOMAIN = domain
    client.force_login(vorstand())
    html = client.get("/").content.decode()
    assert (reverse("mail_uebersicht") in html) is sichtbar
    assert reverse("benutzer_uebersicht") in html            # übrige Punkte bleiben


def test_mail_uebersicht_erklaert_fehlenden_mailserver(client, settings):
    settings.FV_MAIL_DOMAIN = ""
    client.force_login(vorstand())
    r = client.get(reverse("mail_uebersicht"))
    assert r.status_code == 200 and "keinen eigenen Mailserver" in r.content.decode()
    assert "keinen eigenen Mailserver" in client.get(reverse("mail_uebersicht") + "?csv=adressen").content.decode()


@pytest.mark.parametrize("domain, sichtbar", [("", False), ("verein.example", True)])
def test_mail_verwaltung(client, settings, domain, sichtbar):
    settings.FV_MAIL_DOMAIN = domain
    client.force_login(vorstand("admin1", admin=True))
    index = client.get(reverse("admin:index")).content.decode()
    for name in MAIL_ADMIN:
        assert (f"/verwaltung/{name.replace('_', '/')}/" in index) is sichtbar, name
    r = client.get(reverse("admin:seiten_verteiler_changelist"))
    assert (r.status_code == 200) is sichtbar
    felder = client.get(reverse("admin:seiten_webseite_changelist"), follow=True).content.decode()
    assert ('name="nutzungsordnung"' in felder) is sichtbar


@pytest.mark.parametrize("domain, sichtbar", [("", False), ("verein.example", True)])
def test_benutzer_ohne_postfach(client, settings, domain, sichtbar):
    settings.FV_MAIL_DOMAIN = domain
    client.force_login(vorstand())
    mia = User.objects.create_user("mia", "mia@example.org", "pw")
    liste = client.get(reverse("admin:auth_user_changelist")).content.decode()
    assert ("Vereinsadresse" in liste) is sichtbar
    for url in (reverse("admin:auth_user_change", args=[mia.pk]), reverse("admin:auth_user_add")):
        html = client.get(url).content.decode()
        assert ("Postfach und Vereinsmails" in html) is sichtbar, url


def test_benutzer_anlegen_ohne_mailserver(client, settings):
    settings.FV_MAIL_DOMAIN = ""
    client.force_login(vorstand())
    r = client.post(reverse("admin:auth_user_add"), {
        "username": "neu", "first_name": "Nina", "last_name": "Neu", "email": "neu@example.org",
        "groups": [Group.objects.get(name="Mitglieder").pk]})
    assert r.status_code == 302, r.content.decode()[:2000]
    assert User.objects.filter(username="neu").exists()
