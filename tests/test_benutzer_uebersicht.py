"""Benutzer-Übersicht (FV-16): wer gibt es, in welcher Stufe und welchem Kreis."""

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.utils import timezone

from seiten.models import Kreis, Profil

pytestmark = pytest.mark.django_db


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


def test_vorstand_sieht_stufen_kreise_status(client):
    chef = konto("chef", "Vorstand", vereins="chef@verein.example")
    chef.last_login = timezone.now()
    chef.save()
    mia = konto("mia")
    weg = konto("weg", is_active=False)
    konto("ohne", gruppe=None)
    User.objects.create_superuser("admin1", "admin1@example.org", "x")
    k = Kreis.objects.create(name="Kasse")
    k.personen.add(mia, weg)
    client.force_login(chef)
    r = client.get(reverse("benutzer_uebersicht"))
    assert r.status_code == 200
    html = r.content.decode()
    assert "chef@verein.example" in html and "mia@privat.example" in html
    assert "eingeladen, noch nicht angemeldet" in html and "deaktiviert" in html
    assert "admin1" not in html                                     # Administratorkonten nicht für den Vorstand
    assert "Letzte Anmeldung" not in html and "Zwei-Faktor" not in html
    assert "Kasse" in html and "Weg (deaktiviert)" in html
    zeilen = r.context["zeilen"]
    assert [z["user"].username for z in zeilen][0] == "chef"        # höchste Stufe zuerst
    assert next(z for z in zeilen if z["user"].username == "mia")["kreise"] == [k]
    assert r.context["ohne_stufe"] == 1
    assert "Benutzer</a>" in client.get("/").content.decode()       # Menüpunkt


def test_administrator_sieht_anmeldung_und_zwei_faktor_und_csv(client):
    konto("mia")
    admin = User.objects.create_superuser("admin1", "admin1@example.org", "x")
    client.force_login(admin)
    html = client.get(reverse("benutzer_uebersicht")).content.decode()
    assert "Letzte Anmeldung" in html and "Zwei-Faktor" in html and "admin1" in html
    r = client.get(reverse("benutzer_uebersicht") + "?csv=benutzer")
    assert r["Content-Type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("Name;Benutzername;Stufe;Kreise;E-Mail;Vereinsadresse;Status;Letzte")
    assert "mia@privat.example" in text
