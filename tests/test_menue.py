"""Tests für das Menü der Kopf- und Fußzeile (FV-2)."""

from datetime import date

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.urls import reverse

from seiten.menue import menue
from seiten.models import Kreis, Menuepunkt, Seite
from tests.hilfen import MITGLIEDER, VORSTAND, stufe as S

pytestmark = pytest.mark.django_db


def person(name, gruppe=None):
    u = User.objects.create_user(name, f"{name}@example.org", "pw")
    if gruppe:
        u.groups.add(Group.objects.get(name=gruppe))
    return u


@pytest.fixture
def seiten():
    oeff = Seite.objects.create(titel="Über uns", datum=date(2026, 1, 1), kurzadresse="ueber-uns")
    mitgl = Seite.objects.create(titel="Termine", datum=date(2026, 1, 1), stufe=S(MITGLIEDER))
    vorst = Seite.objects.create(titel="Protokolle", datum=date(2026, 1, 1), stufe=S(VORSTAND))
    return oeff, mitgl, vorst


@pytest.fixture
def aufbau(seiten):
    oeff, mitgl, vorst = seiten
    verein = Menuepunkt.objects.create(beschriftung="Verein", reihenfolge=10)
    Menuepunkt.objects.create(beschriftung="Über uns", seite=oeff, obermenue=verein, reihenfolge=1)
    Menuepunkt.objects.create(beschriftung="Termine", seite=mitgl, obermenue=verein, reihenfolge=2)
    intern = Menuepunkt.objects.create(beschriftung="Intern", reihenfolge=20)
    Menuepunkt.objects.create(beschriftung="Protokolle", seite=vorst, obermenue=intern)
    Menuepunkt.objects.create(beschriftung="Start", adresse="/", reihenfolge=1)
    Menuepunkt.objects.create(beschriftung="Mail", adresse="/mail/", stufe=S(MITGLIEDER), reihenfolge=30)
    Menuepunkt.objects.create(beschriftung="Kontakt", ort=Menuepunkt.FUSS, seite=oeff)
    Menuepunkt.objects.create(beschriftung="Verband", ort=Menuepunkt.FUSS,
                              adresse="https://kfv-dueren.example", neues_fenster=True)
    Menuepunkt.objects.create(beschriftung="Alt", adresse="/alt/", aktiv=False)
    return verein


def namen(eintraege):
    return [(e.beschriftung, [u.beschriftung for u in e.unterpunkte]) for e in eintraege]


# --- Sichtbarkeit ----------------------------------------------------------

def test_oeffentlich(aufbau):
    m = menue(None)
    assert namen(m["kopf"]) == [("Start", []), ("Verein", ["Über uns"])]
    assert [e.beschriftung for e in m["fuss"]] == ["Kontakt", "Verband"]


def test_mitglied(aufbau):
    m = menue(person("m", "Mitglieder"))
    assert namen(m["kopf"]) == [("Start", []), ("Verein", ["Über uns", "Termine"]), ("Mail", [])]


def test_vorstand(aufbau):
    m = menue(person("v", "Vorstand"))
    assert [e.beschriftung for e in m["kopf"]] == ["Start", "Verein", "Intern", "Mail"]


def test_kreis(seiten):
    oeff, mitgl, _ = seiten
    k = Kreis.objects.create(name="Jugendwarte")
    mitgl.kreis = k
    mitgl.save()
    Menuepunkt.objects.create(beschriftung="Termine", seite=mitgl)
    m1, m2 = person("m1", "Mitglieder"), person("m2", "Mitglieder")
    k.personen.add(m2)
    assert menue(m1)["kopf"] == []
    assert [e.beschriftung for e in menue(m2)["kopf"]] == ["Termine"]


def test_obermenue_mit_nicht_lesbarem_ziel_bleibt_ohne_link(seiten):
    oeff, mitgl, _ = seiten
    ober = Menuepunkt.objects.create(beschriftung="Mitglieder", seite=mitgl)
    Menuepunkt.objects.create(beschriftung="Über uns", seite=oeff, obermenue=ober)
    e = menue(None)["kopf"][0]
    assert e.beschriftung == "Mitglieder" and e.ziel is None
    assert menue(person("m", "Mitglieder"))["kopf"][0].ziel == f"/seite/{mitgl.pk}/"


def test_links_nutzen_kurzadresse_und_aktuell(aufbau, seiten):
    oeff = seiten[0]
    m = menue(None, "/ueber-uns")
    verein = m["kopf"][1]
    assert verein.unterpunkte[0].ziel == "/ueber-uns"
    assert verein.aktuell and not verein.selbst_aktuell and verein.unterpunkte[0].selbst_aktuell
    # auch über die Nummer
    assert menue(None, f"/seite/{oeff.pk}/")["kopf"][1].aktuell


# --- Darstellung -----------------------------------------------------------

def test_darstellung(client, aufbau):
    r = client.get("/ueber-uns")
    html = r.content.decode()
    assert 'aria-label="Hauptmenü"' in html and "js/menue.js" in html
    assert "<summary>Verein</summary>" in html
    assert '<a href="/ueber-uns" aria-current="page">Über uns</a>' in html
    assert "Protokolle" not in html and ">Mail<" not in html
    assert '<a href="https://kfv-dueren.example" target="_blank" rel="noopener">Verband</a>' in html


