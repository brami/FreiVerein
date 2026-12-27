"""Anhänge auf der Seite einbetten: HTML im Sandkasten, PDF mit pdf.js, Bilder.

HTML-Anhänge enthalten eigene Skripte (z. B. eine Reiseplanung mit Karte). Sie dürfen
nie im Ursprung der Webseite laufen, sonst kämen sie an Cookies und Anmeldung.
"""

import io
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from seiten.models import Anhang, Kreis, Seite
from tests.hilfen import MITGLIEDER, stufe as S

pytestmark = pytest.mark.django_db

REISE = (b"<!DOCTYPE html><html><head><title>Reise</title></head><body>"
         b"<h1>Japan</h1><script>document.title='x'</script></body></html>")


def html(name="reise.html", inhalt=REISE):
    return SimpleUploadedFile(name, inhalt, content_type="text/html")


def pdf(name="plan.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 x", content_type="application/pdf")


def bild(name="foto.png"):
    puffer = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(puffer, "PNG")
    return SimpleUploadedFile(name, puffer.getvalue(), content_type="image/png")


@pytest.fixture
def seite():
    return Seite.objects.create(titel="Japan-Reise 2027", inhalt="<p>Unsere Reise</p>")


@pytest.fixture
def vorstand():
    u = User.objects.create_user("vorstand", "v@example.org", "pw")
    u.groups.add(Group.objects.get(name="Vorstand"))
    return u


# ---------------------------------------------------------------- Auslieferung

def test_html_beim_hochladen_zum_einbetten_vorgemerkt(seite):
    assert Anhang.objects.create(seite=seite, datei=html()).einbetten is True
    assert Anhang.objects.create(seite=seite, datei=pdf()).einbetten is False


def test_html_nur_im_sandkasten(client, seite):
    a = Anhang.objects.create(seite=seite, datei=html())
    r = client.get(reverse("anhang", args=[a.pk]))
    assert r.status_code == 200 and r["Content-Type"].startswith("text/html")
    csp = r["Content-Security-Policy"]
    assert csp.startswith("sandbox allow-scripts ") and "allow-same-origin" not in csp
    assert "frame-ancestors 'self'" in csp
    assert r["X-Frame-Options"] == "SAMEORIGIN"
    assert r["Content-Disposition"].startswith("inline")
    assert "no-store" in r["Cache-Control"]


def test_html_hoehenmeldung_eingefuegt_datei_unveraendert(client, seite):
    a = Anhang.objects.create(seite=seite, datei=html())
    inhalt = client.get(reverse("anhang", args=[a.pk])).content
    assert inhalt.index(b"fvHoehe") < inhalt.lower().rindex(b"</body>")
    assert inhalt.count(b"<h1>Japan</h1>") == 1
    assert Path(a.datei.path).read_bytes() == REISE


def test_html_ohne_body_bekommt_zusatz_am_ende(client, seite):
    a = Anhang.objects.create(seite=seite, datei=html(inhalt=b"<p>nur Text</p>"))
    inhalt = client.get(reverse("anhang", args=[a.pk])).content
    assert inhalt.startswith(b"<p>nur Text</p>") and b"fvHoehe" in inhalt


