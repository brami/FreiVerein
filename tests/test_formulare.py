"""Tests für Formulare unter Seiten (FV-3 Stufe 1)."""

import json
from datetime import date, timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from seiten import formulare
from seiten.formulare import AntwortFormular, pruefe_aufbau, sichtbare_felder, unterschiede
from seiten.models import Antwort, Formular, Seite, Verteiler
from tests.hilfen import MITGLIEDER, VORSTAND, stufe as S

pytestmark = pytest.mark.django_db

AUFBAU = {"abschnitte": [
    {"titel": "Kontakt", "felder": [
        {"id": "name", "art": "text", "text": "Name", "pflicht": True},
        {"id": "email", "art": "email", "text": "E-Mail", "pflicht": True},
        {"id": "anliegen", "art": "auswahl", "text": "Anliegen", "optionen": ["Frage", "Mitarbeit"]},
        {"id": "bereiche", "art": "mehrfach", "text": "Bereiche", "optionen": ["Technik", "Küche"],
         "wenn": {"feld": "anliegen", "ist": "Mitarbeit"}},
        {"id": "seit", "art": "zahl", "text": "Seit Jahren", "pflicht": True,
         "wenn": {"feld": "bereiche", "enthaelt": "Technik"}},
    ]},
    {"titel": "Rückruf", "wenn": {"feld": "anliegen", "ist": "Frage"}, "felder": [
        {"id": "rueckruf", "art": "ja_nein", "text": "Bitte zurückrufen"},
        {"id": "telefon", "art": "telefon", "text": "Telefon", "pflicht": True,
         "wenn": {"feld": "rueckruf", "ist": True}},
    ]},
    {"felder": [{"id": "nachricht", "art": "mehrzeilig", "text": "Nachricht"}]},
]}


@pytest.fixture(autouse=True)
def _schnell(monkeypatch, settings):
    monkeypatch.setattr(formulare, "MIN_SEKUNDEN", -1)
    settings.FV_BASIS_URL = "https://verein.example"


@pytest.fixture
def formular():
    return Formular.objects.create(name="Kontakt", aufbau=AUFBAU, empfaenger="info@verein.example, b@verein.example")


@pytest.fixture
def seite(formular):
    return Seite.objects.create(titel="Kontakt", datum=date(2026, 1, 1), inhalt="<p>Schreiben Sie uns.</p>",
                                formular=formular)


def person(name, gruppe=None, **kw):
    u = User.objects.create_user(name, f"{name}@example.org", "pw", **kw)
    if gruppe:
        u.groups.add(Group.objects.get(name=gruppe))
    return u


def zeitstempel(client, seite):
    r = client.get(seite.get_absolute_url())
    return r.context["formular_form"]["zeit"].value()


def absenden(client, seite, **werte):
    daten = {"zeit": zeitstempel(client, seite), "website": ""}
    daten.update({f"f_{k}": v for k, v in werte.items()})
    return client.post(reverse("formular_absenden", args=[seite.pk]), daten)


# --- Aufbau ------------------------------------------------------------------

def test_aufbau_gueltig():
    pruefe_aufbau(AUFBAU)


@pytest.mark.parametrize("aufbau, meldung", [
    ({}, "abschnitte"),
    ({"abschnitte": [{"felder": [{"id": "1x", "art": "text", "text": "A"}]}]}, "ungültig"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "text", "text": "A"},
                                 {"id": "a", "art": "text", "text": "B"}]}]}, "mehrfach"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "foto", "text": "A"}]}]}, "unbekannte Art"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "auswahl", "text": "A"}]}]}, "optionen"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "text", "text": "A", "optionen": ["x"]}]}]}, "nur bei"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "text", "text": "A", "wenn": {"feld": "b", "ist": "x"}},
                                 {"id": "b", "art": "text", "text": "B"}]}]}, "weiter oben"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "auswahl", "text": "A", "optionen": ["x"]},
                                 {"id": "b", "art": "text", "text": "B", "wenn": {"feld": "a", "ist": "y"}}]}]},
     "keine Option"),
    ({"abschnitte": [{"felder": [{"id": "a", "art": "ja_nein", "text": "A"},
                                 {"id": "b", "art": "text", "text": "B", "wenn": {"feld": "a", "ist": "ja"}}]}]},
     "true oder false"),
])
def test_aufbau_fehler(aufbau, meldung):
    with pytest.raises(ValidationError) as e:
        pruefe_aufbau(aufbau)
    assert meldung in " ".join(e.value.messages)


