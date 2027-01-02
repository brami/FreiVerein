"""Benutzer-Übersicht für alle mit Bearbeitungsrecht (FV-16): wer gibt es, in welcher Stufe und welchem Kreis.

Nur zum Ansehen – gepflegt wird in der Verwaltung. Zeigt nichts, was der Vorstand dort nicht ohnehin sieht;
Administratorkonten, letzte Anmeldung und Zwei-Faktor nur für Administratoren.
"""

import csv

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from .bearbeiten import nur_vorstand
from .models import Kreis, Stufe

User = get_user_model()


def status(u) -> str:
    if not u.is_active:
        return "deaktiviert"
    if u.last_login is None:
        return "eingeladen, noch nicht angemeldet"
    return "aktiv"


def _zwei_faktor(ids) -> set:
    try:
        from allauth.mfa.models import Authenticator
    except ImportError:                                  # pragma: no cover
        return set()
    return set(Authenticator.objects.filter(user_id__in=ids, type=Authenticator.Type.TOTP)
               .values_list("user_id", flat=True))


def daten(request) -> dict:
    admin = request.user.is_superuser
    qs = User.objects.select_related("profil").prefetch_related("groups__stufe", "kreise")
    if not admin:
        qs = qs.filter(is_superuser=False)               # wie in der Verwaltung
    stufen = list(Stufe.objects.select_related("gruppe").order_by("-rang"))
    rang = {s.gruppe_id: s.rang for s in stufen}
    zeilen = []
    for u in qs:
        eigene = sorted((g.stufe for g in u.groups.all() if hasattr(g, "stufe")), key=lambda s: -s.rang)
        profil = getattr(u, "profil", None)
        zeilen.append({
            "user": u,
            "name": u.get_full_name() or u.username,
            "stufen": eigene,
            "rang": max((rang.get(g.id, 0) for g in u.groups.all()), default=-1),
            "kreise": sorted(u.kreise.all(), key=lambda k: k.name.lower()),
            "vereinsadresse": (profil.vereins_email if profil else None) or "",
            "status": status(u),
        })
    zeilen.sort(key=lambda z: (-z["rang"], not z["user"].is_active, z["name"].lower()))
    if admin:
        zf = _zwei_faktor([z["user"].pk for z in zeilen])
        for z in zeilen:
            z["zwei_faktor"] = z["user"].pk in zf
    anzahl = []
    for s in stufen:
        n = sum(1 for z in zeilen if s in z["stufen"] and z["user"].is_active)
        anzahl.append((s, n))
    ohne = sum(1 for z in zeilen if not z["stufen"] and z["user"].is_active)
    kreise = []
    for k in Kreis.objects.prefetch_related("personen").order_by("name"):
        personen = [p for p in k.personen.all() if admin or not p.is_superuser]
        kreise.append((k, sorted(personen, key=lambda p: (p.get_full_name() or p.username).lower())))
    return {"zeilen": zeilen, "anzahl": anzahl, "ohne_stufe": ohne, "kreise": kreise, "admin": admin,
            "aktiv": sum(1 for z in zeilen if z["user"].is_active)}


def _csv(d):
    antwort = HttpResponse(content_type="text/csv; charset=utf-8")
    antwort["Content-Disposition"] = 'attachment; filename="benutzer.csv"'
    antwort.write("\ufeff")   # für Excel
    w = csv.writer(antwort, delimiter=";")
    kopf = ["Name", "Benutzername", "Stufe", "Kreise", "E-Mail", "Vereinsadresse", "Status"]
    if d["admin"]:
        kopf += ["Letzte Anmeldung", "Zwei-Faktor"]
    w.writerow(kopf)
    for z in d["zeilen"]:
        u = z["user"]
        zeile = [z["name"], u.username, ", ".join(s.name for s in z["stufen"]),
                 ", ".join(k.name for k in z["kreise"]), u.email, z["vereinsadresse"], z["status"]]
        if d["admin"]:
            zeile += [timezone.localtime(u.last_login).strftime("%d.%m.%Y %H:%M") if u.last_login else "",
                      "ja" if z["zwei_faktor"] else "nein"]
        w.writerow(zeile)
    return antwort


@nur_vorstand
def uebersicht(request):
    d = daten(request)
    if request.GET.get("csv") == "benutzer":
        return _csv(d)
    return render(request, "benutzer/uebersicht.html", d)
