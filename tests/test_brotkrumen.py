"""Tests für Brotkrumen und Stand (FV-7)."""

from datetime import date

import pytest
from django.utils import timezone
from django.contrib.auth.models import Group, User

from seiten.models import Menuepunkt, Seite, Webseite
from tests.hilfen import MITGLIEDER, stufe as S

pytestmark = pytest.mark.django_db


def einstellen(**werte):
    w = Webseite.aktuell()
    w.name = "deb-support"
    for k, v in werte.items():
        setattr(w, k, v)
    w.save()
    return w


@pytest.fixture
def aufbau():
    computer = Seite.objects.create(titel="Computer Systeme", datum=date(2012, 1, 26), kurzadresse="computer")
    london = Seite.objects.create(titel="London und Cornwall 2026", datum=date(2026, 1, 1), kurzadresse="london")
    beitrag = Seite.objects.create(titel="Neuigkeit", datum=date(2026, 2, 1))
    Menuepunkt.objects.create(beschriftung="Computer Systeme", seite=computer, ort=Menuepunkt.LINKS)
    vergangen = Menuepunkt.objects.create(beschriftung="Vergangene Reisen", ort=Menuepunkt.LINKS)
    Menuepunkt.objects.create(beschriftung="London", seite=london, obermenue=vergangen)
    return computer, london, beitrag


def pfadzeile(html):
    a = html.index('<div class="pfadzeile">')
    return html[a:html.index("</div>", a)]


def test_standard_aus(client, aufbau):
    assert "pfadzeile" not in client.get("/computer").content.decode()


def test_menuepunkt_oberste_ebene(client, aufbau):
    einstellen(brotkrumen=True)
    p = pfadzeile(client.get("/computer").content.decode())
    assert '<a href="/">deb-support</a>' in p
    assert '<span aria-current="page">Computer Systeme</span>' in p and "Stand" not in p


def test_unterpunkt_mit_kasten_ohne_link(client, aufbau):
    einstellen(brotkrumen=True)
    p = pfadzeile(client.get("/london").content.decode())
    assert "<li>Vergangene Reisen</li>" in p and '<span aria-current="page">London</span>' in p


def test_auch_ueber_nummer(client, aufbau):
    einstellen(brotkrumen=True)
    p = pfadzeile(client.get(f"/seite/{aufbau[1].pk}/").content.decode())
    assert '<span aria-current="page">London</span>' in p


def test_nicht_im_menue(client, aufbau):
    einstellen(brotkrumen=True)
    p = pfadzeile(client.get(f"/seite/{aufbau[2].pk}/").content.decode())
    assert "Aktuelles" not in p and '<span aria-current="page">Neuigkeit</span>' in p
    start = Seite.objects.create(titel="Willkommen", datum=date(2026, 1, 1))
    einstellen(startseite=start)
    p = pfadzeile(client.get(f"/seite/{aufbau[2].pk}/").content.decode())
    assert '<a href="/aktuelles/">Aktuelles</a>' in p


def test_startseite_ohne_brotkrumen_mit_stand(client, aufbau):
    start = Seite.objects.create(titel="Willkommen", datum=date(2026, 1, 1))
    einstellen(startseite=start, brotkrumen=True)
    assert "Brotkrumen" not in client.get("/").content.decode()
    einstellen(stand_zeigen=True)
    h = client.get("/").content.decode()
    assert "Brotkrumen" not in h and "Stand: <time" in h


def test_stand(client, aufbau):
    einstellen(stand_zeigen=True)
    p = pfadzeile(client.get("/computer").content.decode())
    tag = timezone.localtime(aufbau[0].geaendert)          # Lokalzeit, nicht UTC (kurz vor Mitternacht)
    assert f'Stand: <time datetime="{tag:%Y-%m-%d}">{tag:%d.%m.%Y}</time>' in p
    assert "Brotkrumen" not in p


def test_unsichtbarer_menuepunkt_nicht_im_pfad(client):
    intern = Seite.objects.create(titel="Intern", datum=date(2026, 1, 1), stufe=S(MITGLIEDER), kurzadresse="intern")
    kasten = Menuepunkt.objects.create(beschriftung="Mitglieder", ort=Menuepunkt.LINKS)
    Menuepunkt.objects.create(beschriftung="Intern", seite=intern, obermenue=kasten)
    einstellen(brotkrumen=True)
    u = User.objects.create_user("m", "m@example.org", "pw")
    u.groups.add(Group.objects.get(name="Mitglieder"))
    client.force_login(u)
    p = pfadzeile(client.get("/intern").content.decode())
    assert "<li>Mitglieder</li>" in p


def test_menue_nur_einmal_abgefragt(client, aufbau):
    einstellen(brotkrumen=True)
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    with CaptureQueriesContext(connection) as q:
        client.get("/london")
    assert sum('"seiten_menuepunkt"' in x["sql"] for x in q.captured_queries) == 1
