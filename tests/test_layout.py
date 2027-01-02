"""Tests für Logo, Kopfbild, Seitenleiste und Kopfzeile rechts (FV-5)."""

from datetime import date
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from seiten.menue import menue
from seiten.models import Menuepunkt, Seite, Webseite
from tests.hilfen import MITGLIEDER, stufe as S

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _aufraeumen():
    """Logo und Kopfbild liegen im privaten Speicher – nach jedem Test entfernen."""
    yield
    w = Webseite.objects.filter(pk=1).first()
    if w:
        for f in (w.logo, w.kopfbild, w.favicon):
            if f:
                f.storage.delete(f.name)


def bild(name="logo.jpg", groesse=(1600, 400), fmt="JPEG"):
    img = Image.new("RGB", groesse, (180, 20, 20))
    exif = Image.Exif()
    exif[0x010F] = "Testkamera"
    puffer = BytesIO()
    img.save(puffer, fmt, exif=exif) if fmt == "JPEG" else img.save(puffer, fmt)
    return SimpleUploadedFile(name, puffer.getvalue(), content_type="image/jpeg")


def html(client, pfad="/"):
    return client.get(pfad).content.decode()


# --- Logo und Kopfbild -----------------------------------------------------

def test_ohne_logo_und_kopfbild_wie_bisher(client):
    h = html(client)
    assert 'class="logo"' not in h and 'class="kopfbild"' not in h
    assert '<span class="name">' in h


def test_logo_wird_neu_geschrieben_und_ausgeliefert(client):
    w = Webseite.aktuell()
    w.logo = bild()
    w.save()
    w.refresh_from_db()
    assert w.logo.name.startswith("webseite/logo-")
    with Image.open(w.logo.path) as img:
        assert max(img.size) <= 800 and not img.getexif()       # verkleinert, ohne Metadaten
    url = w.logo_url
    assert url.startswith("/ueber/bild/logo/")
    r = client.get(url)
    assert r.status_code == 200 and "immutable" in r["Cache-Control"]
    h = html(client)
    assert f'<img class="logo" src="{url}" alt="">' in h
    # Logo-Link doppelt zum Namen: für Screenreader und Tab-Taste ausgeblendet
    assert '<a class="kopf-logo" href="/" tabindex="-1" aria-hidden="true">' in h
    # falscher Dateiname, falsche Art
    assert client.get("/ueber/bild/logo/anders.jpg").status_code == 404
    assert client.get(url.replace("/logo/", "/kopfbild/")).status_code == 404
    assert client.get("/ueber/bild/geheim/x.jpg").status_code == 404


def test_neues_logo_neue_adresse_altes_geloescht():
    w = Webseite.aktuell()
    w.logo = bild()
    w.save()
    alt, speicher = w.logo.name, w.logo.storage
    w.logo = bild("zwei.png", fmt="PNG")
    w.save()
    neu = w.logo.name
    assert neu != alt and not speicher.exists(alt)
    w.logo = None
    w.save()
    assert not speicher.exists(neu)


def test_name_ausblenden_nutzt_alt_text(client):
    w = Webseite.aktuell()
    w.name, w.logo, w.name_anzeigen = "deb-support", bild(), False
    w.save()
    h = html(client)
    assert 'alt="deb-support"' in h and '<span class="name">' not in h
    assert '<a class="kopf-logo" href="/">' in h                      # einziger Link zur Startseite


def test_name_bleibt_ohne_logo_trotz_schalter(client):
    w = Webseite.aktuell()
    w.name_anzeigen = False
    w.save()
    assert '<span class="name">' in html(client)


def test_kopfbild(client):
    w = Webseite.aktuell()
    w.kopfbild = bild("band.jpg", (3000, 200))
    w.save()
    assert f'<div class="kopfbild"><img src="{w.kopfbild_url}" alt=""></div>' in html(client)
    assert w.kopfbild.name.startswith("webseite/kopfbild-")


def test_kein_bild_abgelehnt():
    w = Webseite.aktuell()
    w.logo = SimpleUploadedFile("logo.png", b"kein bild")
    with pytest.raises(ValidationError):
        w.full_clean()


