"""Formulare (FV-3, Stufe 1): Aufbau als JSON, Prüfung, Django-Formular, Sichtbarkeit.

Aufbau (Konzept docs/konzepte/formulare.md):

    {"abschnitte": [
        {"titel": "…", "wenn": {"feld": "id", "ist": …},          # optional
         "felder": [{"id": "name", "art": "text", "text": "Name", "pflicht": true,
                     "hilfe": "…", "optionen": [...], "einheit": "m", "wenn": {...}}]}]}

Feldarten: text, mehrzeilig, email, telefon, zahl, datum, auswahl, mehrfach, ja_nein.
`wenn` bezieht sich auf ein Feld weiter oben: {"feld": id, "ist": wert} (auswahl, ja_nein,
text …) oder {"feld": id, "enthaelt": wert} (mehrfach). Ob ein Feld gilt, entscheidet der
Server: ausgeblendete Felder werden weder geprüft noch gespeichert.
"""

import re
from datetime import date
from decimal import Decimal

from django import forms
from django.core import signing
from django.core.exceptions import ValidationError

ARTEN = {"text", "mehrzeilig", "email", "telefon", "zahl", "datum", "auswahl", "mehrfach", "ja_nein"}
MIT_OPTIONEN = {"auswahl", "mehrfach"}
MAX_LAENGE = {"text": 300, "mehrzeilig": 5000, "email": 254, "telefon": 40}
ID_MUSTER = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
PREFIX = "f_"
MIN_SEKUNDEN = 3            # Zeit zwischen Aufruf und Absenden (Schutz vor Automaten)


# --- Aufbau prüfen -----------------------------------------------------------

def pruefe_aufbau(aufbau):
    """Wirft ValidationError mit allen Fehlern; Meldungen nennen die Stelle."""
    fehler = []
    if not isinstance(aufbau, dict) or not isinstance(aufbau.get("abschnitte"), list) \
            or not aufbau["abschnitte"]:
        raise ValidationError('Der Aufbau braucht eine Liste „abschnitte“ mit mindestens einem Abschnitt.')
    bekannt = {}                                    # id -> Feld (nur weiter oben)

    def pruefe_wenn(wenn, wo):
        if wenn is None:
            return
        if not isinstance(wenn, dict) or "feld" not in wenn or len({"ist", "enthaelt"} & wenn.keys()) != 1:
            fehler.append(f'{wo}: „wenn“ braucht „feld“ und genau eines von „ist“ oder „enthaelt“.')
            return
        ziel = bekannt.get(wenn["feld"])
        if ziel is None:
            fehler.append(f'{wo}: „wenn“ bezieht sich auf „{wenn["feld"]}“ – das Feld muss weiter oben stehen.')
            return
        if "enthaelt" in wenn and ziel["art"] != "mehrfach":
            fehler.append(f'{wo}: „enthaelt“ geht nur bei Feldern der Art „mehrfach“.')
        wert = wenn.get("ist", wenn.get("enthaelt"))
        if ziel["art"] in MIT_OPTIONEN and wert not in ziel.get("optionen", []):
            fehler.append(f'{wo}: „{wert}“ ist keine Option von „{wenn["feld"]}“.')
        if ziel["art"] == "ja_nein" and not isinstance(wert, bool):
            fehler.append(f'{wo}: bei „{wenn["feld"]}“ (ja_nein) ist der Wert true oder false.')

    for a_nr, abschnitt in enumerate(aufbau["abschnitte"], 1):
        wo_a = f"Abschnitt {a_nr}"
        if not isinstance(abschnitt, dict) or not isinstance(abschnitt.get("felder"), list):
            fehler.append(f'{wo_a}: braucht eine Liste „felder“.')
            continue
        pruefe_wenn(abschnitt.get("wenn"), wo_a)
        for f_nr, feld in enumerate(abschnitt["felder"], 1):
            wo = f"{wo_a}, Feld {f_nr}"
            if not isinstance(feld, dict):
                fehler.append(f"{wo}: muss ein Objekt sein.")
                continue
            fid, art = feld.get("id"), feld.get("art")
            if not isinstance(fid, str) or not ID_MUSTER.match(fid):
                fehler.append(f'{wo}: „id“ fehlt oder ist ungültig (Kleinbuchstaben, Ziffern, _; '
                              f'mit Buchstaben beginnen).')
                continue
            wo = f"{wo_a}, Feld „{fid}“"
            if fid in bekannt:
                fehler.append(f"{wo}: die id kommt mehrfach vor.")
            if art not in ARTEN:
                fehler.append(f'{wo}: unbekannte Art „{art}“ (erlaubt: {", ".join(sorted(ARTEN))}).')
                continue
            if not isinstance(feld.get("text"), str) or not feld["text"].strip():
                fehler.append(f'{wo}: „text“ (Beschriftung) fehlt.')
            if art in MIT_OPTIONEN:
                opt = feld.get("optionen")
                if not isinstance(opt, list) or not opt or not all(isinstance(o, str) and o for o in opt) \
                        or len(set(opt)) != len(opt):
                    fehler.append(f'{wo}: „optionen“ braucht eine Liste verschiedener Texte.')
            elif "optionen" in feld:
                fehler.append(f'{wo}: „optionen“ gibt es nur bei „auswahl“ und „mehrfach“.')
            pruefe_wenn(feld.get("wenn"), wo)
            bekannt[fid] = feld
    if fehler:
        raise ValidationError(fehler)


