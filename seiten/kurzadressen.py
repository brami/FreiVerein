"""Kurzadressen für Seiten (FV-1): Prüfung, gesperrte Wörter, Normalform.

Eine Kurzadresse ist eine Ebene aus Kleinbuchstaben, Ziffern und Bindestrichen,
z. B. ``impressum`` oder ``ueber-uns-vorstand`` (aufrufbar als ``/impressum``).
Weiterleitungen (frühere Kurzadressen, Adressen der früheren Webseite) dürfen
mehrere Ebenen haben, z. B. ``node/12``.
"""

import re
from functools import lru_cache
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

MUSTER = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MIN_LAENGE, MAX_LAENGE = 2, 60

# Adressen, die vor Django beantwortet werden (Caddy) oder üblich sind
FEST_GESPERRT = frozenset({
    "static", "media", ".well-known", "robots.txt", "favicon.ico", "sitemap.xml",
    "admin", "verwaltung", "login", "logout",
})


@lru_cache(maxsize=1)
def routenwoerter():
    """Erste Teile aller Routen der Webseite (``seite``, ``konto``, Verwaltungspfad …).

    Wird aus ``urlpatterns`` gelesen, damit eine neue Route nie eine Kurzadresse
    verdeckt, ohne dass es auffällt.
    """
    from django.urls import get_resolver

    woerter = set()
    for muster in get_resolver().url_patterns:
        teil = str(muster.pattern).lstrip("^").split("/")[0].lower()
        if teil and "<" not in teil:
            woerter.add(teil)
    return frozenset(woerter)


def gesperrt(wort):
    wort = wort.lower()
    return wort in FEST_GESPERRT or wort in routenwoerter()


def normalisiere(pfad):
    """Pfad ohne Schrägstriche am Rand, ohne Host und Anfrage, in Kleinbuchstaben.

    ``https://alt.example/Verein/Vorstand/?x=1`` → ``verein/vorstand``
    """
    pfad = (pfad or "").strip()
    if "://" in pfad:
        pfad = urlsplit(pfad).path
    pfad = pfad.split("?", 1)[0].split("#", 1)[0]
    return re.sub(r"/{2,}", "/", pfad).strip("/").lower()


def pruefe_kurzadresse(wert):
    """Validator des Felds ``Seite.kurzadresse``."""
    if not wert:
        return
    if not (MIN_LAENGE <= len(wert) <= MAX_LAENGE):
        raise ValidationError(f"Die Kurzadresse muss {MIN_LAENGE} bis {MAX_LAENGE} Zeichen lang sein.")
    if not MUSTER.match(wert):
        raise ValidationError("Nur Kleinbuchstaben (ohne Umlaute), Ziffern und einzelne Bindestriche, "
                              "z. B. „ueber-uns“.")
    if gesperrt(wert):
        raise ValidationError(f"„{wert}“ verwendet die Webseite selbst – bitte eine andere Kurzadresse wählen.")


def pruefe_pfad(pfad):
    """Validator für die alte Adresse einer Weiterleitung (bereits normalisiert)."""
    if not pfad:
        raise ValidationError("Bitte die alte Adresse angeben, z. B. „node/12“.")
    if len(pfad) > 255:
        raise ValidationError("Die Adresse ist zu lang (höchstens 255 Zeichen).")
    if not re.fullmatch(r"[a-z0-9._~%!$&'()*+,;=:@/-]+", pfad):
        raise ValidationError("Die Adresse enthält Zeichen, die in einer Webadresse nicht vorkommen.")
    if gesperrt(pfad.split("/")[0]):
        raise ValidationError(f"Adressen unter „/{pfad.split('/')[0]}/“ verwendet die Webseite selbst.")
