"""Tests für die feste Startseite (FV-4)."""

from datetime import date

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db.models import ProtectedError
from django.urls import reverse

from seiten.menue import menue
from seiten.models import Menuepunkt, Seite, Webseite
from tests.hilfen import MITGLIEDER, stufe as S

pytestmark = pytest.mark.django_db


@pytest.fixture
def willkommen():
    s = Seite.objects.create(titel="Willkommen", datum=date(2026, 1, 1), kurzadresse="willkommen",
                             inhalt="<p>Wer? Was?</p>")
    w = Webseite.aktuell()
    w.startseite = s
    w.save()
    return s


@pytest.fixture
def beitrag():
    return Seite.objects.create(titel="Neuer Beitrag", datum=date(2026, 2, 1))


def vorstand():
    u = User.objects.create_user("v", "v@example.org", "pw")
    u.groups.add(Group.objects.get(name="Vorstand"))
    return u


def test_ohne_einstellung_beitraege_wie_bisher(client, beitrag):
    r = client.get("/")
    assert r.status_code == 200 and b"Neuer Beitrag" in r.content
    r = client.get("/aktuelles/")
    assert r.status_code == 302 and r["Location"] == "/"


def test_startseite_zeigt_seite(client, willkommen, beitrag):
    r = client.get("/")
    html = r.content.decode()
    assert r.status_code == 200 and "Wer? Was?" in html and "Neuer Beitrag" not in html
    assert f'<link rel="canonical" href="{settings.FV_BASIS_URL}/">' in html
    # auch unter ihrer eigenen Adresse mit canonical auf „/“
    assert f'href="{settings.FV_BASIS_URL}/"' in client.get("/willkommen").content.decode()


def test_aktuelles_zeigt_beitraege(client, willkommen, beitrag):
    r = client.get("/aktuelles/")
    html = r.content.decode()
    assert r.status_code == 200 and "<h1>Aktuelles</h1>" in html and "Neuer Beitrag" in html


def test_bearbeitende_sehen_hinweis_und_neue_seite(client, willkommen):
    client.force_login(vorstand())
    html = client.get("/").content.decode()
    assert "Diese Seite ist die Startseite" in html and reverse("seite_neu") in html
    assert reverse("seite_loeschen", args=[willkommen.pk]) not in html


def test_startseite_nicht_loeschbar(client, willkommen):
    with pytest.raises(ProtectedError):
        willkommen.delete()
    client.force_login(vorstand())
    url = reverse("seite_loeschen", args=[willkommen.pk])
    html = client.get(url).content.decode()
    assert "ist die Startseite" in html and "Endgültig löschen" not in html
    r = client.post(url, follow=True)
    assert Seite.objects.filter(pk=willkommen.pk).exists()
    assert "kann nicht gelöscht werden" in r.content.decode()


def test_nur_oeffentliche_seiten_auswaehlbar():
    feld = Webseite._meta.get_field("startseite")
    assert feld.get_limit_choices_to() == {"stufe__isnull": True, "kreis__isnull": True}


def test_nicht_lesbare_startseite_faellt_auf_beitraege_zurueck(client, willkommen, beitrag):
    # z. B. nachträglich auf Mitglieder gestellt
    willkommen.stufe = S(MITGLIEDER)
    willkommen.save()
    r = client.get("/")
    assert r.status_code == 200 and b"Neuer Beitrag" in r.content


def test_menuepunkt_zur_startseite_zeigt_auf_wurzel(willkommen):
    Menuepunkt.objects.create(beschriftung="Start-Seite", seite=willkommen)
    e = menue(None, "/", startseite_id=willkommen.pk)["kopf"][0]
    assert e.ziel == "/" and e.selbst_aktuell


def test_aktuelles_ist_gesperrtes_wort():
    from seiten import kurzadressen
    assert kurzadressen.gesperrt("aktuelles")
