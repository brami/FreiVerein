from functools import lru_cache
from urllib.parse import quote

from django.conf import settings

from django.db import connection
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve
from django.utils.http import content_disposition_header
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import kurzadressen, rechte
from .konto import webseite
from .models import Anhang, Seite, Webseite, Weiterleitung


def _verweigert(request):
    """Ohne Leserecht: immer 404 – wie bei einer Seite, die es nicht gibt.

    So verrät die Webseite nicht, dass unter der Adresse eine geschützte Seite liegt.
    Die Fehlerseite (404.html) bietet Nicht-Angemeldeten die Anmeldung an und führt
    danach zur gewünschten Adresse zurück.
    """
    raise Http404


@require_GET
def _beitraege(request, aktuelles=False):
    seiten = (rechte.sichtbare_seiten(request.user).order_by("-angeheftet", "-datum", "-pk")
              .select_related("kreis").prefetch_related("anhaenge"))
    return render(request, "seiten/startseite.html", {
        "seiten": rechte.anhaenge_zuordnen(request.user, list(seiten)),
        "darf_bearbeiten": rechte.darf_bearbeiten(request.user),
        "aktuelles": aktuelles,
    })


def startseite(request):
    """„/“: die feste Startseite aus den Einstellungen (FV-4), sonst die Beiträge."""
    w = webseite()
    if w.startseite_id:
        s = _seiten().filter(pk=w.startseite_id).first()
        if s is not None and rechte.darf_lesen(request.user, s):
            return _seite_zeigen(request, s, startseite_id=w.startseite_id)
    return _beitraege(request)


@require_GET
def suche(request):
    """Suche über die Seiten, die die Person lesen darf (FV-6)."""
    from django.core.paginator import Paginator

    from .suche import suchen, woerter

    q = (request.GET.get("q") or "").strip()[:100]
    treffer = suchen(request.user, q)
    seite = Paginator(treffer, 20).get_page(request.GET.get("seite"))
    return render(request, "seiten/suche.html", {
        "q": q, "woerter": woerter(q), "treffer": seite, "anzahl": len(treffer),
    })


@require_GET
def aktuelles(request):
    """Beiträge, wenn „/“ eine feste Startseite zeigt; sonst ist „/“ selbst die Liste."""
    if not webseite().startseite_id:
        return redirect("startseite")
    return _beitraege(request, aktuelles=True)


def _seiten():
    return Seite.objects.select_related("kreis").prefetch_related("anhaenge__kreis")


def _seite_zeigen(request, s, startseite_id=None, formular_form=None, status=200):
    if not rechte.darf_lesen(request.user, s):
        return _verweigert(request)
    w = webseite()
    if startseite_id is None:
        startseite_id = w.startseite_id
    ist_startseite = s.pk == startseite_id
    rechte.anhaenge_zuordnen(request.user, [s])
    pfad = None
    if w.brotkrumen and not ist_startseite:
        from .menue import brotkrumen, fuer_anfrage
        pfad = brotkrumen(fuer_anfrage(request, startseite_id), s.titel, mit_aktuelles=bool(startseite_id))
    from .formular_views import kontext_fuer_seite
    return render(request, "seiten/seite.html", {
        **kontext_fuer_seite(request, s, formular_form),
        "seite": s,
        "anhaenge": s.sichtbare_anhaenge(),
        "darf_bearbeiten": rechte.darf_bearbeiten(request.user),
        "ist_startseite": ist_startseite,
        "brotkrumen": pfad,
        "stand_zeigen": w.stand_zeigen,
        # /seite/12/, /kurzadresse (und bei der Startseite „/“) zeigen dasselbe – Suchmaschinen
        # nehmen die Kurzadresse bzw. „/“
        "kanonisch": settings.FV_BASIS_URL + ("/" if ist_startseite else s.get_absolute_url()),
    }, status=status)


@require_GET
def seite(request, pk):
    return _seite_zeigen(request, get_object_or_404(_seiten(), pk=pk))


def _mit_anfrage(request, pfad):
    q = request.META.get("QUERY_STRING", "")
    return pfad + ("?" + q if q else "")


@require_GET
def kurzadresse(request, pfad):
    """Letzte Route: Kurzadresse einer Seite, sonst Weiterleitung, sonst 404.

    Ohne Leserecht gibt es wie bei /seite/<nr>/ immer 404 – auch eine Weiterleitung
    verrät nicht, dass es hinter der Adresse eine geschützte Seite gibt.
    """
    norm = kurzadressen.normalisiere(pfad)
    erster = norm.split("/")[0]
    if kurzadressen.gesperrt(erster):
        # Ersatz für APPEND_SLASH, das wegen dieser Sammelroute nicht mehr greift
        if not pfad.endswith("/"):
            try:
                if resolve("/" + pfad + "/").url_name != "kurzadresse":
                    return redirect(_mit_anfrage(request, "/" + pfad + "/"), permanent=True)
            except Resolver404:
                pass
        raise Http404
    if norm != pfad and norm:
        # /Impressum/ → /impressum
        return redirect(_mit_anfrage(request, "/" + norm), permanent=True)

    s = _seiten().filter(kurzadresse=norm).first()
    if s is not None:
        return _seite_zeigen(request, s)

    # Alte Adressen mit Umlauten sind %-kodiert gespeichert (datenschutzerkl%c3%a4rung)
    kodiert = kurzadressen.normalisiere(quote(norm, safe="/"))
    w = Weiterleitung.objects.filter(pfad__in={norm, kodiert}).first()
    if w is None:
        raise Http404
    Weiterleitung.objects.filter(pk=w.pk).update(aufrufe=F("aufrufe") + 1, zuletzt=timezone.now())
    ziel = w.ziel()
    if ziel is None:
        return render(request, "seiten/entfernt.html", status=410)
    if not rechte.darf_lesen(request.user, ziel):
        return _verweigert(request)
    return redirect(_mit_anfrage(request, ziel.get_absolute_url()), permanent=True)


