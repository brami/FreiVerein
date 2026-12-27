"""Suche über Seiten (FV-6).

Gefunden werden nur Seiten, die die Person lesen darf (rechte.sichtbare_seiten, mit
Stufen und Kreisen), und nur Anhänge, die sie sehen darf. Mehrere Wörter müssen alle
vorkommen (Titel, Text ohne HTML, Bezeichnung oder Dateiname eines sichtbaren Anhangs).
Die Datenbank liefert die Kandidaten, die genaue Prüfung und der Ausschnitt entstehen
im reinen Text – so trifft „strong“ nicht jede fette Stelle.
"""

import re
from html import unescape

from django.db.models import Q
from django.utils.html import escape, strip_tags
from django.utils.safestring import mark_safe

from . import rechte

MAX_LAENGE = 100       # Zeichen der Eingabe
MAX_KANDIDATEN = 500   # Seiten aus der Datenbank vor der genauen Prüfung
UMGEBUNG = 90          # Zeichen vor und nach der Fundstelle im Ausschnitt


def woerter(q: str) -> list[str]:
    """Suchwörter: ohne doppelte, mindestens 2 Zeichen, höchstens 10."""
    gesehen, ergebnis = set(), []
    for w in (q or "")[:MAX_LAENGE].split():
        w = w.strip("\"'„“”,;:.!?()")
        if len(w) >= 2 and w.casefold() not in gesehen:
            gesehen.add(w.casefold())
            ergebnis.append(w)
    return ergebnis[:10]


def _klartext(html: str) -> str:
    return " ".join(unescape(strip_tags(html or "")).split())


def _hervorheben(text: str, ws) -> str:
    """Text maskieren und die Suchwörter mit <mark> auszeichnen."""
    muster = re.compile("|".join(re.escape(w) for w in sorted(ws, key=len, reverse=True)), re.IGNORECASE)
    teile, pos = [], 0
    for m in muster.finditer(text):
        teile.append(escape(text[pos:m.start()]))
        teile.append(f"<mark>{escape(m.group(0))}</mark>")
        pos = m.end()
    teile.append(escape(text[pos:]))
    return "".join(teile)


def _ausschnitt(text: str, ws) -> str:
    klein = text.casefold()
    treffer = [klein.find(w.casefold()) for w in ws]
    treffer = [t for t in treffer if t >= 0]
    if not treffer:
        stueck = text[:2 * UMGEBUNG]
        return _hervorheben(stueck, ws) + ("…" if len(text) > len(stueck) else "")
    start = max(0, min(treffer) - UMGEBUNG)
    ende = min(len(text), min(treffer) + UMGEBUNG)
    # an Wortgrenzen beginnen und enden
    if start > 0:
        leer = text.find(" ", start)
        start = leer + 1 if 0 <= leer < min(treffer) else start
    if ende < len(text):
        leer = text.rfind(" ", min(treffer), ende)
        ende = leer if leer > min(treffer) else ende
    return ("…" if start > 0 else "") + _hervorheben(text[start:ende], ws) + ("…" if ende < len(text) else "")


class Treffer:
    def __init__(self, seite, ausschnitt, im_titel, anhaenge):
        self.seite = seite
        self.ausschnitt = mark_safe(ausschnitt)          # bereits maskiert
        self.im_titel = im_titel
        self.anhaenge = anhaenge                         # passende Anhänge (Namen)


def suchen(user, q: str) -> list[Treffer]:
    ws = woerter(q)
    if not ws:
        return []
    bedingung = Q()
    for w in ws:
        bedingung &= (Q(titel__icontains=w) | Q(inhalt__icontains=w)
                      | Q(anhaenge__bezeichnung__icontains=w) | Q(anhaenge__dateiname__icontains=w))
    kandidaten = list(rechte.sichtbare_seiten(user).filter(bedingung).distinct()
                      .select_related("stufe", "kreis").prefetch_related("anhaenge")
                      .order_by("-datum", "-pk")[:MAX_KANDIDATEN])
    rechte.anhaenge_zuordnen(user, kandidaten)

    ergebnis = []
    for s in kandidaten:
        text = _klartext(s.inhalt)
        namen = [a.bezeichnung or a.dateiname for a in s.sichtbare_anhaenge()]
        anh_text = " ".join(f"{a.bezeichnung} {a.dateiname}" for a in s.sichtbare_anhaenge())
        alles = f"{s.titel} {text} {anh_text}".casefold()
        if not all(w.casefold() in alles for w in ws):
            continue                                     # nur im HTML oder in verborgenem Anhang
        titel_klein = s.titel.casefold()
        im_titel = any(w.casefold() in titel_klein for w in ws)
        passende = [n for n in namen if any(w.casefold() in n.casefold() for w in ws)]
        ergebnis.append(Treffer(s, _ausschnitt(text, ws), im_titel, passende))
    # zuerst Treffer im Titel, sonst die neuesten zuerst (Reihenfolge der Kandidaten)
    ergebnis.sort(key=lambda t: not t.im_titel)
    return ergebnis