def test_ohne_menuepunkte_keine_leiste(client):
    assert 'aria-label="Hauptmenü"' not in client.get("/").content.decode()


def test_eine_abfrage_fuer_das_menue(aufbau, django_assert_num_queries):
    with django_assert_num_queries(1):
        menue(None)


def test_verwaltung_zeigt_baum(client, aufbau):
    admin = User.objects.create_superuser("admin", "a@example.org", "pw")
    client.force_login(admin)
    r = client.get(reverse("admin:seiten_menuepunkt_changelist"))
    assert r.status_code == 200
    html = r.content.decode()
    assert "↳ Über uns" in html and "Mitglieder" in html


# --- Prüfung ---------------------------------------------------------------

@pytest.mark.parametrize("werte,feld", [
    ({"adresse": "javascript:alert(1)"}, "adresse"),
    ({"adresse": "//fremd.example/x"}, "adresse"),
    ({"adresse": "ftp://x.example"}, "adresse"),
    ({"ort": Menuepunkt.FUSS}, "seite"),                       # Fuß ohne Ziel
])
def test_ungueltig(werte, feld):
    p = Menuepunkt(beschriftung="X", **werte)
    with pytest.raises(ValidationError) as e:
        p.full_clean()
    assert feld in e.value.message_dict


def test_seite_und_adresse_zugleich(seiten):
    with pytest.raises(ValidationError) as e:
        Menuepunkt(beschriftung="X", seite=seiten[0], adresse="/").full_clean()
    assert "adresse" in e.value.message_dict


def test_stufe_nur_bei_adressen(seiten):
    with pytest.raises(ValidationError) as e:
        Menuepunkt(beschriftung="X", seite=seiten[0], stufe=S(MITGLIEDER)).full_clean()
    assert "stufe" in e.value.message_dict


def test_nur_eine_unterebene(seiten):
    a = Menuepunkt.objects.create(beschriftung="A")
    b = Menuepunkt.objects.create(beschriftung="B", adresse="/", obermenue=a)
    with pytest.raises(ValidationError):
        Menuepunkt(beschriftung="C", adresse="/", obermenue=b).full_clean()
    # ein Obermenü mit Unterpunkten kann nicht selbst Unterpunkt werden oder in den Fuß
    a2 = Menuepunkt.objects.create(beschriftung="A2")
    a.obermenue = a2
    with pytest.raises(ValidationError):
        a.full_clean()
    a.obermenue = None
    a.ort = Menuepunkt.FUSS
    a.adresse = "/"
    with pytest.raises(ValidationError):
        a.full_clean()


def test_fuss_ohne_unterpunkte(seiten):
    fuss = Menuepunkt.objects.create(beschriftung="F", ort=Menuepunkt.FUSS, adresse="/")
    with pytest.raises(ValidationError):
        Menuepunkt(beschriftung="U", adresse="/", obermenue=fuss).full_clean()
    # Unterpunkte übernehmen den Ort ihres Obermenüs (FV-5)
    u = Menuepunkt(beschriftung="U", ort=Menuepunkt.FUSS, adresse="/",
                   obermenue=Menuepunkt.objects.create(beschriftung="K"))
    u.full_clean()
    assert u.ort == Menuepunkt.KOPF


def test_gueltige_adressen():
    for a in ["/", "/newsletter/", "https://kfv.example/seite?x=1", "http://alt.example"]:
        Menuepunkt(beschriftung="X", adresse=a).full_clean()


# --- Löschen ---------------------------------------------------------------

def test_seite_im_menue_nicht_loeschbar(client, seiten):
    oeff = seiten[0]
    m = Menuepunkt.objects.create(beschriftung="Über uns", seite=oeff)
    with pytest.raises(ProtectedError):
        oeff.delete()
    vorstand = person("v", "Vorstand")
    client.force_login(vorstand)
    url = reverse("seite_loeschen", args=[oeff.pk])
    r = client.get(url)
    html = r.content.decode()
    assert "steht im Menü" in html and "Endgültig löschen" not in html
    assert reverse("admin:seiten_menuepunkt_change", args=[m.pk]) in html
    r = client.post(url, follow=True)
    assert Seite.objects.filter(pk=oeff.pk).exists()
    assert "kann nicht gelöscht werden" in r.content.decode()
    # keine vorgemerkte Kurzadresse durch den abgebrochenen Versuch
    from seiten.models import Weiterleitung
    assert not Weiterleitung.objects.exists()
    # nach dem Entfernen aus dem Menü geht es
    m.delete()
    client.post(url)
    assert not Seite.objects.filter(pk=oeff.pk).exists()


def test_bearbeiten_zeigt_menuehinweis(client, seiten):
    oeff = seiten[0]
    Menuepunkt.objects.create(beschriftung="Über uns", seite=oeff, ort=Menuepunkt.FUSS)
    client.force_login(person("v", "Vorstand"))
    html = client.get(reverse("seite_bearbeiten", args=[oeff.pk])).content.decode()
    assert "Diese Seite steht im Menü" in html and "Fußzeile – Über uns" in html


def test_verwaltung_nur_mit_bearbeitungsrecht(client):
    client.force_login(person("m", "Mitglieder"))
    assert client.get(reverse("admin:seiten_menuepunkt_changelist")).status_code in (302, 403)
    client.force_login(person("v", "Vorstand"))
    assert client.get(reverse("admin:seiten_menuepunkt_changelist")).status_code == 200