# HTML-Anhänge: immer im Sandkasten. Die Seite läuft dann in einem eigenen, „fremden“
# Ursprung – ihre Skripte funktionieren, kommen aber weder an Cookies noch an die
# Anmeldung noch an andere Seiten der Webseite. Einbetten darf sie nur die Webseite selbst.
HTML_CSP = ("sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox; "
            "frame-ancestors 'self'")

# Vor </body> eingefügt (die gespeicherte Datei bleibt unverändert): meldet eingebettet
# die Höhe an die Seite (static/js/einbetten.js) und öffnet Links in einem neuen Fenster.
HTML_ZUSATZ = b"""<script>/* FreiVerein: Einbettung */(function(){
if(window.parent===window)return;
var t=0;function melden(){var h=Math.ceil(Math.max(document.documentElement.scrollHeight,
document.body?document.body.scrollHeight:0));parent.postMessage({fvHoehe:h},"*");}
function spaeter(){clearTimeout(t);t=setTimeout(melden,100);}
addEventListener("load",melden);addEventListener("resize",spaeter);
if(window.ResizeObserver){new ResizeObserver(spaeter).observe(document.documentElement);}
document.addEventListener("click",function(e){var l=e.target.closest&&e.target.closest("a[href]");
if(!l)return;var h=l.getAttribute("href")||"";if(h.charAt(0)!=="#"&&!/^javascript:/i.test(h)){l.target="_blank";}},true);
melden();})();</script>"""


def _html_ausliefern(a, fh):
    with fh:
        daten = fh.read()
    stelle = daten.lower().rfind(b"</body>")
    daten = daten[:stelle] + HTML_ZUSATZ + daten[stelle:] if stelle >= 0 else daten + HTML_ZUSATZ
    antwort = HttpResponse(daten, content_type="text/html")
    antwort["Content-Security-Policy"] = HTML_CSP
    antwort["X-Frame-Options"] = "SAMEORIGIN"
    antwort["Cache-Control"] = "private, no-store"
    antwort["Content-Disposition"] = content_disposition_header(False, a.dateiname)
    return antwort


def _ausliefern(request, pk, feld):
    a = get_object_or_404(Anhang.objects.select_related("seite"), pk=pk)
    if not rechte.darf_anhang(request.user, a):
        return _verweigert(request)
    datei = getattr(a, feld)
    if not datei:
        raise Http404
    try:
        fh = datei.open("rb")
    except FileNotFoundError:
        raise Http404
    if feld == "datei" and a.ist_html:
        return _html_ausliefern(a, fh)
    if a.ist_pdf and request.GET.get("anzeigen"):
        # „In eigenem Fenster öffnen“: im PDF-Betrachter des Browsers statt herunterladen
        antwort = FileResponse(fh, as_attachment=False, filename=a.dateiname,
                               content_type="application/pdf")
        antwort["Cache-Control"] = "private, no-store"
        return antwort
    if a.ist_bild:
        # Bilder im Browser anzeigen; zwischenspeichern nur im eigenen Browser
        antwort = FileResponse(fh, as_attachment=False, filename=a.dateiname)
        antwort["Cache-Control"] = "private, max-age=3600"
    else:
        antwort = FileResponse(fh, as_attachment=True, filename=a.dateiname)
        antwort["Cache-Control"] = "private, no-store"
    return antwort


@require_GET
def anhang(request, pk):
    return _ausliefern(request, pk, "datei")


@require_GET
def anhang_variante(request, pk, variante):
    feld = {"bild": "bild", "vorschau": "vorschaubild"}.get(variante)
    if feld is None:
        raise Http404
    return _ausliefern(request, pk, feld)


@require_GET
def webseite_bild(request, art, name):
    """Logo und Kopfbild der Webseite (öffentlich). Der Dateiname steht in der Adresse,
    deshalb darf der Browser sie dauerhaft zwischenspeichern."""
    from pathlib import Path

    if art not in ("logo", "kopfbild", "favicon"):
        raise Http404
    f = getattr(webseite(), art)
    if not f or Path(f.name).name != name:
        raise Http404
    try:
        datei = f.open("rb")
    except FileNotFoundError:
        raise Http404
    antwort = FileResponse(datei, content_type="image/png" if name.endswith(".png") else "image/jpeg")
    antwort["Cache-Control"] = "public, max-age=31536000, immutable"
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort


def _favicon_png():
    """Gespeichertes Favicon (PNG) oder 404."""
    f = webseite().favicon
    if not f:
        raise Http404
    try:
        with f.open("rb") as d:
            return f.name, d.read()
    except FileNotFoundError:
        raise Http404


@lru_cache(maxsize=4)
def _favicon_erzeugt(name, art):
    from .bilder import favicon_apple, favicon_ico
    _, png = _favicon_png()
    return favicon_ico(png) if art == "ico" else favicon_apple(png)


@require_GET
def favicon(request, art="ico"):
    """/favicon.ico und /apple-touch-icon.png aus dem Favicon der Einstellungen (sonst 404)."""
    name, _ = _favicon_png()
    daten = _favicon_erzeugt(name, art)          # neuer Dateiname = neu erzeugen
    antwort = HttpResponse(daten, content_type="image/x-icon" if art == "ico" else "image/png")
    antwort["Cache-Control"] = "public, max-age=86400"
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort


@require_GET
def gesund(request):
    """Statusprüfung für Installation und Überwachung: Anwendung und Datenbank laufen."""
    with connection.cursor() as c:
        c.execute("SELECT 1")
    antwort = HttpResponse("ok", content_type="text/plain")
    antwort["Cache-Control"] = "no-store"
    return antwort


def _json_ohne_cache(daten, status=200):
    antwort = JsonResponse(daten, status=status, json_dumps_params={"ensure_ascii": False})
    antwort["Cache-Control"] = "no-store"
    return antwort


def health_live(request):
    """Lebenszeichen für die Überwachung: Die Anwendung antwortet (ohne Datenbank)."""
    return _json_ohne_cache({"status": "ok"})


def health(request):
    """Gesamtzustand für die Überwachung (JSON, ohne Anmeldung).

    200 {"status": "ok"} oder 503 {"status": "warning", "probleme": [...]}.
    Geprüft werden Datenbank und Newsletter-Dienst sowie – aus der Statusdatei, die
    fv-web-status als root alle 5 Minuten schreibt – Dienste, Datensicherung,
    Speicherplatz, Zertifikate und Mailserver. „hinweise“ ändern den Status nicht.
    """
    import json
    import time

    from django.conf import settings

    from . import newsletter

    probleme, hinweise = [], []
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        db = True
    except Exception:
        db = False
        probleme.append("Datenbank nicht erreichbar")
    if db and not newsletter.dienst_laeuft():
        probleme.append("Newsletter-Versand meldet sich nicht")

    datei = settings.FV_STATUS_DATEI
    if datei:
        try:
            with open(datei, encoding="utf-8") as f:
                status = json.load(f)
            alter = time.time() - float(status.get("zeit", 0))
        except (OSError, ValueError, TypeError):
            status, alter = {}, None
        if alter is None or alter > settings.FV_STATUS_MAX_ALTER:
            probleme.append("Serverprüfung (fv-web-status) liefert keine aktuellen Werte")
        else:
            probleme += [str(p) for p in status.get("probleme", [])]
            hinweise += [str(h) for h in status.get("hinweise", [])]

    daten = {"status": "warning" if probleme else "ok"}
    if probleme:
        daten["probleme"] = probleme
    if hinweise:
        daten["hinweise"] = hinweise
    return _json_ohne_cache(daten, status=503 if probleme else 200)


def csrf_fehler(request, reason=""):
    """Formular abgelaufen o. Ä. (CSRF) – verständlich statt Django-Technikseite."""
    return render(request, "403_csrf.html", status=403)


@require_GET
def ueber(request):
    """Über diese Webseite: Software, Urheber, Lizenz, Quellcode (AGPL § 5 d, § 13)."""
    from django.conf import settings
    return render(request, "seiten/ueber.html", {"quellcode": settings.FV_QUELLCODE_URL})


@require_GET
def lizenztext(request, teil="programm"):
    """Volltext der Lizenzen aus dem installierten Programm (LICENSE, docs/LICENSE)."""
    from django.conf import settings
    datei = settings.BASE_DIR / ("LICENSE" if teil == "programm" else "docs/LICENSE")
    if not datei.exists():
        raise Http404
    return HttpResponse(datei.read_text(encoding="utf-8"), content_type="text/plain; charset=utf-8")


@require_GET
def farben_css(request):
    """Eigene Farben aus Verwaltung → Webseite als Stylesheet (CSP erlaubt keine Inline-Stile).
    Die Werte sind beim Speichern auf #rrggbb geprüft; ?v= ändert sich mit den Farben."""
    from . import farben

    w = Webseite.aktuell()
    css = ""
    if w.eigene_farben and farben.HEX.match(w.akzentfarbe) and farben.HEX.match(w.kopffarbe):
        css = f":root {{ --akzent: {w.akzentfarbe}; --hell: {w.kopffarbe}; }}\n"
    antwort = HttpResponse(css, content_type="text/css; charset=utf-8")
    antwort["Cache-Control"] = ("public, max-age=31536000, immutable"
                                if request.GET.get("v") == w.farben_version else "no-cache")
    return antwort