def test_formular_clean_prueft_aufbau_und_empfaenger():
    f = Formular(name="X", aufbau={"abschnitte": []}, empfaenger="kein-mail")
    with pytest.raises(ValidationError) as e:
        f.full_clean()
    assert set(e.value.message_dict) >= {"aufbau", "empfaenger"}


def test_empfaenger_mit_verteiler():
    v = Verteiler.objects.create(adresse="vorstand@verein.example")
    f = Formular.objects.create(name="X", aufbau=AUFBAU, empfaenger="a@x.de\na@x.de; b@x.de", verteiler=v)
    assert f.empfaenger_liste() == ["a@x.de", "b@x.de", v.adresse]


# --- Sichtbarkeit und Prüfung ------------------------------------------------

def test_sichtbarkeit_kette():
    s = sichtbare_felder(AUFBAU, {"anliegen": "Mitarbeit", "bereiche": ["Technik"]})
    assert s["bereiche"] and s["seit"] and not s["rueckruf"] and not s["telefon"]
    s = sichtbare_felder(AUFBAU, {"anliegen": "Frage", "rueckruf": True, "bereiche": ["Technik"]})
    assert not s["bereiche"] and not s["seit"] and s["telefon"]      # versteckte Felder zählen nicht


def test_pflicht_nur_wenn_sichtbar():
    daten = {"f_name": "A", "f_email": "a@x.de", "f_anliegen": "Frage", "f_rueckruf": "on"}
    f = AntwortFormular(AUFBAU, daten, neu=False)
    assert not f.is_valid() and "f_telefon" in f.errors
    daten["f_rueckruf"] = ""
    f = AntwortFormular(AUFBAU, daten | {"f_seit": "abc"}, neu=False)     # seit ist versteckt
    assert f.is_valid(), f.errors
    assert "seit" not in f.werte and "telefon" not in f.werte
    assert f.werte["rueckruf"] is False


def test_unterschiede():
    alt = {"name": "A", "bereiche": ["Technik"]}
    neu = {"name": "B", "bereiche": ["Technik", "Küche"]}
    assert unterschiede(AUFBAU, alt, neu) == [("Name", "A", "B"), ("Bereiche", "Technik", "Technik, Küche")]


# --- Seite und Absenden ------------------------------------------------------

def test_formular_unter_der_seite(client, seite):
    r = client.get(seite.get_absolute_url())
    html = r.content.decode()
    assert 'id="formular"' in html and reverse("formular_absenden", args=[seite.pk]) in html
    assert 'data-wenn-feld="f_anliegen" data-wenn-ist="Mitarbeit"' in html
    assert 'data-wenn-feld="f_rueckruf" data-wenn-ist="true"' in html
    assert 'data-wenn-enthaelt="Technik"' in html
    assert "90 Tage nach der letzten Änderung gelöscht" in html
    assert "js/formular.js" in html


def test_inaktives_formular_erscheint_nicht(client, seite, formular):
    formular.aktiv = False
    formular.save()
    assert 'id="formular"' not in client.get(seite.get_absolute_url()).content.decode()
    r = client.post(reverse("formular_absenden", args=[seite.pk]), {})
    assert r.status_code == 404


