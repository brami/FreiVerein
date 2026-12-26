from django.conf import settings
from django.db import connection
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import kurzadressen, rechte
from .models import Anhang, Seite, Weiterleitung


def _verweigert(request):
    """Ohne Leserecht: immer 404 – wie bei einer Seite, die es nicht gibt.

    So verrät die Webseite nicht, dass unter der Adresse eine geschützte Seite liegt.
    Die Fehlerseite (404.html) bietet Nicht-Angemeldeten die Anmeldung an und führt
    danach zur gewünschten Adresse zurück.
    """
    raise Http404


@require_GET
def startseite(request):
    seiten = rechte.sichtbare_seiten(request.user).select_related("kreis").prefetch_related("anhaenge")
    return render(request, "seiten/startseite.html", {
        "seiten": rechte.anhaenge_zuordnen(request.user, list(seiten)),
        "darf_bearbeiten": rechte.darf_bearbeiten(request.user),
    })


def _seiten():
    return Seite.objects.select_related("kreis").prefetch_related("anhaenge__kreis")


def _seite_zeigen(request, s):
    if not rechte.darf_lesen(request.user, s):
        return _verweigert(request)
    rechte.anhaenge_zuordnen(request.user, [s])
    return render(request, "seiten/seite.html", {
        "seite": s,
        "anhaenge": s.sichtbare_anhaenge(),
        "darf_bearbeiten": rechte.darf_bearbeiten(request.user),
        # /seite/12/ und /kurzadresse zeigen dasselbe – Suchmaschinen nehmen die Kurzadresse
        "kanonisch": settings.FV_BASIS_URL + s.get_absolute_url(),
    })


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

    w = Weiterleitung.objects.filter(pfad=norm).first()
    if w is None:
        raise Http404
    Weiterleitung.objects.filter(pk=w.pk).update(aufrufe=F("aufrufe") + 1, zuletzt=timezone.now())
    ziel = w.ziel()
    if ziel is None:
        return render(request, "seiten/entfernt.html", status=410)
    if not rechte.darf_lesen(request.user, ziel):
        return _verweigert(request)
    return redirect(_mit_anfrage(request, ziel.get_absolute_url()), permanent=True)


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
