"""Tests für die Übernahme aus Drupal (drupal_importieren)."""

import io
import json
from datetime import date

import pytest
from django.core.management import call_command
from PIL import Image

from seiten.models import Anhang, Menuepunkt, Seite, Stufe, Webseite, Weiterleitung

pytestmark = pytest.mark.django_db

SEITEN = """nid\ttyp\tveroeffentlicht\terstellt\tgeaendert\ttitel
1\tarticle\t1\t2025-05-26 10:32:16\t2026-01-16 13:55:23\tFörderverein gegründet
6\tarticle\t1\t2025-05-28 21:11:38\t2026-01-02 23:37:33\tGründungsprotokoll
7\tarticle\t1\t2025-12-31 23:51:13\t2026-01-02 23:55:52\tFrohes neues Jahr
5\tpage\t1\t2026-01-01 14:52:49\t2026-01-03 11:44:21\tDatenschutzerklärung
9\tarticle\t1\t2026-01-03 11:10:07\t2026-01-03 11:49:54\tHinweise zur Benutzung
14\tpage\t1\t2026-02-12 17:49:58\t2026-02-17 10:28:37\tAufnahmeauftrag
17\tarticle\t1\t2026-02-20 18:17:19\t2026-04-16 15:43:53\tSpenden für die Jugendarbeit
20\tarticle\t0\t2026-03-01 10:00:00\t2026-03-01 10:00:00\tEntwurf
"""
ADRESSEN = """systempfad\tadresse\tstatus
/media/5/edit\t/pdf/Aufnahmeantrag.pdf\t1
/node/14\t/Aufnahmeauftrag\t1
/node/17\t/Spenden\t1
/node/5\t/datenschutzerklärung\t1
/node/9\t/anleitung\t1
"""
ANHAENGE = """nid\tfeld\tdelta\tfid\tdateiname\turi\ttyp\tbytes
6\tfield_dateianhang\t0\t5\tGruendungsprotokoll.pdf\tprivate://2026-01/Gruendungsprotokoll.pdf\tapplication/pdf\t9
7\tfield_image\t0\t6\tIMG_0167.jpeg\tpublic://2026-01/IMG_0167.jpeg\timage/jpeg\t100
14\tfield_dateianhang\t0\t12\tAufnahmeantrag.pdf\tprivate://2026-02/Aufnahmeantrag.pdf\tapplication/pdf\t9
14\tfield_dateianhang\t1\t3\tgeneric.png\tpublic://media-icons/generic/generic.png\timage/png\t9
"""
TAGS = """nid\tfeld\ttid\tname
1\tfield_tags\t1\tNews
6\tfield_tags\t3\tVorstand
6\tfield_tags\t1\tNews
7\tfield_tags\t1\tNews
7\tfield_tags\t9\tUnbekannt
"""
TEXTE = {
    1: '<p>Gegründet.</p><p>&nbsp;</p><ul><li data-list-item-id="e1">Vorsitzende</li></ul><p>Also neuen Vorstand</p>',
    6: "<p>Hier ist das Gründungsprotokoll</p>",
    7: "<p>Frohes neues Jahr</p>",
    5: "<p>Datenschutz</p>",
    9: "<p>Drupal-Hinweise</p>",
    14: '<p><a href="/system/files/2026-02/Aufnahmeantrag.pdf">PDF-Datei</a> und <a href="/Spenden">Spenden</a>'
        ' und <a href="/node/1">Gründung</a> <a href="mailto:vorstand@example.org">Mail</a></p>',
    17: "<p>Jugendfeuewehr Gruppe 1</p>",
}
PLAN = {
    "standard_stufe": "Mitglieder",
    "tags": {"News": "Öffentlich", "Vorstand": "Vorstand"},
    "ersetzen": [["Aufnahmeauftrag", "Aufnahmeantrag"], ["Jugendfeuewehr", "Jugendfeuerwehr"],
                 ["Also neuen Vorstand", "Als neuer Vorstand"]],
    "seiten": {
        "5": {"titel": "Datenschutz", "kurzadresse": "datenschutz", "stufe": "Öffentlich"},
        "9": {"weglassen": True},
        "14": {"kurzadresse": "aufnahmeantrag", "stufe": "Öffentlich"},
        "17": {"stufe": "Öffentlich", "angeheftet": True, "datum_zeigen": False},
    },
    "webseite": {"datenschutz": 5},
    "startseite": {"titel": "Willkommen", "inhalt": "<p>Förderverein</p>"},
    "menue": [{"ort": "kopf", "beschriftung": "Mitglied werden", "seite": 14},
              {"ort": "kopf", "beschriftung": "Aktuelles", "adresse": "/aktuelles/"},
              {"ort": "kopf", "beschriftung": "Hinweise", "seite": 9},
              {"ort": "kopf", "beschriftung": "Verein",
               "unterpunkte": [{"beschriftung": "Spenden", "seite": 17},
                               {"beschriftung": "Status", "adresse": "https://status.example.org",
                                "neues_fenster": True}]}],
    "weiterleitungen": {"pdf/Aufnahmeantrag.pdf": 14},
    "dateien": {"17": [12, 99]},
    "formulare": [
        {"name": "Kontakt", "einleitung": "Schreiben Sie uns.", "empfaenger": "info@example.org",
         "aufbau": {"abschnitte": [{"felder": [{"id": "name", "art": "text", "text": "Name", "pflicht": True},
                                               {"id": "email", "art": "email", "text": "E-Mail"}]}]},
         "seiten": [17]},
        {"name": "Kaputt", "aufbau": {"abschnitte": []}},
    ],
}