def test_absenden_speichert_und_benachrichtigt(client, seite):
    r = absenden(client, seite, name="Erika", email="erika@example.org", anliegen="Mitarbeit",
                 bereiche=["Technik"], seit="3", telefon="0123")
    a = Antwort.objects.get()
    assert r.status_code == 302 and r.url == a.get_absolute_url()
    assert a.werte == {"name": "Erika", "email": "erika@example.org", "anliegen": "Mitarbeit",
                       "bereiche": ["Technik"], "seit": 3}              # telefon war versteckt
    assert a.nummer == f"{timezone.localdate().year}-{a.pk:04d}" and a.seite == seite and a.person is None
    assert a.aufbau == AUFBAU
    assert a.history.get().history_change_reason == "abgesendet"
    m, = mail.outbox
    assert m.to == ["info@verein.example", "b@verein.example"] and m.reply_to == ["erika@example.org"]
    assert a.nummer in m.subject and "Seit Jahren: 3" in m.body and "Erika" in m.body
    assert "/verwaltung/" in m.body or "admin" in m.body
    assert not a.benachrichtigt                                          # Tests: FV_MAIL ist nicht smtp

    r = client.get(r.url)                                                # Bestätigung mit Link
    html = r.content.decode()
    assert "Vielen Dank" in html and a.nummer in html
    assert f"https://verein.example/formular/antwort/{a.schluessel}/" in html
    assert r["Cache-Control"] == "no-store" and r["Referrer-Policy"] == "same-origin"
    assert "noindex" in html
    assert "Vielen Dank" not in client.get(a.get_absolute_url()).content.decode()   # nur einmal


def test_benachrichtigt_bei_smtp(client, seite, settings):
    settings.FV_MAIL = "smtp"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    absenden(client, seite, name="E", email="e@x.de")
    assert Antwort.objects.get().benachrichtigt


def test_mailfehler_verliert_keine_antwort(client, seite, settings, monkeypatch):
    settings.FV_MAIL = "smtp"
    def kaputt(*a, **k):
        raise OSError("kein Server")
    monkeypatch.setattr("django.core.mail.EmailMessage.send", kaputt)
    r = absenden(client, seite, name="E", email="e@x.de")
    assert r.status_code == 302 and not Antwort.objects.get().benachrichtigt


def test_angemeldete_person_wird_vermerkt(client, seite):
    u = person("max")
    client.force_login(u)
    absenden(client, seite, name="Max", email="m@x.de")
    assert Antwort.objects.get().person == u


def test_fehler_zeigt_seite_mit_formular(client, seite):
    r = absenden(client, seite, name="", email="falsch")
    assert r.status_code == 400 and not Antwort.objects.exists()
    html = r.content.decode()
    assert "Schreiben Sie uns" in html and 'id="formular"' in html and 'value="falsch"' in html


def test_honigtopf_und_zeitstempel(client, seite, monkeypatch):
    zeit = zeitstempel(client, seite)
    url = reverse("formular_absenden", args=[seite.pk])
    r = client.post(url, {"zeit": zeit, "website": "http://spam", "f_name": "A", "f_email": "a@x.de"})
    assert r.status_code == 400
    r = client.post(url, {"zeit": "gefaelscht", "f_name": "A", "f_email": "a@x.de"})
    assert r.status_code == 400
    monkeypatch.setattr(formulare, "MIN_SEKUNDEN", 60)
    r = client.post(url, {"zeit": zeit, "f_name": "A", "f_email": "a@x.de"})
    assert r.status_code == 400 and "sehr schnell" in r.content.decode()
    assert not Antwort.objects.exists()


def test_laengenbegrenzung(client, seite):
    r = absenden(client, seite, name="x" * 301, email="a@x.de")
    assert r.status_code == 400


def test_mengenbegrenzung_je_adresse(client, seite, monkeypatch):
    from seiten import formular_views
    monkeypatch.setattr(formular_views, "NEU_JE_STUNDE", 2)
    for _ in range(2):
        assert absenden(client, seite, name="A", email="a@x.de").status_code == 302
    r = absenden(client, seite, name="A", email="a@x.de")
    assert r.status_code == 400 and "Zu viele" in r.content.decode()
    assert Antwort.objects.count() == 2