def felder(aufbau):
    """(abschnitt, feld) in Reihenfolge."""
    for abschnitt in aufbau.get("abschnitte", []):
        for feld in abschnitt.get("felder", []):
            yield abschnitt, feld


def feld_namen(aufbau):
    return {f["id"]: f for _, f in felder(aufbau)}


# --- Sichtbarkeit ------------------------------------------------------------

def _erfuellt(wenn, werte, sichtbar):
    if not wenn:
        return True
    fid = wenn["feld"]
    if not sichtbar.get(fid):
        return False
    wert = werte.get(fid)
    if "enthaelt" in wenn:
        return isinstance(wert, list) and wenn["enthaelt"] in wert
    return wert == wenn["ist"]


def sichtbare_felder(aufbau, werte):
    """id -> True/False: gilt das Feld bei diesen Werten? (Abschnitt und Feld, der Reihe nach)"""
    sichtbar = {}
    for abschnitt in aufbau.get("abschnitte", []):
        a_sichtbar = _erfuellt(abschnitt.get("wenn"), werte, sichtbar)
        for feld in abschnitt.get("felder", []):
            sichtbar[feld["id"]] = a_sichtbar and _erfuellt(feld.get("wenn"), werte, sichtbar)
    return sichtbar


# --- Django-Formular ---------------------------------------------------------

def _django_feld(feld):
    art, kw = feld["art"], {"label": feld["text"], "required": False, "help_text": feld.get("hilfe", "")}
    if art == "text":
        return forms.CharField(max_length=MAX_LAENGE["text"], **kw)
    if art == "mehrzeilig":
        return forms.CharField(max_length=MAX_LAENGE["mehrzeilig"], widget=forms.Textarea(attrs={"rows": 6}), **kw)
    if art == "email":
        return forms.EmailField(max_length=MAX_LAENGE["email"], **kw)
    if art == "telefon":
        return forms.RegexField(regex=r"^[0-9 +()/\-]{3,40}$", max_length=40,
                                error_messages={"invalid": "Bitte nur Ziffern, Leerzeichen und + ( ) / -."},
                                widget=forms.TextInput(attrs={"type": "tel"}), **kw)
    if art == "zahl":
        if feld.get("einheit"):
            kw["label"] = f'{feld["text"]} ({feld["einheit"]})'
        return forms.DecimalField(max_digits=15, decimal_places=4, localize=True, **kw)
    if art == "datum":
        return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), **kw)
    if art == "auswahl":
        wahl = [(o, o) for o in feld["optionen"]]
        return forms.ChoiceField(choices=[("", "– bitte wählen –")] + wahl, **kw)
    if art == "mehrfach":
        return forms.MultipleChoiceField(choices=[(o, o) for o in feld["optionen"]],
                                         widget=forms.CheckboxSelectMultiple, **kw)
    return forms.BooleanField(**kw)          # ja_nein


def _als_json(art, wert):
    """Wert aus cleaned_data so, wie er gespeichert wird (JSON-tauglich); None/leer = nicht angegeben."""
    if wert in (None, "", []):
        return None
    if art == "zahl":
        d = wert.normalize() if isinstance(wert, Decimal) else Decimal(str(wert))
        return int(d) if d == d.to_integral_value() else float(d)
    if art == "datum":
        return wert.isoformat()
    if art == "ja_nein":
        return bool(wert)
    return wert


def _aus_json(art, wert):
    """Gespeicherter Wert → Anfangswert im Formular."""
    if wert is None:
        return None
    if art == "datum":
        try:
            return date.fromisoformat(wert)
        except (TypeError, ValueError):
            return None
    return wert


