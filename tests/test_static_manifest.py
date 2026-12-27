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