def test_formular_folgt_den_leserechten_der_seite(client, seite):
    seite.stufe = S(MITGLIEDER)
    seite.save()
    r = client.post(reverse("formular_absenden", args=[seite.pk]), {"f_name": "A"})
    assert r.status_code == 404
    client.force_login(person("m", MITGLIEDER))
    assert absenden(client, seite, name="A", email="a@x.de").status_code == 302


def test_nur_get_und_post(client, seite):
    assert client.get(reverse("formular_absenden", args=[seite.pk])).status_code == 405


# --- Persönlicher Link -------------------------------------------------------

@pytest.fixture
def antwort(client, seite):
    absenden(client, seite, name="Erika", email="erika@example.org", anliegen="Frage")
    mail.outbox.clear()
    return Antwort.objects.get()


def test_link_aendern_mit_verlauf_und_mail(client, antwort):
    url = antwort.get_absolute_url()
    r = client.get(url)
    assert 'value="Erika"' in r.content.decode() and 'name="website"' not in r.content.decode()
    r = client.post(url, {"f_name": "Erika M.", "f_email": "erika@example.org", "f_anliegen": "Frage"})
    assert r.status_code == 302
    antwort.refresh_from_db()
    assert antwort.werte["name"] == "Erika M."
    h = antwort.history.first()
    assert h.history_change_reason == "geändert über den persönlichen Link"
    m, = mail.outbox
    assert "geändert" in m.subject and "vorher: Erika" in m.body and "jetzt:  Erika M." in m.body


def test_link_ohne_aenderung_keine_mail(client, antwort):
    client.post(antwort.get_absolute_url(), {"f_name": "Erika", "f_email": "erika@example.org",
                                             "f_anliegen": "Frage", "f_rueckruf": ""})
    assert not mail.outbox and antwort.history.count() == 1


def test_link_fehler(client, antwort):
    r = client.post(antwort.get_absolute_url(), {"f_name": "", "f_email": "erika@example.org"})
    assert r.status_code == 400 and r["Cache-Control"] == "no-store"


def test_abgeschlossen_nur_lesen(client, antwort):
    antwort.abgeschlossen = True
    antwort.save()
    r = client.get(antwort.get_absolute_url())
    html = r.content.decode()
    assert "abgeschlossen" in html and "<form" not in html.split('<main')[1] and "Erika" in html
    assert client.post(antwort.get_absolute_url(), {"f_name": "X"}).status_code == 404


def test_unbekannter_link_und_neuer_link(client, antwort):
    assert client.get("/formular/antwort/gibt-es-nicht/").status_code == 404
    alt = antwort.get_absolute_url()
    antwort.neuer_schluessel()
    assert client.get(alt).status_code == 404
    assert client.get(antwort.get_absolute_url()).status_code == 200


def test_schluessel_nicht_im_verlauf(antwort):
    assert not hasattr(antwort.history.first(), "schluessel")


# --- Verwaltung --------------------------------------------------------------

def test_antworten_fuer_vorstand(client, antwort):
    client.force_login(person("v", VORSTAND))
    r = client.get(reverse("admin:seiten_antwort_changelist"))
    assert r.status_code == 200 and antwort.nummer in r.content.decode()
    r = client.get(reverse("admin:seiten_antwort_change", args=[antwort.pk]))
    html = r.content.decode()
    assert "Erika" in html and antwort.schluessel in html
    assert client.get(reverse("admin:seiten_antwort_add")).status_code == 403
    # Formulare (Aufbau) nur für Administratoren
    assert client.get(reverse("admin:seiten_formular_changelist")).status_code == 403


def test_aktionen_abschliessen_oeffnen_link(client, antwort):
    client.force_login(person("v", VORSTAND))
    url = reverse("admin:seiten_antwort_changelist")
    alt = antwort.schluessel
    for aktion in ("abschliessen", "wieder_oeffnen", "neuer_link"):
        client.post(url, {"action": aktion, "_selected_action": [antwort.pk]})
    antwort.refresh_from_db()
    assert not antwort.abgeschlossen and antwort.schluessel != alt
    gruende = list(antwort.history.values_list("history_change_reason", flat=True))
    assert gruende[:2] == ["wieder geöffnet", "abgeschlossen"]
    r = client.get(reverse("admin:seiten_antwort_history", args=[antwort.pk]))
    assert r.status_code == 200 and "Abgeschlossen: nein → ja" in r.content.decode()


