"""Menü der Kopf- und Fußzeile (FV-2): sichtbare Punkte je Person.

Eine Abfrage je Seitenaufruf (nur wenn eine Vorlage das Menü verwendet); die
Rechte prüft seiten.rechte wie bei den Seiten selbst.
"""

from django.urls import reverse

from . import rechte
from .models import Menuepunkt


class Eintrag:
    """Ein sichtbarer Menüpunkt für die Vorlage."""

    def __init__(self, punkt, ziel):
        self.beschriftung = punkt.beschriftung
        self.ziel = ziel                    # None: Obermenü ohne (lesbares) Ziel
        self.extern = bool(ziel) and punkt.extern
        self.neues_fenster = punkt.neues_fenster
        self.unterpunkte = []
        self.kasten = False                 # Seitenleiste: Obermenü ohne Ziel als Kasten
        self.aktuell = False                # dieser Punkt oder einer seiner Unterpunkte
        self.selbst_aktuell = False         # genau dieser Punkt
        self._pfade = set()
        if ziel and not self.extern:
            self._pfade.add(ziel)
            if punkt.seite_id:
                self._pfade.add(reverse("seite", args=[punkt.seite_id]))

    def markiere(self, pfad):
        for u in self.unterpunkte:
            u.markiere(pfad)
        self.selbst_aktuell = pfad in self._pfade
        self.aktuell = self.selbst_aktuell or any(u.aktuell for u in self.unterpunkte)
        return self.aktuell


def menue(user, pfad="", startseite_id=None):
    """{"kopf"|"rechts"|"links"|"fuss": [Eintrag …]} mit dem, was diese Person sehen darf.
    Ein Punkt zur Startseite (FV-4) zeigt auf „/“."""
    rang = rechte.stufe_von(user)

    def ziel(p):
        if p.seite_id:
            if not rechte.darf_lesen(user, p.seite):
                return False
            return "/" if p.seite_id == startseite_id else p.seite.get_absolute_url()
        if p.stufe_id and rang < p.stufe.rang:
            return False
        return p.adresse or None

    punkte = list(Menuepunkt.objects.filter(aktiv=True)
                  .select_related("seite__stufe", "stufe")
                  .order_by("reihenfolge", "pk"))
    kinder = {}
    for p in punkte:
        if p.obermenue_id and p.ort in Menuepunkt.MIT_UNTERPUNKTEN:
            z = ziel(p)
            if z:
                kinder.setdefault(p.obermenue_id, []).append(Eintrag(p, z))

    ergebnis = {ort: [] for ort, _ in Menuepunkt.ORTE}
    for p in punkte:
        if p.obermenue_id:
            continue
        z = ziel(p)
        unter = kinder.get(p.pk, []) if p.ort in Menuepunkt.MIT_UNTERPUNKTEN else []
        if z is False and not unter:
            continue                         # nicht lesbar, nichts darunter
        if not z and not unter:
            continue                         # leeres Obermenü
        e = Eintrag(p, z or None)
        e.unterpunkte = unter
        e.kasten = bool(unter) and not p.seite_id and not p.adresse
        e.markiere(pfad)
        ergebnis[p.ort].append(e)
    return ergebnis


def fuer_anfrage(request, startseite_id=None):
    """Menü dieser Anfrage – einmal berechnet, für Vorlage und Brotkrumen gemeinsam."""
    if not hasattr(request, "_fv_menue"):
        request._fv_menue = menue(getattr(request, "user", None), request.path, startseite_id)
    return request._fv_menue


def brotkrumen(eintraege, titel, mit_aktuelles=False):
    """Pfad zur aktuellen Seite aus dem Menü (FV-7): Liste von (Beschriftung, Link oder None).

    Gesucht wird in Seitenleiste, Kopfzeile, Kopfzeile rechts, Fußzeile (je nach Reihenfolge);
    der erste Punkt, der auf diese Seite zeigt, gilt. Steht die Seite nicht im Menü, endet der
    Pfad mit „Aktuelles“ (bei fester Startseite) und dem Titel. Das letzte Glied hat keinen Link.
    """
    for ort in (Menuepunkt.LINKS, Menuepunkt.KOPF, Menuepunkt.RECHTS, Menuepunkt.FUSS):
        for e in eintraege.get(ort, []):
            if e.selbst_aktuell:
                return [(e.beschriftung, None)]
            for u in e.unterpunkte:
                if u.selbst_aktuell:
                    return [(e.beschriftung, e.ziel), (u.beschriftung, None)]
    pfad = [("Aktuelles", reverse("aktuelles"))] if mit_aktuelles else []
    return pfad + [(titel, None)]
