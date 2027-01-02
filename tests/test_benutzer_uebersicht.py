"""Benutzer-Übersicht (FV-16): wer gibt es, in welcher Stufe und welchem Kreis."""

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.utils import timezone

from seiten.models import Kreis, Profil

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def mailserver(settings):
    settings.FV_MAIL_DOMAIN = "verein.example"   # Webseite mit eigenem Mailserver


def konto(name, gruppe="Mitglieder", vereins=None, **kw):
    u = User.objects.create_user(name, f"{name}@privat.example", "pw-12345-x", first_name=name.title(), **kw)
    if gruppe:
        u.groups.add(Group.objects.get(name=gruppe))
    if vereins:
        Profil.objects.create(user=u, vereins_email=vereins)
    return u


def test_nur_mit_bearbeitungsrecht(client):
    url = reverse("benutzer_uebersicht")
    assert client.get(url).status_code == 302                       # nicht angemeldet → Anmeldung
    client.force_login(konto("mia"))
    assert client.get(url).status_code == 404                       # Mitglied
    assert "Benutzer</a>" not in client.get("/").content.decode()


def test_vorstand_sieht_alle_mit_stufen_kreisen_status(client):
    chef = konto("chef", "Vorstand", vereins="chef@verein.example")
    chef.last_login = timezone.now()
    chef.save()
    mia = konto("mia")
    weg = konto("weg", is_active=False)
    konto("ohne", gruppe=None)
    admin = User.objects.create_superuser("admin1", "admin1@example.org", "x")
    admin.groups.add(Group.objects.get(name="Vorstand"))
    k = Kreis.objects.create(name="Kasse")
    k.personen.add(mia, weg, admin)
    client.force_login(chef)
    r = client.get(reverse("benutzer_uebersicht"))
    assert r.status_code == 200
    html = r.content.decode()
    assert "chef@verein.example" in html and "mia@privat.example" in html
    assert "eingeladen, noch nicht angemeldet" in html and "deaktiviert" in html
    assert "admin1" in html                                          # auch Administratoren, mit Stufe
    assert "Letzte Anmeldung" not in html and "Zwei-Faktor" not in html
    assert "/verwaltung/" not in html.split("<h1>Benutzer</h1>")[1]   # reine Übersicht, keine Bearbeiten-Links
    assert "Kasse" in html and "Weg (deaktiviert)" in html
    zeilen = r.context["zeilen"]
    a = next(z for z in zeilen if z["user"].username == "admin1")
    assert [s.name for s in a["stufen"]] == ["Vorstand"]
    assert next(z for z in zeilen if z["user"].username == "mia")["kreise"] == [k]
    assert r.context["ohne_stufe"] == 1
    assert "Benutzer</a>" in client.get("/").content.decode()       # Menüpunkt


def test_csv_ohne_anmeldedaten(client):
    konto("mia")
    client.force_login(User.objects.create_superuser("admin1", "admin1@example.org", "x"))
    r = client.get(reverse("benutzer_uebersicht") + "?csv=benutzer")
    assert r["Content-Type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0] == "Name;Benutzername;Stufe;Kreise;E-Mail;Vereinsadresse;Status"
    assert "mia@privat.example" in text and "admin1" in text


def test_ohne_mailserver_keine_vereinsadresse(client, settings):
    settings.FV_MAIL_DOMAIN = ""
    konto("mia")
    client.force_login(konto("chef", "Vorstand"))
    html = client.get(reverse("benutzer_uebersicht")).content.decode()
    assert "Vereinsadresse" not in html
    csv = client.get(reverse("benutzer_uebersicht") + "?csv=benutzer").content.decode("utf-8-sig")
    assert csv.splitlines()[0] == "Name;Benutzername;Stufe;Kreise;E-Mail;Status"
