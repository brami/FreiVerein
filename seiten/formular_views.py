"""Ansichten der Formulare (FV-3): Absenden unter einer Seite, persönlicher Link, Vorschau."""

import logging

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_http_methods, require_POST

from . import rechte
from .formulare import AntwortFormular, feld_namen, unterschiede, zeilen
from .konto import absender, betreff, mails_werden_verschickt
from .models import Antwort, Formular

log = logging.getLogger(__name__)

NEU_JE_STUNDE = 10          # neue Antworten je Absender-Adresse und Stunde
AENDERN_JE_STUNDE = 30      # Änderungen je Antwort und Stunde


def _client_ip(request):
    from allauth.account.adapter import get_adapter
    try:
        return get_adapter(request).get_client_ip(request) or "unbekannt"
    except Exception:            # ohne verwertbare Kopfzeile: gemeinsamer Zähler
        return "unbekannt"


def _zaehlen(schluessel, grenze):
    """True, solange die Grenze je Stunde nicht überschritten ist (Zähler nur im Zwischenspeicher)."""
    cache.add(schluessel, 0, 3600)
    try:
        n = cache.incr(schluessel)
    except ValueError:
        cache.set(schluessel, 1, 3600)
        n = 1
    return n <= grenze


def _antwortadresse(antwort):
    """Erste angegebene E-Mail-Adresse aus der Antwort – für „Antworten“ im Mailprogramm."""
    for fid, f in feld_namen(antwort.aufbau).items():
        if f["art"] == "email" and antwort.werte.get(fid):
            return antwort.werte[fid]
    return None


def benachrichtigen(antwort, aenderungen=None):
    """E-Mail an die Empfänger des Formulars: neue Antwort oder Änderungen (alt → neu).

    Die Antwort ist zu diesem Zeitpunkt schon gespeichert; ein Mailfehler geht nicht zulasten
    der Person, die das Formular ausgefüllt hat. Ergebnis steht in antwort.benachrichtigt.
    """
    ok = False
    empfaenger = antwort.formular.empfaenger_liste()
    if empfaenger:
        try:
            _mail(antwort, empfaenger, aenderungen).send()
            ok = mails_werden_verschickt()          # „datei“/„konsole“: nicht wirklich verschickt
        except Exception:
            log.exception("Benachrichtigung zu Antwort %s fehlgeschlagen", antwort.nummer)
    Antwort.objects.filter(pk=antwort.pk).update(benachrichtigt=ok)
    antwort.benachrichtigt = ok
    return ok


def _mail(antwort, empfaenger, aenderungen):
    ctx = {"antwort": antwort, "zeilen": zeilen(antwort.aufbau, antwort.werte),
           "aenderungen": aenderungen, "basis": settings.FV_BASIS_URL}
    art = "geändert" if aenderungen is not None else "neue Antwort"
    antwort_an = _antwortadresse(antwort)
    return EmailMessage(
        subject=betreff(f"{antwort.formular.name}: {art} {antwort.nummer}"),
        body=render_to_string("formulare/mail.txt", ctx),
        from_email=absender(), to=empfaenger,
        reply_to=[antwort_an] if antwort_an else None,
    )


def kontext_fuer_seite(request, seite, form=None):
    """Formular unter einer Seite – für seiten.views._seite_zeigen."""
    f = seite.formular
    if f is None or not f.aktiv:
        return {}
    return {"formular": f, "formular_form": form or AntwortFormular(f.aufbau),
            "loeschfrist": f.loeschfrist_tage}


@require_POST
def absenden(request, seite_pk):
    """Neue Antwort aus dem Formular unter einer Seite. Fehler: Seite mit Formular erneut zeigen."""
    from .views import _seite_zeigen, _seiten

    seite = get_object_or_404(_seiten(), pk=seite_pk)
    if not rechte.darf_lesen(request.user, seite) or seite.formular is None or not seite.formular.aktiv:
        raise Http404
    formular = seite.formular
    form = AntwortFormular(formular.aufbau, request.POST)
    if form.is_valid():
        if not _zaehlen(f"fv-formular-neu:{_client_ip(request)}", NEU_JE_STUNDE):
            form.add_error(None, "Zu viele Formulare in kurzer Zeit – bitte später noch einmal versuchen.")
        else:
            antwort = Antwort(formular=formular, seite=seite, aufbau=formular.aufbau, werte=form.werte,
                              person=request.user if request.user.is_authenticated else None)
            antwort._change_reason = "abgesendet"
            antwort.save()
            benachrichtigen(antwort)
            request.session[f"fv-antwort-neu-{antwort.pk}"] = True
            return redirect(antwort)
    return _seite_zeigen(request, seite, formular_form=form, status=400)


@require_http_methods(["GET", "POST"])
def antwort(request, schluessel):
    """Persönlicher Link: Angaben ansehen und (wenn nicht abgeschlossen) ändern."""
    a = Antwort.objects.select_related("formular").filter(schluessel=schluessel).first()
    if a is None:
        raise Http404
    form = None
    if not a.abgeschlossen:
        if request.method == "POST":
            form = AntwortFormular(a.aufbau, request.POST, neu=False)
            if not _zaehlen(f"fv-formular-aendern:{a.pk}", AENDERN_JE_STUNDE):
                form.is_valid()
                form.add_error(None, "Zu viele Änderungen in kurzer Zeit – bitte später noch einmal versuchen.")
            elif form.is_valid():
                alt = dict(a.werte)
                if form.werte != alt:
                    a.werte = form.werte
                    a._change_reason = "geändert über den persönlichen Link"
                    a.save()
                    benachrichtigen(a, unterschiede(a.aufbau, alt, a.werte))
                    messages.success(request, "Ihre Änderungen wurden gespeichert.")
                else:
                    messages.info(request, "Es gab keine Änderungen.")
                return redirect(a)
        else:
            form = AntwortFormular(a.aufbau, werte=a.werte, neu=False)
    elif request.method == "POST":
        raise Http404
    neu = request.session.pop(f"fv-antwort-neu-{a.pk}", False)
    antwort_seite = render(request, "formulare/antwort.html", {
        "a": a, "form": form, "neu": neu, "zeilen": zeilen(a.aufbau, a.werte),
        "link": settings.FV_BASIS_URL + a.get_absolute_url(),
        "mails": mails_werden_verschickt(),
    }, status=400 if form is not None and form.errors else 200)
    antwort_seite["Cache-Control"] = "no-store"
    # same-origin: fremde Seiten erfahren den Link nicht. Nicht „no-referrer“ – dann senden Browser
    # beim Speichern „Origin: null“ und die CSRF-Prüfung lehnt ab.
    antwort_seite["Referrer-Policy"] = "same-origin"
    return antwort_seite


def vorschau(request, pk):
    """Vorschau eines Formulars für Bearbeitende (ohne Absenden)."""
    if not rechte.darf_bearbeiten(request.user):
        raise Http404
    f = get_object_or_404(Formular, pk=pk)
    return render(request, "formulare/vorschau.html", {"formular": f, "formular_form": AntwortFormular(f.aufbau)})