def test_normale_seiten_weiter_nicht_einbettbar(client, seite):
    r = client.get(seite.get_absolute_url())
    assert r["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r["Content-Security-Policy"]
    p = Anhang.objects.create(seite=seite, datei=pdf())
    r = client.get(reverse("anhang", args=[p.pk]))
    assert r["X-Frame-Options"] == "DENY"


def test_pdf_zum_anzeigen_oder_herunterladen(client, seite):
    a = Anhang.objects.create(seite=seite, datei=pdf())
    assert client.get(reverse("anhang", args=[a.pk]))["Content-Disposition"].startswith("attachment")
    r = client.get(a.anzeige_url())
    assert r["Content-Disposition"].startswith("inline") and r["Content-Type"] == "application/pdf"


# ---------------------------------------------------------------- Rechte

def test_rechte_gelten_auch_eingebettet(client):
    max_ = User.objects.create_user("max", "max@example.org", "pw")
    max_.groups.add(S(MITGLIEDER).gruppe)
    mia = User.objects.create_user("mia", "mia@example.org", "pw")
    mia.groups.add(S(MITGLIEDER).gruppe)
    kreis = Kreis.objects.create(name="Japan-Reise 2027")
    kreis.personen.add(max_)
    s = Seite.objects.create(titel="Reise", stufe=S(MITGLIEDER), inhalt="<p>x</p>")
    a = Anhang.objects.create(seite=s, kreis=kreis, datei=html())
    url = reverse("anhang", args=[a.pk])

    assert client.get(url).status_code == 404                       # nicht angemeldet
    client.force_login(mia)
    assert client.get(url).status_code == 404                       # nicht im Kreis
    assert "einbettung-html" not in client.get(s.get_absolute_url()).content.decode()
    client.force_login(max_)
    assert client.get(url).status_code == 200
    assert "einbettung-html" in client.get(s.get_absolute_url()).content.decode()


# ---------------------------------------------------------------- Seite

def test_seite_zeigt_eingebettete_anhaenge(client, seite):
    h = Anhang.objects.create(seite=seite, datei=html(), bezeichnung="Reiseplan")
    p = Anhang.objects.create(seite=seite, datei=pdf(), einbetten=True)
    b = Anhang.objects.create(seite=seite, datei=bild(), einbetten=True)
    liste = Anhang.objects.create(seite=seite, datei=pdf("programm.pdf"))
    seite_html = client.get(seite.get_absolute_url()).content.decode()

    assert f'src="{h.get_absolute_url()}"' in seite_html
    assert 'sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox"' in seite_html
    assert "allow-same-origin" not in seite_html
    assert "js/einbetten.js" in seite_html
    assert f'data-pdf="{p.get_absolute_url()}"' in seite_html and "js/pdf-ansicht.mjs" in seite_html
    assert f'src="{b.bild_url()}"' in seite_html
    assert seite_html.count("In eigenem Fenster öffnen") == 3
    assert f'href="{p.anzeige_url()}"' in seite_html
    # eingebettete stehen nicht noch einmal in der Liste bzw. Galerie
    assert seite.dateien() == [liste]
    assert seite.bilder() == []


def test_ohne_einbettung_keine_skripte(client, seite):
    Anhang.objects.create(seite=seite, datei=pdf())
    seite_html = client.get(seite.get_absolute_url()).content.decode()
    assert "einbetten.js" not in seite_html and "pdf-ansicht.mjs" not in seite_html


# ---------------------------------------------------------------- Bearbeiten

def test_office_dateien_lassen_sich_nicht_einbetten(client, vorstand, seite):
    doc = Anhang.objects.create(seite=seite, datei=SimpleUploadedFile("brief.docx", b"PK"))
    p = Anhang.objects.create(seite=seite, datei=pdf())
    client.force_login(vorstand)
    client.post(reverse("seite_bearbeiten", args=[seite.pk]), {
        "titel": seite.titel, "datum": "2026-12-27", "stufe": "", "inhalt": seite.inhalt,
        "anhang-TOTAL_FORMS": "2", "anhang-INITIAL_FORMS": "2",
        "anhang-MIN_NUM_FORMS": "0", "anhang-MAX_NUM_FORMS": "1000",
        "anhang-0-id": str(doc.pk), "anhang-0-einbetten": "on",
        "anhang-1-id": str(p.pk), "anhang-1-einbetten": "on",
    })
    doc.refresh_from_db()
    p.refresh_from_db()
    assert doc.einbetten is False and p.einbetten is True


def test_bearbeiten_zeigt_einbetten_nur_wo_moeglich(client, vorstand, seite):
    Anhang.objects.create(seite=seite, datei=SimpleUploadedFile("brief.docx", b"PK"))
    Anhang.objects.create(seite=seite, datei=html())
    client.force_login(vorstand)
    seite_html = client.get(reverse("seite_bearbeiten", args=[seite.pk])).content.decode()
    assert seite_html.count('name="anhang-1-einbetten"') == 1
    assert 'name="anhang-0-einbetten"' not in seite_html


def test_eingebettetes_bild_ist_kein_titelbild(seite):
    from seiten.forms import AnhangForm
    b = Anhang.objects.create(seite=seite, datei=bild())
    f = AnhangForm({"bezeichnung": "", "titelbild": "on", "einbetten": "on", "kreis": ""}, instance=b)
    assert f.is_valid()
    assert f.cleaned_data["einbetten"] is True and f.cleaned_data["titelbild"] is False


# ---------------------------------------------------------------- pdf.js

def test_pdfjs_mitgeliefert():
    basis = Path(settings.BASE_DIR) / "static" / "vendor" / "pdfjs"
    for datei in ("pdf.min.mjs", "pdf.worker.min.mjs", "LICENSE", "cmaps", "standard_fonts", "wasm"):
        assert (basis / datei).exists(), datei
    js = (Path(settings.BASE_DIR) / "static" / "js" / "pdf-ansicht.mjs").read_text()
    assert '"../vendor/pdfjs/pdf.min.mjs"' in js and "enableScripting: false" in js


# ------------------------------------------------------------ Seitenbreite
def test_seitenbreite_als_klasse_im_body(client, db):
    from seiten.models import Webseite

    assert 'class="breite-schmal"' in client.get("/").content.decode()
    w = Webseite.aktuell()
    w.seitenbreite = "breit"
    w.save()
    assert 'class="breite-breit"' in client.get("/").content.decode()


def test_seitenbreite_css_vorhanden():
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "static/css/fv.css").read_text()
    for klasse in ("breite-mittel", "breite-breit", "breite-voll"):
        assert f"body.{klasse}" in css
    assert ".einbettung-html, .einbettung-pdf" in css