def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def export(tmp_path):
    d = tmp_path / "inhalte"
    (d / "dateien").mkdir(parents=True)
    (d / "seiten.tsv").write_text(SEITEN, encoding="utf-8")
    (d / "adressen.tsv").write_text(ADRESSEN, encoding="utf-8")
    (d / "anhaenge.tsv").write_text(ANHAENGE, encoding="utf-8")
    (d / "tags.tsv").write_text(TAGS, encoding="utf-8")
    for nid, text in TEXTE.items():
        (d / f"node-{nid}.html").write_text(text, encoding="utf-8")
    (d / "dateien" / "5-Gruendungsprotokoll.pdf").write_bytes(b"%PDF-1.4 x")
    (d / "dateien" / "12-Aufnahmeantrag.pdf").write_bytes(b"%PDF-1.4 y")
    (d / "dateien" / "6-IMG_0167.jpeg").write_bytes(_jpeg())
    (d / "dateien" / "3-generic.png").write_bytes(b"x")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")
    yield tmp_path, plan
    for a in Anhang.objects.all():
        for f in (a.datei, a.bild, a.vorschaubild):
            if f:
                f.storage.delete(f.name)


def importieren(export, *extra):
    d, plan = export
    out = io.StringIO()
    call_command("drupal_importieren", str(d), "--plan", str(plan), *extra, stdout=out)
    return out.getvalue()


def seite(nid):
    return Seite.objects.get(pk=Weiterleitung.objects.get(pfad=f"node/{nid}").seite_id)


def test_seiten_mit_datum_stufe_und_kurzadresse(export):
    out = importieren(export)
    assert "Übernahme abgeschlossen" in out
    mitglieder, vorstand = Stufe.objects.get(name="Mitglieder"), Stufe.objects.get(name="Vorstand")
    s = seite(1)
    assert s.datum == date(2025, 5, 26) and s.stufe is None             # Tag News
    assert seite(6).stufe == vorstand                                    # strengster Tag gewinnt
    assert seite(7).stufe is None
    assert seite(17).stufe is None and seite(17).angeheftet
    assert not seite(17).datum_zeigen and seite(1).datum_zeigen
    assert seite(17).kurzadresse == "spenden"                            # aus /Spenden
    a = seite(14)
    assert a.titel == "Aufnahmeantrag" and a.kurzadresse == "aufnahmeantrag"
    assert seite(5).titel == "Datenschutz" and seite(5).kurzadresse == "datenschutz"
    assert not Weiterleitung.objects.filter(pfad="node/9").exists()       # weggelassen
    assert not Seite.objects.filter(titel="Entwurf").exists()
    assert "Unbekannt" in out and "nicht zugeordnet" in out
    assert mitglieder  # vorhanden (Standard-Stufen)


def test_text_bereinigt_und_korrigiert(export):
    importieren(export)
    t = seite(1).inhalt
    assert "data-list-item-id" not in t and "&nbsp;" not in t and "<p></p>" not in t
    assert "Als neuer Vorstand" in t
    assert "Jugendfeuerwehr Gruppe 1" in seite(17).inhalt


def test_anhaenge_und_links(export):
    importieren(export)
    a = seite(14)
    pdf = a.anhaenge.get()                                               # generic.png nicht
    assert pdf.dateiname == "Aufnahmeantrag.pdf"
    assert f'href="{pdf.get_absolute_url()}"' in a.inhalt
    assert f'href="{seite(17).get_absolute_url()}"' in a.inhalt          # /Spenden → /spenden
    assert f'href="{seite(1).get_absolute_url()}"' in a.inhalt           # /node/1
    assert "mailto:vorstand@example.org" in a.inhalt
    bild = seite(7).anhaenge.get()
    assert bild.ist_bild and bild.bild and bild.vorschaubild             # wie beim Hochladen
    assert seite(6).anhaenge.get().dateiname == "Gruendungsprotokoll.pdf"


def test_weiterleitungen(client, export):
    importieren(export)
    assert client.get("/node/17").url == "/spenden"
    assert client.get("/Spenden").url == "/spenden"                      # Großschreibung
    r = client.get("/Aufnahmeauftrag")
    assert r.status_code == 301 and r.url == "/aufnahmeauftrag"
    assert client.get("/aufnahmeauftrag").url == "/aufnahmeantrag"
    r = client.get("/datenschutzerklärung")                              # Umlaut, %-kodiert gespeichert
    assert r.status_code == 301 and r.url == "/datenschutz"
    assert client.get("/pdf/Aufnahmeantrag.pdf").status_code == 301
    assert client.get("/anleitung").status_code == 410                   # Seite weggelassen


