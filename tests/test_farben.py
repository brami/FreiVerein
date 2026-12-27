"""Farbschema der Webseite: fertige Schemata, eigene Farben mit Kontrastprüfung."""

import pytest
from django.core.exceptions import ValidationError

from seiten import farben
from seiten.models import Webseite


def test_alle_schemata_gut_lesbar():
    for name, (_, akzent, kopf) in farben.SCHEMATA.items():
        assert farben.kontrast(akzent, "#ffffff") >= 4.5, name
        assert farben.kontrast(akzent, kopf) >= 4.5, name
        assert farben.kontrast(farben.GRAU, kopf) >= 4.5, name


def test_schemata_im_css():
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "static/css/fv.css").read_text()
    for name, (_, akzent, kopf) in farben.SCHEMATA.items():
        if name != "rot":  # Rot steht in :root
            assert f"body.farbe-{name} {{ --akzent: {akzent}; --hell: {kopf}; }}" in css


def test_standard_ist_rot(client, db):
    html = client.get("/").content.decode()
    assert "farbe-rot" in html and "farben.css" not in html


def test_fertiges_schema_als_klasse(client, db):
    w = Webseite.aktuell()
    w.farbschema = "petrol"
    w.save()
    html = client.get("/").content.decode()
    assert "farbe-petrol" in html and "farben.css" not in html


def test_eigene_farben_als_stylesheet(client, db):
    w = Webseite.aktuell()
    w.farbschema, w.akzentfarbe, w.kopffarbe = "eigene", "#004488", "#f0f4fa"
    w.full_clean()
    w.save()
    html = client.get("/").content.decode()
    assert f'/farben.css?v={w.farben_version}' in html
    r = client.get(f"/farben.css?v={w.farben_version}")
    assert r["Content-Type"].startswith("text/css")
    assert r.content.decode().strip() == ":root { --akzent: #004488; --hell: #f0f4fa; }"
    assert "immutable" in r["Cache-Control"]
    assert client.get("/farben.css?v=alt")["Cache-Control"] == "no-cache"


def test_ohne_eigene_farben_leeres_stylesheet(client, db):
    assert client.get("/farben.css").content == b""


@pytest.mark.parametrize("akzent,kopf,feld", [
    ("#ffcc00", "#f4f5f7", "akzentfarbe"),   # Gelb auf Weiß unlesbar
    ("#004488", "#556677", "kopffarbe"),     # dunkle Kopfzeile
    ("#004488", "#b8c8dc", "kopffarbe"),     # grauer Text auf mittelhellem Blau zu schwach
])
def test_eigene_farben_schlecht_lesbar_abgelehnt(db, akzent, kopf, feld):
    w = Webseite.aktuell()
    w.farbschema, w.akzentfarbe, w.kopffarbe = "eigene", akzent, kopf
    with pytest.raises(ValidationError) as e:
        w.full_clean()
    assert feld in e.value.message_dict
    assert "4,5:1" in e.value.message_dict[feld][0]


def test_ungueltige_farbe_abgelehnt(db):
    w = Webseite.aktuell()
    w.farbschema, w.akzentfarbe = "eigene", "red;}body{display:none"
    with pytest.raises(ValidationError):
        w.full_clean()


def test_schlechte_eigene_farbe_ohne_wirkung_bei_fertigem_schema(db):
    w = Webseite.aktuell()
    w.farbschema, w.akzentfarbe = "blau", "#ffff00"
    w.full_clean()  # nur bei „Eigene Farben“ geprüft


def test_fehlermeldungen_bleiben_rot():
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "static/css/fv.css").read_text()
    assert ".errorlist { color: var(--fehler);" in css


def test_farben_css_auch_waehrend_zwei_faktor_einrichtung():
    from seiten.konto import ZweiFaktorPflichtMiddleware

    assert "/farben.css" in ZweiFaktorPflichtMiddleware.HINTERGRUND


def test_verwaltung_mit_farbwaehler(client, db):
    from django.contrib.auth.models import User

    admin = User.objects.create_superuser("adm", "a@example.org", "pw")
    client.force_login(admin)
    html = client.get("/verwaltung/seiten/webseite/1/change/").content.decode()
    assert 'type="color"' in html and 'name="akzentfarbe"' in html
