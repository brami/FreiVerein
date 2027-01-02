"""Benutzer-Übersicht für alle mit Bearbeitungsrecht (FV-16): wer gibt es, in welcher Stufe und welchem Kreis.

Reine Übersicht ohne Bearbeiten-Links; alle Konten (auch Administratoren) mit ihren Stufen – gepflegt wird
in der Verwaltung.
"""

import csv

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import render

from .bearbeiten import nur_vorstand
from .models import Kreis, Stufe

User = get_user_model()


def status(u) -> str:
    if not u.is_active:
        return "deaktiviert"
    if u.last_login is None:
        return "eingeladen, noch nicht angemeldet"
    return "aktiv"


def daten(request) -> dict:
    qs = User.objects.select_related("profil").prefetch_related("groups__stufe", "kreise")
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
    anzahl = []
    for s in stufen:
        n = sum(1 for z in zeilen if s in z["stufen"] and z["user"].is_active)
        anzahl.append((s, n))
    ohne = sum(1 for z in zeilen if not z["stufen"] and z["user"].is_active)
    kreise = []
    for k in Kreis.objects.prefetch_related("personen").order_by("name"):
        kreise.append((k, sorted(k.personen.all(), key=lambda p: (p.get_full_name() or p.username).lower())))
    from .mail import mail_aktiv

    return {"zeilen": zeilen, "anzahl": anzahl, "ohne_stufe": ohne, "kreise": kreise, "mail": mail_aktiv(),
            "aktiv": sum(1 for z in zeilen if z["user"].is_active)}


def _csv(d):
    antwort = HttpResponse(content_type="text/csv; charset=utf-8")
    antwort["Content-Disposition"] = 'attachment; filename="benutzer.csv"'
    antwort.write("\ufeff")   # für Excel
    w = csv.writer(antwort, delimiter=";")
    w.writerow(["Name", "Benutzername", "Stufe", "Kreise", "E-Mail"]
               + (["Vereinsadresse"] if d["mail"] else []) + ["Status"])
    for z in d["zeilen"]:
        u = z["user"]
        w.writerow([z["name"], u.username, ", ".join(s.name for s in z["stufen"]),
                    ", ".join(k.name for k in z["kreise"]), u.email]
                   + ([z["vereinsadresse"]] if d["mail"] else []) + [z["status"]])
    return antwort


@nur_vorstand
def uebersicht(request):
    d = daten(request)
    if request.GET.get("csv") == "benutzer":
        return _csv(d)
    return render(request, "benutzer/uebersicht.html", d)