def test_weiterleitung_auf_geschuetzte_seite_nur_mit_recht(client, export):
    importieren(export)
    assert client.get("/node/6").status_code == 404                      # Vorstand


def test_webseite_startseite_menue(export):
    out = importieren(export)
    w = Webseite.aktuell()
    assert w.datenschutz == seite(5)
    assert w.startseite.titel == "Willkommen" and "Förderverein" in w.startseite.inhalt
    assert Menuepunkt.objects.get(beschriftung="Mitglied werden").seite == seite(14)
    assert Menuepunkt.objects.get(beschriftung="Aktuelles").adresse == "/aktuelles/"
    assert not Menuepunkt.objects.filter(beschriftung="Hinweise").exists()
    assert "Hinweise" in out


def test_zweiter_lauf_aktualisiert(export):
    importieren(export)
    zahlen = (Seite.objects.count(), Anhang.objects.count(), Weiterleitung.objects.count(),
              Menuepunkt.objects.count())
    s = seite(17)
    s.titel = "von Hand geändert"
    s.save()
    importieren(export)
    assert (Seite.objects.count(), Anhang.objects.count(), Weiterleitung.objects.count(),
            Menuepunkt.objects.count()) == zahlen
    assert seite(17).titel == "Spenden für die Jugendarbeit"
    assert seite(17).history.first().history_change_reason.startswith("aus Drupal übernommen")


def test_probelauf_speichert_nichts(export, settings):
    private_storage = Anhang._meta.get_field("datei").storage
    vorher = set(private_storage.listdir("anhaenge")[1]) if private_storage.exists("anhaenge") else set()
    n = Seite.objects.count()
    out = importieren(export, "--probelauf")
    assert "Probelauf" in out and "Spenden für die Jugendarbeit" in out
    assert Seite.objects.count() == n and not Anhang.objects.exists()
    assert not Weiterleitung.objects.exists()
    nachher = set(private_storage.listdir("anhaenge")[1]) if private_storage.exists("anhaenge") else set()
    assert nachher == vorher


def test_alter_export_ohne_tags_und_anhaenge(export):
    d, plan = export
    (d / "inhalte" / "tags.tsv").unlink()
    (d / "inhalte" / "anhaenge.tsv").unlink()
    (d / "inhalte" / "dateien.tsv").write_text(
        "fid\tdateiname\turi\ttyp\tbytes\tverwendet_von\tnid\n"
        "6\tIMG_0167.jpeg\tpublic://2026-01/IMG_0167.jpeg\timage/jpeg\t1\tnode\t7\n"
        "5\tGruendungsprotokoll.pdf\tprivate://x.pdf\tapplication/pdf\t1\tmedia\t1\n", encoding="utf-8")
    out = importieren(export)
    assert "ohne tags.tsv" in out
    assert seite(1).stufe == Stufe.objects.get(name="Mitglieder")        # Standard ohne Tags
    assert seite(7).anhaenge.count() == 1 and not seite(6).anhaenge.exists()


def test_unbekannte_stufe_bricht_ab(export):
    d, plan = export
    p = json.loads(plan.read_text())
    p["standard_stufe"] = "Gibtsnicht"
    plan.write_text(json.dumps(p))
    from django.core.management.base import CommandError
    with pytest.raises(CommandError, match="Gibtsnicht"):
        importieren(export)
    assert not Seite.objects.filter(titel="Frohes neues Jahr").exists()


def test_fehlende_datei_wird_gemeldet(export):
    d, _ = export
    (d / "inhalte" / "dateien" / "5-Gruendungsprotokoll.pdf").unlink()
    out = importieren(export)
    assert "Gruendungsprotokoll.pdf" in out and "fehlt im Export" in out


def test_zusaetzliche_datei_aus_dem_plan(export):
    out = importieren(export)
    assert seite(17).anhaenge.get().dateiname == "Aufnahmeantrag.pdf"
    assert seite(14).anhaenge.get().dateiname == "Aufnahmeantrag.pdf"      # bleibt auch an 14
    assert "Datei 99 aus dem Plan gibt es im Export nicht" in out


def test_menue_mit_unterpunkten(export):
    importieren(export)
    ober = Menuepunkt.objects.get(beschriftung="Verein", obermenue=None)
    assert ober.seite is None and ober.adresse == ""                      # reines Obermenü
    assert [u.beschriftung for u in ober.unterpunkte.order_by("reihenfolge")] == ["Spenden", "Status"]
    status = ober.unterpunkte.get(beschriftung="Status")
    assert status.neues_fenster and status.ort == "kopf"
    importieren(export)                                                   # wiederholbar
    assert Menuepunkt.objects.filter(beschriftung="Status").count() == 1


def test_formular_aus_dem_plan(export):
    from seiten.models import Formular
    out = importieren(export)
    f = Formular.objects.get(name="Kontakt")
    assert f.empfaenger_liste() == ["info@example.org"] and f.loeschfrist_tage == 90
    assert seite(17).formular == f
    assert not Formular.objects.filter(name="Kaputt").exists() and "Kaputt" in out
    importieren(export)
    assert Formular.objects.filter(name="Kontakt").count() == 1