def test_ueberschriften_akzent(client):
    assert "ueberschriften-akzent" not in html(client)
    w = Webseite.aktuell()
    w.ueberschriften_akzent = True
    w.save()
    assert "ueberschriften-akzent" in html(client)


def test_verwaltung_einstellungen(client):
    client.force_login(User.objects.create_superuser("admin", "a@example.org", "pw"))
    r = client.get(reverse("admin:seiten_webseite_change", args=[Webseite.aktuell().pk]))
    h = r.content.decode()
    assert r.status_code == 200 and 'name="logo"' in h and 'name="kopfbild"' in h
    assert 'enctype="multipart/form-data"' in h


# --- Orte der Menüpunkte ---------------------------------------------------

@pytest.fixture
def seiten():
    a = Seite.objects.create(titel="Embedded", datum=date(2026, 1, 1), kurzadresse="embedded")
    b = Seite.objects.create(titel="Computer", datum=date(2026, 1, 1), kurzadresse="computer")
    k = Seite.objects.create(titel="Kundenbereich", datum=date(2026, 1, 1), stufe=S(MITGLIEDER),
                             kurzadresse="kunden")
    return a, b, k


def test_kopfzeile_rechts(client, seiten):
    Menuepunkt.objects.create(beschriftung="RequestTracker", ort=Menuepunkt.RECHTS,
                              adresse="https://rt.example.org", neues_fenster=True)
    Menuepunkt.objects.create(beschriftung="Kundenbereich", ort=Menuepunkt.RECHTS, seite=seiten[2])
    h = html(client)
    assert 'aria-label="Weitere Links"' in h and ">RequestTracker</a>" in h
    assert "Kundenbereich" not in h                                 # nur für Mitglieder


def test_seitenleiste_mit_kaesten(client, seiten):
    a, b, k = seiten
    firma = Menuepunkt.objects.create(beschriftung="DEBsupport", ort=Menuepunkt.LINKS, reihenfolge=1)
    Menuepunkt.objects.create(beschriftung="Embedded Systeme", seite=a, obermenue=firma)
    Menuepunkt.objects.create(beschriftung="Computer Systeme", seite=b, obermenue=firma)
    kunden = Menuepunkt.objects.create(beschriftung="Kunden", ort=Menuepunkt.LINKS, reihenfolge=2)
    Menuepunkt.objects.create(beschriftung="Kundenbereich", seite=k, obermenue=kunden)
    Menuepunkt.objects.create(beschriftung="Impressum", ort=Menuepunkt.LINKS, adresse="/impressum",
                              reihenfolge=3)
    h = html(client, "/embedded")
    assert 'class="rahmen mit-seitenleiste"' in h and '<main id="inhalt">' in h
    assert " hat-seitenleiste" in h.split("<body", 1)[1].split(">", 1)[0]   # Rahmen breiter
    assert 'aria-label="Hauptmenü"' in h                            # kein Menü in der Kopfzeile
    assert '<span class="kasten-titel">DEBsupport</span>' in h
    assert '<a href="/embedded" aria-current="page">Embedded Systeme</a>' in h
    assert '<a href="/computer">Computer Systeme</a>' in h          # Kasten: immer offen
    assert "Kunden" not in h                                        # leerer Kasten verschwindet
    assert ">Impressum</a>" in h


def test_ohne_seitenleiste_main_wie_bisher(client):
    h = html(client)
    assert '<main id="inhalt" class="rahmen">' in h and "mit-seitenleiste" not in h
    assert "hat-seitenleiste" not in h


def test_obermenue_mit_ziel_zeigt_unterpunkte_nur_im_bereich(seiten):
    a, b, _ = seiten
    ober = Menuepunkt.objects.create(beschriftung="Systeme", ort=Menuepunkt.LINKS, seite=a)
    Menuepunkt.objects.create(beschriftung="Computer", seite=b, obermenue=ober)
    e = menue(None, "/")["links"][0]
    assert not e.kasten and not e.aktuell
    assert menue(None, "/computer")["links"][0].aktuell


