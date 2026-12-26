"""Tests für Kurzadressen und Weiterleitungen (FV-1)."""

from datetime import date
from io import StringIO

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import get_resolver, reverse

from seiten import kurzadressen
from seiten.forms import SeiteForm
from seiten.models import Seite, Weiterleitung
from tests.hilfen import MITGLIEDER, formwert, stufe as S

pytestmark = pytest.mark.django_db


@pytest.fixture
def vorstand():
    u = User.objects.create_user("vorstand", "v@example.org", "pw")
    u.groups.add(Group.objects.get(name="Vorstand"))
    return u


@pytest.fixture
def mitglied():
    u = User.objects.create_user("mitglied", "m@example.org", "pw")
    u.groups.add(Group.objects.get(name="Mitglieder"))
    return u


@pytest.fixture
def impressum():
    return Seite.objects.create(titel="Impressum", datum=date(2026, 1, 1), stufe=None,
                                kurzadresse="impressum", inhalt="<p>Verein</p>")


@pytest.fixture
def intern():
    return Seite.objects.create(titel="Protokoll", datum=date(2026, 2, 1), stufe=S(MITGLIEDER),
                                kurzadresse="protokoll", inhalt="<p>Geheim</p>")


def formdaten(**werte):
    daten = {
        "titel": "Über uns", "datum": "2026-03-01", "stufe": "", "kreis": "",
        "kurzadresse": "", "inhalt": "<p>Text</p>",
        "anhang-TOTAL_FORMS": "0", "anhang-INITIAL_FORMS": "0",
        "anhang-MIN_NUM_FORMS": "0", "anhang-MAX_NUM_FORMS": "1000",
    }
    daten.update(werte)
    return daten


# --- Aufruf ----------------------------------------------------------------

def test_kurzadresse_zeigt_seite(client, impressum):
    r = client.get("/impressum")
    assert r.status_code == 200 and b"Verein" in r.content
    assert f'<link rel="canonical" href="{settings.FV_BASIS_URL}/impressum">' in r.content.decode()


def test_nummer_bleibt_gueltig_mit_canonical(client, impressum):
    r = client.get(reverse("seite", args=[impressum.pk]))
    assert r.status_code == 200
    assert f'href="{settings.FV_BASIS_URL}/impressum"' in r.content.decode()


def test_get_absolute_url(impressum):
    assert impressum.get_absolute_url() == "/impressum"
    ohne = Seite.objects.create(titel="Ohne", datum=date(2026, 1, 1))
    assert ohne.get_absolute_url() == f"/seite/{ohne.pk}/"


@pytest.mark.parametrize("pfad", ["/impressum/", "/Impressum", "/IMPRESSUM/"])
def test_schreibweisen_leiten_um(client, impressum, pfad):
    r = client.get(pfad + "?x=1")
    assert r.status_code == 301 and r["Location"] == "/impressum?x=1"


def test_unbekannt_404(client):
    assert client.get("/gibt-es-nicht").status_code == 404
    assert client.get("/a/b/c").status_code == 404


def test_geschuetzt_404_ohne_recht(client, intern, mitglied):
    assert client.get("/protokoll").status_code == 404
    client.force_login(mitglied)
    assert client.get("/protokoll").status_code == 200


@pytest.mark.parametrize("pfad,ziel", [("/konto", "/konto/"), ("/ueber", "/ueber/")])
def test_routen_ohne_schraegstrich_wie_bisher(client, pfad, ziel):
    r = client.get(pfad)
    assert r.status_code == 301 and r["Location"] == ziel