def test_verwaltung_korrigiert_werte(client, antwort):
    client.force_login(person("v", VORSTAND))
    url = reverse("admin:seiten_antwort_change", args=[antwort.pk])
    werte = '{"name": "Erika K.", "email": "erika@example.org", "anliegen": "Frage"}'
    r = client.post(url, {"werte": werte})
    assert r.status_code == 302
    antwort.refresh_from_db()
    assert antwort.werte["name"] == "Erika K."
    assert antwort.history.first().history_change_reason == "in der Verwaltung geändert"
    r = client.post(url, {"werte": '{"unbekannt": 1}'})
    assert r.status_code == 200 and "Unbekannte Felder" in r.content.decode()


def test_loeschen_in_der_verwaltung_samt_verlauf(client, antwort):
    client.force_login(person("v", VORSTAND))
    pk = antwort.pk
    client.post(reverse("admin:seiten_antwort_delete", args=[pk]), {"post": "yes"})
    assert not Antwort.objects.exists() and not Antwort.history.filter(id=pk).exists()


def test_formular_verwaltung_admin(client, formular, seite):
    client.force_login(person("root", is_superuser=True, is_staff=True))
    r = client.get(reverse("admin:seiten_formular_changelist"))
    html = r.content.decode()
    assert r.status_code == 200 and reverse("formular_vorschau", args=[formular.pk]) in html
    assert seite.titel in html
    r = client.get(reverse("formular_vorschau", args=[formular.pk]))
    assert r.status_code == 200 and "Vorschau" in r.content.decode() and "disabled" in r.content.decode()


def test_vorschau_nur_fuer_bearbeitende(client, formular):
    assert client.get(reverse("formular_vorschau", args=[formular.pk])).status_code == 404
    client.force_login(person("m", MITGLIEDER))
    assert client.get(reverse("formular_vorschau", args=[formular.pk])).status_code == 404


def test_formular_in_der_seitenbearbeitung(client, formular):
    ruhend = Formular.objects.create(name="Alt", aufbau=AUFBAU, aktiv=False)
    from seiten.forms import SeiteForm
    assert list(SeiteForm().fields["formular"].queryset) == [formular]
    s = Seite.objects.create(titel="A", datum=date(2026, 1, 1), formular=ruhend)
    assert set(SeiteForm(instance=s).fields["formular"].queryset) == {formular, ruhend}


def test_formular_mit_antworten_nicht_loeschbar(antwort, formular):
    from django.db.models import ProtectedError
    with pytest.raises(ProtectedError):
        formular.delete()


# --- Löschfrist --------------------------------------------------------------

def test_aufraeumen_ab_letzter_aenderung(antwort, formular, capsys):
    alt = timezone.now() - timedelta(days=91)
    Antwort.objects.filter(pk=antwort.pk).update(geaendert=alt)
    frisch = Antwort.objects.create(formular=formular, aufbau=AUFBAU, werte={"name": "B"})
    call_command("formulare_aufraeumen", "--probelauf")
    assert Antwort.objects.count() == 2 and "würden gelöscht" in capsys.readouterr().out
    call_command("formulare_aufraeumen")
    assert list(Antwort.objects.all()) == [frisch]
    assert not Antwort.history.filter(id=antwort.pk).exists()


def test_aufraeumen_frist_je_formular(antwort, formular):
    formular.loeschfrist_tage = 200
    formular.save()
    Antwort.objects.filter(pk=antwort.pk).update(geaendert=timezone.now() - timedelta(days=91))
    call_command("formulare_aufraeumen")
    assert Antwort.objects.exists()


# --- Aufbau in der Verwaltung: eingerückt und als Übersicht ---------------------