def test_unterpunkt_uebernimmt_ort_und_zieht_mit(seiten):
    ober = Menuepunkt.objects.create(beschriftung="Firma", ort=Menuepunkt.LINKS)
    u = Menuepunkt(beschriftung="Embedded", seite=seiten[0], obermenue=ober)   # Ort: Standard Kopf
    u.full_clean()
    u.save()
    assert u.ort == Menuepunkt.LINKS
    ober.ort = Menuepunkt.KOPF
    ober.full_clean()
    ober.save()
    u.refresh_from_db()
    assert u.ort == Menuepunkt.KOPF


def test_rechts_ohne_unterpunkte_und_ohne_obermenue(seiten):
    with pytest.raises(ValidationError):
        Menuepunkt(beschriftung="Leer", ort=Menuepunkt.RECHTS).full_clean()
    ober = Menuepunkt.objects.create(beschriftung="Firma", ort=Menuepunkt.LINKS)
    Menuepunkt.objects.create(beschriftung="E", seite=seiten[0], obermenue=ober)
    ober.ort = Menuepunkt.RECHTS
    ober.adresse = "/"
    with pytest.raises(ValidationError):
        ober.full_clean()


def test_obermenue_auswahl_nur_kopf_und_seitenleiste():
    feld = Menuepunkt._meta.get_field("obermenue")
    assert feld.get_limit_choices_to() == {"obermenue__isnull": True,
                                           "ort__in": (Menuepunkt.KOPF, Menuepunkt.LINKS)}


def test_kopf_und_seitenleiste_zugleich(client, seiten):
    Menuepunkt.objects.create(beschriftung="Start", adresse="/")
    Menuepunkt.objects.create(beschriftung="Embedded", ort=Menuepunkt.LINKS, seite=seiten[0])
    h = html(client)
    assert 'aria-label="Hauptmenü"' in h and 'aria-label="Seitenmenü"' in h
    assert ">Seitenmenü</button>" in h


def test_konto_menue_aufklappbar(client, settings):
    settings.FV_MAIL_DOMAIN = "verein.example"      # „Mail“ nur mit eigenem Mailserver
    u = User.objects.create_user("v", "v@example.org", "pw", first_name="Vera", last_name="Vorstand")
    u.groups.add(Group.objects.get(name="Vorstand"))
    client.force_login(u)
    h = html(client)
    assert '<details class="konto-menue">' in h and "<summary>Vera Vorstand</summary>" in h
    for ziel in (reverse("konto"), reverse("newsletter_uebersicht"), reverse("mail_uebersicht"),
                 reverse("admin:index"), reverse("account_logout")):
        assert ziel in h
    client.logout()
    h = html(client)
    assert "konto-menue" not in h and ">Anmelden</a>" in h


def test_konto_menue_ohne_bearbeitungsrecht(client):
    u = User.objects.create_user("m", "m@example.org", "pw")
    u.groups.add(Group.objects.get(name="Mitglieder"))
    client.force_login(u)
    h = html(client)
    assert "<summary>m</summary>" in h and reverse("admin:index") not in h


def test_kopf_aufbau_logo_mitte_rechts(client):
    """Logo, Mitte (Name/Slogan, Kopfbild) und rechts sind getrennte Teile – im Raster der Seitenleiste."""
    w = Webseite.aktuell()
    w.logo, w.kopfbild = bild(), bild("band.jpg", (3000, 200))
    w.save()
    h = html(client)
    i_logo, i_mitte, i_bild, i_rechts = (h.index(x) for x in
        ('class="kopf-logo"', 'class="kopf-mitte"', 'class="kopfbild"', 'class="kopf-rechts"'))
    assert i_logo < i_mitte < i_bild < i_rechts


