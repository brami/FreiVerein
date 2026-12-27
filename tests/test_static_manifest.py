"""Statische Dateien bekommen im Betrieb eine Prüfsumme im Namen (Browser-Cache nach Updates)."""

from django.conf import settings
from django.core.management import call_command
from django.test import override_settings


def test_betrieb_nutzt_manifest():
    import config.settings as betrieb

    assert betrieb.STORAGES["staticfiles"]["BACKEND"].endswith("ManifestStaticFilesStorage")


def test_collectstatic_und_seite_mit_pruefsumme(tmp_path, client, db):
    speicher = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }
    with override_settings(STATIC_ROOT=tmp_path, STORAGES=speicher):
        call_command("collectstatic", interactive=False, verbosity=0)
        assert (tmp_path / "staticfiles.json").exists()
        assert (tmp_path / "css" / "fv.css").exists()  # Fehlerseiten nutzen den festen Namen
        html = client.get("/").content.decode()
    assert "/static/css/fv." in html and "/static/css/fv.css" not in html


def test_alle_seiten_mit_manifest(tmp_path, client, db):
    """Jede {% static %}-Angabe braucht einen Manifest-Eintrag – sonst Fehler 500 im Betrieb
    (so geschehen mit dem Ordner vendor/tinymce im Bearbeiten-Formular)."""
    from django.contrib.auth.models import Group, User

    from seiten.models import Anhang, Seite

    speicher = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }
    seite = Seite.objects.create(titel="Test", inhalt="<p>x</p>")
    from django.core.files.base import ContentFile
    Anhang.objects.create(seite=seite, datei=ContentFile(b"<html><body>x</body></html>", name="a.html"))
    vera = User.objects.create_user("vera", "vera@example.org", "pw")
    vera.groups.add(Group.objects.get(name="Vorstand"))
    client.force_login(vera)
    with override_settings(STATIC_ROOT=tmp_path, STORAGES=speicher):
        call_command("collectstatic", interactive=False, verbosity=0)
        for url in ("/", seite.get_absolute_url(), f"/seite/{seite.pk}/bearbeiten/", "/seite/neu/"):
            r = client.get(url)
            assert r.status_code == 200, url
        html = client.get(f"/seite/{seite.pk}/bearbeiten/").content.decode()
    assert 'data-basis="/static/vendor/tinymce"' in html