def test_uebersicht_zeilen():
    z = formulare.uebersicht(AUFBAU)
    assert z[0] == ("Kontakt", "Name", "name", "text", "", True, "")
    assert z[3][6] == "wenn „Anliegen“ = „Mitarbeit“"
    assert z[4][6] == "wenn „Bereiche“ enthält „Technik“"
    assert z[5][0] == "Rückruf" and z[5][6] == "Abschnitt nur wenn „Anliegen“ = „Frage“"
    assert z[6][6] == "wenn „Bitte zurückrufen“ = ja"
    assert z[7][0] == "(Abschnitt 3)"
    assert z[2][4] == "Frage, Mitarbeit"


def test_aufbau_eingerueckt_und_uebersicht(client, formular):
    client.force_login(person("root", is_superuser=True, is_staff=True))
    url = reverse("admin:seiten_formular_change", args=[formular.pk])
    html = client.get(url).content.decode()
    assert '{\n  &quot;abschnitte&quot;: [\n    {' in html               # eingerückt, nicht eine Zeile
    assert "Rückruf" in html and "\\u00fc" not in html                  # Umlaute lesbar
    assert 'class="formular-uebersicht"' in html
    assert "wenn „Bereiche“ enthält „Technik“" in html and "<td>immer</td>" in html
    # Speichern ohne Änderung lässt den Aufbau gleich
    daten = {"name": formular.name, "aktiv": "on", "aufbau": json.dumps(AUFBAU, indent=2),
             "empfaenger": formular.empfaenger, "loeschfrist_tage": "90", "einleitung": ""}
    assert client.post(url, daten).status_code == 302
    formular.refresh_from_db()
    assert formular.aufbau == AUFBAU


def test_aufbau_tippfehler_bleibt_stehen(client, formular):
    client.force_login(person("root", is_superuser=True, is_staff=True))
    url = reverse("admin:seiten_formular_change", args=[formular.pk])
    r = client.post(url, {"name": "Kontakt", "aufbau": '{"abschnitte": [', "loeschfrist_tage": "90"})
    assert r.status_code == 200 and "{&quot;abschnitte&quot;: [" in r.content.decode()


def test_uebersicht_zeigt_fehler_eines_alten_aufbaus(client, formular):
    Formular.objects.filter(pk=formular.pk).update(aufbau={"abschnitte": []})
    client.force_login(person("root", is_superuser=True, is_staff=True))
    html = client.get(reverse("admin:seiten_formular_change", args=[formular.pk])).content.decode()
    assert 'class="errorlist"' in html and "mindestens einem Abschnitt" in html


def test_uebersicht_beim_anlegen(client):
    client.force_login(person("root", is_superuser=True, is_staff=True))
    html = client.get(reverse("admin:seiten_formular_add")).content.decode()
    assert "Erscheint nach dem ersten Speichern" in html


@pytest.mark.parametrize("origin, status", [("https://verein.example", 302), ("null", 403)])
def test_link_speichern_mit_csrf_wie_im_browser(settings, antwort, origin, status):
    """Wie ein echter Browser über HTTPS: Mit der Herkunft der Seite (same-origin) wird gespeichert.
    „Origin: null“ schicken Browser bei Referrer-Policy no-referrer – das lehnt CSRF ab."""
    from django.test import Client
    settings.ALLOWED_HOSTS = ["verein.example"]
    c = Client(enforce_csrf_checks=True, HTTP_HOST="verein.example")
    url = antwort.get_absolute_url()
    r = c.get(url, secure=True)
    assert r["Referrer-Policy"] == "same-origin" and 'content="no-referrer"' not in r.content.decode()
    r = c.post(url, {"csrfmiddlewaretoken": r.cookies["csrftoken"].value, "f_name": "Erika M.",
                     "f_email": "erika@example.org", "f_anliegen": "Frage"}, secure=True, HTTP_ORIGIN=origin)
    assert r.status_code == status
    antwort.refresh_from_db()
    assert (antwort.werte["name"] == "Erika M.") == (status == 302)