def test_kopf_css_raster_und_nicht_schrumpfen():
    from pathlib import Path
    from django.conf import settings
    css = (Path(settings.BASE_DIR) / "static/css/fv.css").read_text()
    assert ".kopf-logo { flex: none;" in css                          # Logo schrumpft nie
    assert ".kopfbild { flex: 1 1 0;" in css                          # Kopfbild nimmt nur den Rest
    for breite in ("schmal", "mittel", "breit"):
        assert (f"body.hat-seitenleiste.breite-{breite} .kopfzeile {{ display: grid; "
                "grid-template-columns: var(--leiste-spalten);") in css
    assert "body.hat-seitenleiste .kopfzeile > .kopf-logo { grid-column: 1;" in css


def test_name_ausblenden_mit_kopfbild_statt_logo(client):
    """Banner mit Schriftzug als Kopfbild: Name ausschaltbar, Kopfbild wird Link mit dem Namen als alt."""
    w = Webseite.aktuell()
    w.name, w.kopfbild, w.name_anzeigen = "deb-support", bild("band.jpg", (3000, 200)), False
    w.save()
    h = html(client)
    assert '<span class="name">' not in h
    assert f'<a class="kopfbild" href="/"><img src="{w.kopfbild_url}" alt="deb-support"></a>' in h
    assert 'class="kopf-mitte nur-kopfbild"' in h


def test_kopfbild_ohne_schalter_bleibt_dekoration(client):
    w = Webseite.aktuell()
    w.kopfbild = bild("band.jpg", (3000, 200))
    w.save()
    h = html(client)
    assert '<span class="name">' in h and 'nur-kopfbild' not in h
    assert f'<div class="kopfbild"><img src="{w.kopfbild_url}" alt=""></div>' in h


# --- Favicon -------------------------------------------------------------------

def test_ohne_favicon_404_und_keine_links(client):
    assert client.get("/favicon.ico").status_code == 404
    assert client.get("/apple-touch-icon.png").status_code == 404
    assert 'rel="icon"' not in html(client)


def test_favicon_quadratisch_ico_und_apple(client):
    from io import BytesIO
    w = Webseite.aktuell()
    w.favicon = bild("symbol.png", (600, 300), fmt="PNG")          # nicht quadratisch
    w.save()
    w.refresh_from_db()
    assert w.favicon.name.startswith("webseite/favicon-") and w.favicon.name.endswith(".png")
    with Image.open(w.favicon.path) as img:
        assert img.size == (512, 512) and img.mode == "RGBA"
        assert img.getpixel((0, 0))[3] == 0                         # Rand transparent aufgefüllt
    h = html(client)
    assert f'<link rel="icon" href="{w.favicon_url}" type="image/png" sizes="512x512">' in h
    assert '<link rel="icon" href="/favicon.ico" sizes="48x48">' in h
    assert '<link rel="apple-touch-icon" href="/apple-touch-icon.png">' in h
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r["Content-Type"] == "image/x-icon"
    ico = Image.open(BytesIO(r.content))
    assert sorted(ico.info["sizes"]) == [(16, 16), (32, 32), (48, 48)]
    r = client.get("/apple-touch-icon.png")
    with Image.open(BytesIO(r.content)) as a:
        assert a.size == (180, 180) and a.mode == "RGB"               # ohne Transparenz
    assert client.get("/apple-touch-icon-precomposed.png").status_code == 200
    assert client.get(w.favicon_url).status_code == 200


def test_neues_favicon_ersetzt_altes(client):
    w = Webseite.aktuell()
    w.favicon = bild("a.png", (200, 200), fmt="PNG")
    w.save()
    alt, speicher = w.favicon.name, w.favicon.storage
    erstes = client.get("/favicon.ico").content
    w.favicon = bild("b.png", (300, 300), fmt="PNG")
    w.save()
    assert not speicher.exists(alt)
    client.get("/favicon.ico")                                        # neuer Name: neu erzeugt
    w.favicon = None
    w.save()
    assert client.get("/favicon.ico").status_code == 404
    assert erstes


def test_favicon_adresse_nicht_als_kurzadresse():
    from seiten.kurzadressen import gesperrt
    assert gesperrt("favicon.ico") and gesperrt("apple-touch-icon.png")