class AntwortFormular(forms.Form):
    """Formular aus einem Aufbau. `neu`: mit Schutzfeldern gegen Automaten (erstes Absenden)."""

    website = forms.CharField(required=False, label="Webseite (bitte leer lassen)",      # verstecktes Feld
                              widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}))
    zeit = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, aufbau, *args, werte=None, neu=True, **kwargs):
        initial = kwargs.pop("initial", {}) or {}
        if werte:
            for fid, f in feld_namen(aufbau).items():
                if fid in werte:
                    initial[PREFIX + fid] = _aus_json(f["art"], werte[fid])
        if neu:
            initial["zeit"] = signing.TimestampSigner(salt="fv-formular").sign("x")
        super().__init__(*args, initial=initial, **kwargs)
        self.aufbau, self.neu = aufbau, neu
        if not neu:
            del self.fields["website"], self.fields["zeit"]
        for _, feld in felder(aufbau):
            self.fields[PREFIX + feld["id"]] = _django_feld(feld)

    def clean(self):
        daten = super().clean()
        if self.neu:
            if daten.get("website"):
                raise ValidationError("Das Formular konnte nicht gesendet werden.")
            signer = signing.TimestampSigner(salt="fv-formular")
            try:
                signer.unsign(daten.get("zeit", ""), max_age=86400)
            except signing.SignatureExpired:
                raise ValidationError("Das Formular ist abgelaufen – bitte die Seite neu laden.")
            except signing.BadSignature:
                raise ValidationError("Das Formular konnte nicht gesendet werden – bitte die Seite neu laden.")
            try:
                signer.unsign(daten.get("zeit", ""), max_age=MIN_SEKUNDEN)
                raise ValidationError("Das ging sehr schnell – bitte das Formular noch einmal absenden.")
            except signing.SignatureExpired:
                pass                                         # alt genug: von Hand ausgefüllt
        werte = {f["id"]: _als_json(f["art"], daten.get(PREFIX + f["id"])) for _, f in felder(self.aufbau)}
        sichtbar = sichtbare_felder(self.aufbau, werte)
        for _, f in felder(self.aufbau):
            if not sichtbar[f["id"]]:
                werte[f["id"]] = None
                self.errors.pop(PREFIX + f["id"], None)     # ausgeblendete Felder nicht prüfen
            elif f.get("pflicht") and werte[f["id"]] in (None, False):
                self.add_error(PREFIX + f["id"], "Bitte ausfüllen." if f["art"] != "ja_nein"
                               else "Bitte bestätigen.")
        self.werte = {k: v for k, v in werte.items() if v is not None}
        return daten

    def abschnitte(self):
        """Für die Vorlage: [(abschnitt, [(feld, BoundField)])]"""
        return [(a, [(f, self[PREFIX + f["id"]]) for f in a.get("felder", [])])
                for a in self.aufbau.get("abschnitte", [])]


# --- Anzeige und Vergleich ---------------------------------------------------

def anzeigewert(feld, wert):
    if wert is None:
        return "–"
    if feld["art"] == "ja_nein":
        return "ja" if wert else "nein"
    if feld["art"] == "mehrfach":
        return ", ".join(wert)
    if feld["art"] == "datum":
        try:
            return date.fromisoformat(wert).strftime("%d.%m.%Y")
        except ValueError:
            return str(wert)
    if feld["art"] == "zahl":
        text = str(wert).replace(".", ",")
        return f'{text} {feld["einheit"]}' if feld.get("einheit") else text
    return str(wert)


def zeilen(aufbau, werte):
    """[(beschriftung, anzeigewert)] der angegebenen Felder, in Reihenfolge des Aufbaus."""
    return [(f["text"], anzeigewert(f, werte[f["id"]])) for _, f in felder(aufbau) if f["id"] in werte]


def unterschiede(aufbau, alt, neu):
    """[(beschriftung, alter Wert, neuer Wert)] für geänderte Felder."""
    ergebnis = []
    namen = feld_namen(aufbau)
    for fid in list(namen) + [k for k in (alt.keys() | neu.keys()) if k not in namen]:
        if alt.get(fid) != neu.get(fid):
            f = namen.get(fid, {"art": "text", "text": fid})
            ergebnis.append((f["text"], anzeigewert(f, alt.get(fid)), anzeigewert(f, neu.get(fid))))
    return ergebnis


# --- Übersicht für die Verwaltung ------------------------------------------------

def _wert_text(wert):
    if wert is True:
        return "ja"
    if wert is False:
        return "nein"
    return f"„{wert}“"


def _bedingung_text(wenn, namen):
    if not wenn:
        return ""
    ziel = namen.get(wenn.get("feld"), {}).get("text", wenn.get("feld"))
    if "enthaelt" in wenn:
        return f"„{ziel}“ enthält {_wert_text(wenn['enthaelt'])}"
    return f"„{ziel}“ = {_wert_text(wenn.get('ist'))}"


def uebersicht(aufbau):
    """Zeilen für die Tabelle unter dem Aufbau: (abschnitt, text, id, art, optionen, pflicht, bedingung).

    Abschnittsbedingungen stehen beim ersten Feld des Abschnitts. Wirft ValidationError wie
    pruefe_aufbau, damit die Verwaltung statt einer schiefen Tabelle die Fehler zeigt.
    """
    pruefe_aufbau(aufbau)
    namen = feld_namen(aufbau)
    zeilen_ = []
    for a_nr, abschnitt in enumerate(aufbau["abschnitte"], 1):
        titel = abschnitt.get("titel") or f"(Abschnitt {a_nr})"
        a_bed = _bedingung_text(abschnitt.get("wenn"), namen)
        for f_nr, feld in enumerate(abschnitt["felder"]):
            bed = [b for b in (f"Abschnitt nur wenn {a_bed}" if a_bed and f_nr == 0 else "",
                               f"wenn {_bedingung_text(feld.get('wenn'), namen)}" if feld.get("wenn") else "") if b]
            zeilen_.append((titel if f_nr == 0 else "", feld["text"], feld["id"], feld["art"],
                            ", ".join(feld.get("optionen", [])), bool(feld.get("pflicht")), "; ".join(bed)))
    return zeilen_