def test_routen_unveraendert(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/ueber/").status_code == 200


# --- Weiterleitungen -------------------------------------------------------

def test_alte_adresse_leitet_weiter_und_zaehlt(client, impressum):
    Weiterleitung.objects.create(pfad="node/12", seite=impressum, art=Weiterleitung.ALT)
    r = client.get("/node/12")
    assert r.status_code == 301 and r["Location"] == "/impressum"
    client.get("/Node/12/")                       # normalisiert → 301 auf /node/12
    client.get("/node/12")
    w = Weiterleitung.objects.get(pfad="node/12")
    assert w.aufrufe == 2 and w.zuletzt is not None


def test_weiterleitung_verraet_geschuetzte_seite_nicht(client, intern, mitglied):
    Weiterleitung.objects.create(pfad="alt/protokoll", seite=intern)
    assert client.get("/alt/protokoll").status_code == 404
    client.force_login(mitglied)
    r = client.get("/alt/protokoll")
    assert r.status_code == 301 and r["Location"] == "/protokoll"


def test_umbenennen_legt_weiterleitung_an(client, impressum):
    impressum.kurzadresse = "kontakt"
    impressum.save()
    w = Weiterleitung.objects.get(pfad="impressum")
    assert w.seite_id == impressum.pk and w.art == Weiterleitung.UMBENANNT
    r = client.get("/impressum")
    assert r.status_code == 301 and r["Location"] == "/kontakt"
    # zurück: die eigene Weiterleitung verschwindet, keine neue für die eigene Adresse
    impressum.kurzadresse = "impressum"
    impressum.save()
    assert set(Weiterleitung.objects.values_list("pfad", flat=True)) == {"kontakt"}
    assert client.get("/impressum").status_code == 200


def test_kurzadresse_entfernen_leitet_auf_nummer(client, impressum):
    impressum.kurzadresse = None
    impressum.save()
    r = client.get("/impressum")
    assert r.status_code == 301 and r["Location"] == f"/seite/{impressum.pk}/"


def test_titel_aendern_aendert_kurzadresse_nicht(impressum):
    impressum.titel = "Impressum und Kontakt"
    impressum.save()
    impressum.refresh_from_db()
    assert impressum.kurzadresse == "impressum" and not Weiterleitung.objects.exists()


def test_geloeschte_seite_410_und_wiederherstellen(client, impressum):
    Weiterleitung.objects.create(pfad="node/1", seite=impressum)
    nr = impressum.pk
    impressum.delete()
    assert client.get("/impressum").status_code == 410
    assert client.get("/node/1").status_code == 410
    w = Weiterleitung.objects.get(pfad="impressum")
    assert w.art == Weiterleitung.GELOESCHT and w.seite_id == nr
    # Adresse bleibt belegt
    neu = Seite(titel="Neu", datum=date(2026, 1, 1), kurzadresse="impressum")
    with pytest.raises(ValidationError) as e:
        neu.full_clean()
    assert "gelöschten Seite" in str(e.value)
    # Wiederherstellen holt Kurzadresse und Weiterleitungen zurück
    call_command("seite_wiederherstellen", str(nr), stdout=StringIO())
    assert client.get("/impressum").status_code == 200
    assert client.get("/node/1")["Location"] == "/impressum"
    assert not Weiterleitung.objects.filter(pfad="impressum").exists()


def test_wiederherstellen_bei_vergebener_kurzadresse(impressum):
    nr = impressum.pk
    impressum.delete()
    Weiterleitung.objects.filter(pfad="impressum").delete()     # Administrator gibt frei
    Seite.objects.create(titel="Anderes", datum=date(2026, 1, 1), kurzadresse="impressum")
    out = StringIO()
    call_command("seite_wiederherstellen", str(nr), stdout=out)
    assert "anders vergeben" in out.getvalue()
    assert Seite.objects.get(pk=nr).kurzadresse is None


def test_weiterleitung_ohne_ziel_410(client):
    Weiterleitung.objects.create(pfad="alt/weg", seite=None)
    assert client.get("/alt/weg").status_code == 410


# --- Prüfung ---------------------------------------------------------------

@pytest.mark.parametrize("wert,ok", [
    ("impressum", True), ("ueber-uns-vorstand", True), ("2026", True),
    ("a", False), ("Impressum", False), ("über", False), ("a--b", False), ("-a", False),
    ("a/b", False), ("x" * 61, False),
])
def test_format(wert, ok):
    if ok:
        kurzadressen.pruefe_kurzadresse(wert)
    else:
        with pytest.raises(ValidationError):
            kurzadressen.pruefe_kurzadresse(wert)


def test_alle_routen_sind_gesperrt():
    """Jede Route (außer der Sammelroute) verdeckt sonst eine Kurzadresse."""
    muster = get_resolver().url_patterns
    assert muster[-1].name == "kurzadresse", "Die Sammelroute muss die letzte sein"
    for m in muster[:-1]:
        teil = str(m.pattern).split("/")[0]
        if teil and "<" not in teil:
            assert kurzadressen.gesperrt(teil), teil
    for wort in ["seite", "konto", "newsletter", "anhang", "mail", "health", "gesund", "ueber",
                 "anmelden", "static", ".well-known", "verwaltung", "admin"]:
        assert kurzadressen.gesperrt(wort), wort


@pytest.mark.parametrize("wort", ["seite", "konto", "health", "static"])
def test_gesperrtes_wort_im_formular(wort):
    f = SeiteForm(data=formdaten(kurzadresse=wort))
    assert not f.is_valid() and "verwendet die Webseite selbst" in str(f.errors["kurzadresse"])


def test_formular_vereinheitlicht_und_leer_ist_none(impressum):
    f = SeiteForm(data=formdaten(kurzadresse=" /Ueber-Uns/ "))
    assert f.is_valid(), f.errors
    assert f.cleaned_data["kurzadresse"] == "ueber-uns"
    f = SeiteForm(data=formdaten(kurzadresse=""))
    assert f.is_valid() and f.cleaned_data["kurzadresse"] is None
    s1 = f.save()
    s2 = SeiteForm(data=formdaten(titel="Zwei")).save()     # zwei Seiten ohne Kurzadresse
    assert s1.kurzadresse is None and s2.kurzadresse is None


def test_belegt_durch_andere_seite(impressum):
    f = SeiteForm(data=formdaten(kurzadresse="impressum"))
    assert not f.is_valid() and "schon eine andere Seite" in str(f.errors["kurzadresse"])


def test_belegt_durch_weiterleitung_anderer_seite(impressum):
    Weiterleitung.objects.create(pfad="ueber-uns", seite=impressum)
    f = SeiteForm(data=formdaten(kurzadresse="ueber-uns"))
    assert not f.is_valid() and "Impressum" in str(f.errors["kurzadresse"])


def test_eigene_fruehere_adresse_wieder_nutzbar(impressum):
    impressum.kurzadresse = "kontakt"
    impressum.save()
    f = SeiteForm(data=formdaten(titel="Impressum", kurzadresse="impressum"), instance=impressum)
    assert f.is_valid(), f.errors


def test_bearbeiten_speichert_kurzadresse(client, vorstand):
    client.force_login(vorstand)
    r = client.post(reverse("seite_neu"), formdaten(kurzadresse="ueber-uns", stufe=formwert("Öffentlich")))
    assert r.status_code == 302 and r["Location"] == "/ueber-uns"
    assert Seite.objects.get(kurzadresse="ueber-uns").titel == "Über uns"
    r = client.get(reverse("seite_neu"))
    assert b"aus dem Titel vorschlagen" in r.content and b"js/kurzadresse.js" in r.content


def test_weiterleitung_pruefung():
    s = Seite.objects.create(titel="X", datum=date(2026, 1, 1), kurzadresse="xseite")
    w = Weiterleitung(pfad="https://alt.example/Verein/Vorstand/?a=1", seite=s)
    w.full_clean()
    assert w.pfad == "verein/vorstand"
    for pfad, text in [("konto/alt", "verwendet die Webseite selbst"), ("/xseite", "Kurzadresse der Seite")]:
        with pytest.raises(ValidationError) as e:
            Weiterleitung(pfad=pfad, seite=s).full_clean()
        assert text in str(e.value)


def test_verwaltung_weiterleitungen_nur_administrator(client, vorstand):
    client.force_login(vorstand)
    url = reverse("admin:seiten_weiterleitung_changelist")
    assert client.get(url).status_code in (302, 403)
    admin = User.objects.create_superuser("admin", "a@example.org", "pw")
    client.force_login(admin)
    Weiterleitung.objects.create(pfad="node/9", seite=None)
    r = client.get(url)
    assert r.status_code == 200 and b"/node/9" in r.content


# --- Import ----------------------------------------------------------------

def test_import(tmp_path, impressum):
    andere = Seite.objects.create(titel="Termine", datum=date(2026, 1, 1))
    Weiterleitung.objects.create(pfad="termine", seite=impressum)
    datei = tmp_path / "w.csv"
    datei.write_text(
        "alter_pfad;seiten_nr\n"
        "node/12;%d\n"
        "https://alt.example/Verein/Vorstand/;%d\n"
        "termine;%d\n"
        "konto/x;%d\n"
        "impressum;%d\n"
        "node/99;999\n" % (impressum.pk, impressum.pk, andere.pk, andere.pk, andere.pk),
        encoding="utf-8")
    out, err = StringIO(), StringIO()
    call_command("weiterleitungen_importieren", str(datei), "--probe", stdout=out, stderr=err)
    assert "Probe" in out.getvalue() and Weiterleitung.objects.count() == 1
    call_command("weiterleitungen_importieren", str(datei), stdout=out, stderr=err)
    assert "2 neu, 1 umgestellt, 0 unverändert, 3 Fehler" in out.getvalue()
    assert Weiterleitung.objects.get(pfad="verein/vorstand").seite_id == impressum.pk
    assert Weiterleitung.objects.get(pfad="termine").seite_id == andere.pk
    fehler = err.getvalue()
    assert "Zeile 5" in fehler and "Zeile 6" in fehler and "999" in fehler
