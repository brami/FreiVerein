"""Tests für die Suche (FV-6)."""

from datetime import date

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from seiten.models import Anhang, Kreis, Menuepunkt, Seite, Webseite
from seiten.suche import suchen, woerter
from tests.hilfen import MITGLIEDER, stufe as S

pytestmark = pytest.mark.django_db


def person(name, gruppe=None):
    u = User.objects.create_user(name, f"{name}@example.org", "pw")
    if gruppe:
        u.groups.add(Group.objects.get(name=gruppe))
    return u


@pytest.fixture
def seiten():
    oeff = Seite.objects.create(titel="Reise nach Japan", datum=date(2026, 3, 1),
                                inhalt="<p>Wir fahren mit dem <strong>Shinkansen</strong> nach Kyoto.</p>")
    alt = Seite.objects.create(titel="Rückblick London", datum=date(2026, 1, 1),
                               inhalt="<p>In London waren wir auch in Japan-Ausstellungen.</p>")
    intern = Seite.objects.create(titel="Protokoll Japan", datum=date(2026, 2, 1), stufe=S(MITGLIEDER),
                                  inhalt="<p>Kassenbericht zur Reise.</p>")
    return oeff, alt, intern


def titel(treffer):
    return [t.seite.titel for t in treffer]


def test_woerter():
    assert woerter(' „Japan“  japan a  Kyoto, ') == ["Japan", "Kyoto"]
    assert woerter("x") == [] and woerter("") == []


def test_rechte(seiten):
    assert titel(suchen(None, "Japan")) == ["Reise nach Japan", "Rückblick London"]
    assert "Protokoll Japan" in titel(suchen(person("m", "Mitglieder"), "Japan"))


def test_titel_zuerst_dann_neueste(seiten):
    t = suchen(person("m", "Mitglieder"), "Japan")
    assert titel(t) == ["Reise nach Japan", "Protokoll Japan", "Rückblick London"]
    assert [x.im_titel for x in t] == [True, True, False]


def test_alle_woerter_muessen_vorkommen(seiten):
    assert titel(suchen(None, "Japan Kyoto")) == ["Reise nach Japan"]
    assert suchen(None, "Japan Paris") == []


def test_kein_treffer_im_html(seiten):
    assert suchen(None, "strong") == []
    assert titel(suchen(None, "Shinkansen")) == ["Reise nach Japan"]


def test_gross_klein(seiten):
    assert titel(suchen(None, "KYOTO")) == ["Reise nach Japan"]


@pytest.mark.skipif(connection.vendor != "postgresql", reason="SQLite vergleicht Umlaute nur genau")
def test_umlaute_gross_klein_postgresql(seiten):
    assert titel(suchen(None, "RÜCKBLICK")) == ["Rückblick London"]


def test_umlaute(seiten):
    assert titel(suchen(None, "Rückblick")) == ["Rückblick London"]


def test_kreis(seiten):
    k = Kreis.objects.create(name="Kasse")
    s = seiten[2]
    s.kreis = k
    s.save()
    m1, m2 = person("m1", "Mitglieder"), person("m2", "Mitglieder")
    k.personen.add(m2)
    assert "Protokoll Japan" not in titel(suchen(m1, "Kassenbericht"))
    assert titel(suchen(m2, "Kassenbericht")) == ["Protokoll Japan"]


def test_anhaenge(seiten):
    oeff = seiten[0]
    Anhang.objects.create(seite=oeff, bezeichnung="Reiseplan",
                          datei=SimpleUploadedFile("plan.pdf", b"%PDF-1.4 x"))
    geheim = Anhang.objects.create(seite=oeff, bezeichnung="Zimmerliste",
                                   datei=SimpleUploadedFile("zimmer.pdf", b"%PDF-1.4 x"),
                                   kreis=Kreis.objects.create(name="Leitung"))
    t = suchen(None, "Reiseplan")
    assert titel(t) == ["Reise nach Japan"] and t[0].anhaenge == ["Reiseplan"]
    assert suchen(None, "Zimmerliste") == []                    # Anhang im Kreis: unsichtbar
    for a in (oeff.anhaenge.all()):
        a.datei.delete(save=False)
    assert geheim


def test_ausschnitt_hervorgehoben_und_maskiert(seiten):
    Seite.objects.create(titel="Sonderzeichen", datum=date(2026, 4, 1),
                         inhalt="<p>Vorsicht: &lt;script&gt;alert(1)&lt;/script&gt; und Kyoto</p>")
    t = suchen(None, "Kyoto")
    a = {x.seite.titel: str(x.ausschnitt) for x in t}
    assert "<mark>Kyoto</mark>" in a["Reise nach Japan"]
    assert "&lt;script&gt;" in a["Sonderzeichen"] and "<script>" not in a["Sonderzeichen"]


def test_langer_text_ausschnitt(seiten):
    lang = "Wort " * 100 + "Fundstelle " + "Rest " * 100
    Seite.objects.create(titel="Lang", datum=date(2026, 5, 1), inhalt=f"<p>{lang}</p>")
    a = str(suchen(None, "Fundstelle")[0].ausschnitt)
    assert a.startswith("…") and a.endswith("…") and "<mark>Fundstelle</mark>" in a and len(a) < 260


def test_seite(client, seiten):
    r = client.get("/suche/?q=Japan")
    h = r.content.decode()
    assert r.status_code == 200 and 'content="noindex"' in h
    assert "2 Treffer" in h and "Reise nach Japan" in h and "Protokoll Japan" not in h
    assert "Nach der Anmeldung" not in h
    h = client.get("/suche/?q=Kassenbericht").content.decode()
    assert "Keine Treffer" in h and "Nach der Anmeldung finden Sie eventuell mehr" in h
    assert "mindestens ein Wort" in client.get("/suche/?q=a").content.decode()
    h = client.get("/suche/?q=%3Cscript%3E").content.decode()
    assert "<script>" not in h.split("<main")[1]


def test_blaettern(client):
    for i in range(25):
        Seite.objects.create(titel=f"Treffer {i}", datum=date(2026, 1, 1))
    h = client.get("/suche/?q=Treffer").content.decode()
    assert "25 Treffer" in h and "weitere Treffer" in h and h.count('class="treffer"') == 20
    h = client.get("/suche/?q=Treffer&seite=2").content.decode()
    assert h.count('class="treffer"') == 5 and "vorherige Treffer" in h


def test_suchfeld_ort(client, seiten):
    assert 'role="search"' not in client.get("/").content.decode()
    w = Webseite.aktuell()
    w.suchfeld = True
    w.save()
    h = client.get("/").content.decode()
    kopf = h.split('<div class="kopf-rechts">')[1].split("</header>")[0]
    assert 'role="search"' in kopf
    Menuepunkt.objects.create(beschriftung="Japan", ort=Menuepunkt.LINKS, seite=seiten[0])
    h = client.get("/").content.decode()
    assert 'role="search"' not in h.split('<div class="kopf-rechts">')[1].split("</header>")[0]
    assert 'role="search"' in h.split('<aside class="seitenleiste">')[1].split("</aside>")[0]


def test_suche_ist_gesperrtes_wort():
    from seiten import kurzadressen
    assert kurzadressen.gesperrt("suche")
