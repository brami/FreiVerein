"""Farben der Webseite: fertige Schemata und Prüfung eigener Farben auf Lesbarkeit (WCAG)."""

import hashlib
import re

from django.core.exceptions import ValidationError

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

TEXT = "#1f2328"
GRAU = "#5b636b"   # Slogan, Datum – auch auf der Kopfzeile
MIN_KONTRAST = 4.5  # WCAG AA für normalen Text

# Name: (Bezeichnung, Akzent, Kopfzeile) – alle auf Kontrast ≥ 4,5:1 geprüft
SCHEMATA = {
    "rot": ("Rot (Feuerwehrrot)", "#b3141b", "#f4f5f7"),
    "blau": ("Blau", "#1d4e89", "#f1f5fa"),
    "gruen": ("Grün", "#2e6b3a", "#f2f7f3"),
    "petrol": ("Petrol", "#0f6670", "#eef6f6"),
    "violett": ("Violett", "#5b3a8c", "#f5f2f9"),
    "anthrazit": ("Anthrazit", "#374151", "#f3f4f6"),
}
EIGENE = "eigene"
AUSWAHL = [(k, v[0]) for k, v in SCHEMATA.items()] + [(EIGENE, "Eigene Farben")]


def pruefe_hex(wert):
    if not HEX.match(wert or ""):
        raise ValidationError("Bitte eine Farbe im Format #rrggbb angeben.")


def _leuchtdichte(hexfarbe):
    def kanal(c):
        c = int(c, 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    h = hexfarbe.lstrip("#")
    r, g, b = (kanal(h[i:i + 2]) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a, b):
    la, lb = sorted((_leuchtdichte(a), _leuchtdichte(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def fehler_eigene(akzent, kopf):
    """Fehlermeldungen je Feld, wenn eigene Farben schlecht lesbar wären."""
    fehler = {}
    k = kontrast(akzent, "#ffffff")
    if k < MIN_KONTRAST:
        fehler["akzentfarbe"] = (
            f"Zu hell: Kontrast zu Weiß {k:.1f}:1, nötig sind mindestens 4,5:1 – sonst sind Links "
            "und die weiße Schrift auf Knöpfen schlecht lesbar. Bitte eine dunklere Farbe wählen."
        ).replace(".", ",", 1)
    meldungen = []
    for name, farbe in (("grauer Text", GRAU), ("Akzentfarbe", akzent)):
        k = kontrast(farbe, kopf)
        if k < MIN_KONTRAST:
            meldungen.append(f"{name} {k:.1f}:1".replace(".", ","))
    if meldungen:
        fehler["kopffarbe"] = (
            "Zu dunkel oder zu ähnlich: " + ", ".join(meldungen)
            + " (nötig mindestens 4,5:1). Die Kopfzeile sollte sehr hell sein."
        )
    return fehler


def version(akzent, kopf):
    return hashlib.sha256(f"{akzent}{kopf}".encode()).hexdigest()[:10]
