"""Inhalte aus einem Drupal-Export (scripts/drupal-export.sh) übernehmen.

    fv-manage drupal_importieren /tmp/inhalte [--plan uebernahme.json] [--probelauf]

<verzeichnis> ist das entpackte inhalte.tar.gz (mit inhalte/ oder direkt dessen Inhalt).
Übernommen werden Seiten (Titel, Datum, Text), ihre Dateien als Anhänge, Kurzadressen
und Weiterleitungen der alten Adressen (node/<nr> und Aliase). Der Plan (JSON, optional)
legt Stufen, Korrekturen, Menüs und Startseite fest:

    {
      "standard_stufe": "Mitglieder",             # ohne Angabe und ohne passenden Tag
      "tags": {"News": "Öffentlich", "Vorstand": "Vorstand"},   # Tag -> Stufe (höchste gilt)
      "ersetzen": [["Mitgleider", "Mitglieder"]], # in Titeln und Texten
      "seiten": {"14": {"titel": "Aufnahmeantrag", "kurzadresse": "aufnahmeantrag",
                        "stufe": "Öffentlich", "angeheftet": false, "datum_zeigen": false},
                 "9": {"weglassen": true}},
      "webseite": {"impressum": 4, "datenschutz": 5},
      "startseite": {"titel": "Willkommen", "inhalt": "<p>…</p>"},
      "menue": [{"ort": "kopf", "beschriftung": "Satzung", "seite": 10},
                {"ort": "kopf", "beschriftung": "Aktuelles", "adresse": "/aktuelles/"},
                {"ort": "kopf", "beschriftung": "Leistungen",            # ohne Ziel: nur Obermenü
                 "unterpunkte": [{"beschriftung": "Schulungen", "seite": 14}]},
                {"ort": "fuss", "beschriftung": "Status", "adresse": "https://…",
                 "neues_fenster": true}],
      "weiterleitungen": {"pdf/Aufnahmeantrag.pdf": 14, "anleitung": null},
      "dateien": {"14": [12]},                    # Datei (fid) zusätzlich an diese Seite hängen
      "formulare": [{"name": "Kontakt", "einleitung": "…", "empfaenger": "info@example.org",
                     "loeschfrist_tage": 90, "aufbau": {"abschnitte": […]}, "seiten": [18]}]
    }

Seiten werden im Plan mit ihrer Drupal-Nummer (nid) genannt. Ein zweiter Lauf
aktualisiert die schon übernommenen Seiten (erkannt an der Weiterleitung node/<nr>),
statt sie doppelt anzulegen; vorhandene Anhänge gleichen Namens bleiben.
"""

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from seiten import kurzadressen
from seiten.models import Anhang, Formular, Menuepunkt, Seite, Stufe, Webseite, Weiterleitung
from seiten.stufen import OEFFENTLICH

GRUND = "aus Drupal übernommen"
# Dateien, die Drupal selbst erzeugt (Symbole der Medien), nicht übernehmen
SYSTEMDATEIEN = re.compile(r"^public://media-icons/")


class Probelauf(Exception):
    """Bricht die Transaktion am Ende des Probelaufs ab."""


def tsv(pfad):
    if not pfad.exists():
        return []
    with pfad.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def alte_adresse(pfad):
    """Pfad wie ihn die Webseite nachschlägt: normalisiert, Umlaute %-kodiert."""
    return kurzadressen.normalisiere(quote(unquote(pfad), safe="/"))


def kurzadresse_aus(alias):
    """/Spenden → spenden, /datenschutzerklärung → datenschutzerklaerung"""
    s = unquote(alias).strip("/").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or None


def text_bereinigen(html):
    """Drupal/CKEditor-Reste entfernen: data-Attribute, leere Absätze."""
    html = re.sub(r'\s+data-[a-z-]+="[^"]*"', "", html)
    html = re.sub(r"<p>(\s|&nbsp;|\u00a0|<br\s*/?>)*</p>", "", html)
    return html.strip()


class Command(BaseCommand):
    help = "Inhalte aus einem Drupal-Export (drupal-export.sh) übernehmen."

    def add_arguments(self, parser):
        parser.add_argument("verzeichnis", help="entpacktes inhalte.tar.gz")
        parser.add_argument("--plan", help="Übernahmeplan (JSON)")
        parser.add_argument("--probelauf", action="store_true", help="Nur prüfen und anzeigen, nichts speichern.")

    # ------------------------------------------------------------------ Einlesen
    def _einlesen(self, verzeichnis):
        d = Path(verzeichnis)
        if (d / "inhalte").is_dir():
            d = d / "inhalte"
        if not (d / "seiten.tsv").exists():
            raise CommandError(f"{d}/seiten.tsv fehlt – ist das ein entpacktes inhalte.tar.gz?")
        self.dir = d
        self.seiten_tsv = tsv(d / "seiten.tsv")
        self.adressen = [z for z in tsv(d / "adressen.tsv") if z.get("status", "1") == "1"]
        self.tags = {}
        for z in tsv(d / "tags.tsv"):
            self.tags.setdefault(z["nid"], []).append(z["name"])
        self.hat_tags = (d / "tags.tsv").exists()
        # Dateien je Seite: anhaenge.tsv (neuer Export), sonst file_usage aus dateien.tsv
        self.dateien = {}
        quelle = tsv(d / "anhaenge.tsv")
        if quelle:
            for z in quelle:
                self.dateien.setdefault(z["nid"], []).append(z)
        else:
            for z in tsv(d / "dateien.tsv"):
                if z.get("verwendet_von") == "node":
                    self.dateien.setdefault(z["nid"], []).append(z)

    def _datei_pfad(self, z):
        kandidaten = list((self.dir / "dateien").glob(f"{z['fid']}-*"))
        return kandidaten[0] if kandidaten else None

    # ------------------------------------------------------------------ Hilfen
    def _stufe(self, name, wo):
        if name in (None, "", OEFFENTLICH):
            return None
        s = self.stufen.get(name)
        if s is None:
            raise CommandError(f"{wo}: Stufe „{name}“ gibt es nicht (vorhanden: {', '.join(self.stufen)}).")
        return s

    def _stufe_fuer(self, nid, angabe):
        if "stufe" in angabe:
            return self._stufe(angabe["stufe"], f"Seite {nid}"), "Plan"
        tags = self.tags.get(nid, [])
        zuordnung = self.plan.get("tags", {})
        bekannte = [t for t in tags if t in zuordnung]
        for t in tags:
            if t not in zuordnung:
                self.warnung(f"node/{nid}: Tag „{t}“ ist im Plan nicht zugeordnet – zählt nicht.")
        if bekannte:
            stufen = [self._stufe(zuordnung[t], f"Tag {t}") for t in bekannte]
            beste = max(stufen, key=lambda s: s.rang if s else 0)   # die strengste gilt
            return beste, "Tags " + ", ".join(bekannte)
        return self._stufe(self.plan.get("standard_stufe", "Mitglieder"), "standard_stufe"), "Standard"

    def _ersetzen(self, text):
        for alt, neu in self.plan.get("ersetzen", []):
            text = text.replace(alt, neu)
        return text

    def warnung(self, text):
        self.warnungen.append(text)

    # ------------------------------------------------------------------ Ablauf
    def handle(self, verzeichnis, plan=None, probelauf=False, **opts):
        self._einlesen(verzeichnis)
        self.plan = json.loads(Path(plan).read_text(encoding="utf-8")) if plan else {}
        self.stufen = {s.name: s for s in Stufe.objects.all()}
        self.warnungen = []
        self.probelauf = probelauf
        # Stufen im Plan vorab prüfen, nicht erst, wenn eine Seite sie braucht
        self._stufe(self.plan.get("standard_stufe", "Mitglieder"), "standard_stufe")
        for tag, name in self.plan.get("tags", {}).items():
            self._stufe(name, f"Tag {tag}")
        for nid, a in self.plan.get("seiten", {}).items():
            if "stufe" in a:
                self._stufe(a["stufe"], f"Seite {nid}")
        if not self.hat_tags:
            self.warnung("Export ohne tags.tsv (ältere Fassung von drupal-export.sh): Stufen nur aus dem Plan "
                         f"oder „{self.plan.get('standard_stufe', 'Mitglieder')}“.")
        try:
            with transaction.atomic():
                self._uebernehmen()
                if probelauf:
                    raise Probelauf
        except Probelauf:
            pass
        for w in self.warnungen:
            self.stdout.write(self.style.WARNING(f"Hinweis: {w}"))
        self.stdout.write(self.style.SUCCESS(
            "Probelauf – nichts gespeichert." if probelauf else "Übernahme abgeschlossen."))

    def _uebernehmen(self):
        angaben = self.plan.get("seiten", {})
        alias_von = {}                               # nid -> [alias]
        for z in self.adressen:
            m = re.fullmatch(r"/node/(\d+)", z["systempfad"])
            if m:
                alias_von.setdefault(m.group(1), []).append(z["adresse"])
        self.neu = {}                                # nid -> Seite
        self.anhaenge = {}                           # Dateiname -> Anhang (für Links im Text)
        zeilen = []

        for z in self.seiten_tsv:
            nid = z["nid"]
            a = angaben.get(nid, {})
            if a.get("weglassen"):
                zeilen.append((nid, "weggelassen", z["titel"], "", ""))
                continue
            if z.get("veroeffentlicht") != "1" and not a.get("auch_entwurf"):
                zeilen.append((nid, "Entwurf, weggelassen", z["titel"], "", ""))
                continue
            s, aktion = self._seite(nid, z, a, alias_von.get(nid, []))
            if s is None:
                continue
            self.neu[nid] = s
            stufe = s.stufe.name if s.stufe_id else OEFFENTLICH
            zeilen.append((nid, aktion, s.titel, stufe + f" ({self._stufe_grund})",
                           "/" + s.kurzadresse if s.kurzadresse else ""))

        # Texte: Links auf alte Adressen und Dateien umschreiben (erst jetzt sind alle Seiten da)
        for nid, s in self.neu.items():
            neu = self._links(s.inhalt, s)
            if neu != s.inhalt:
                s.inhalt = neu
                s._change_reason = GRUND + " (Links angepasst)"
                s.save()

        self._weiterleitungen(alias_von)
        self._webseite()
        self._menue()
        self._formulare()

        self.stdout.write(f"{'nid':>4}  {'Aktion':<20} {'Titel':<45} {'Stufe':<32} Adresse")
        for nid, aktion, titel, stufe, adr in zeilen:
            self.stdout.write(f"{nid:>4}  {aktion:<20} {titel[:45]:<45} {stufe:<32} {adr}")

    def _seite(self, nid, z, a, aliase):
        w = Weiterleitung.objects.filter(pfad=f"node/{nid}").first()
        s = Seite.objects.filter(pk=w.seite_id).first() if w and w.seite_id else None
        aktion = "aktualisiert" if s else "neu"
        s = s or Seite()
        s.titel = self._ersetzen(a.get("titel", z["titel"]))
        erstellt = datetime.fromisoformat(z["erstellt"])
        s.datum = a.get("datum") or erstellt.date()
        s.stufe, self._stufe_grund = self._stufe_fuer(nid, a)
        if "angeheftet" in a:
            s.angeheftet = a["angeheftet"]
        if "datum_zeigen" in a:
            s.datum_zeigen = a["datum_zeigen"]
        datei = self.dir / f"node-{nid}.html"
        roh = datei.read_text(encoding="utf-8") if datei.exists() else ""
        if not roh.strip():
            self.warnung(f"node/{nid} „{z['titel']}“ hat keinen Text.")
        s.inhalt = self._ersetzen(text_bereinigen(a.get("inhalt", roh)))
        kurz = a["kurzadresse"] if "kurzadresse" in a else (kurzadresse_aus(aliase[0]) if aliase else None)
        s.kurzadresse = kurz or None
        try:
            s.full_clean(exclude=["kreis", "formular"])
        except ValidationError as e:
            if "kurzadresse" in e.message_dict and kurz:
                self.warnung(f"node/{nid}: Kurzadresse „{kurz}“ nicht möglich ({e.message_dict['kurzadresse'][0]}) "
                             "– Seite ohne Kurzadresse übernommen.")
                s.kurzadresse = None
                s.full_clean(exclude=["kreis", "formular"])
            else:
                self.warnung(f"node/{nid} „{z['titel']}“ übersprungen: {e.messages}")
                return None, None
        s._change_reason = f"{GRUND} (node/{nid})"
        s.save()
        Weiterleitung.objects.update_or_create(
            pfad=f"node/{nid}", defaults={"seite_id": s.pk, "art": Weiterleitung.ALT})
        self._dateien(nid, s)
        return s, aktion

    def _dateien(self, nid, s):
        vorhanden = set(s.anhaenge.values_list("dateiname", flat=True))
        gesehen = set()
        zusatz = []
        for fid in self.plan.get("dateien", {}).get(nid, []):
            z = next((z for zs in self.dateien.values() for z in zs if z["fid"] == str(fid)), None)
            if z is None:
                self.warnung(f"node/{nid}: Datei {fid} aus dem Plan gibt es im Export nicht.")
            else:
                zusatz.append(z)
        for z in self.dateien.get(nid, []) + zusatz:
            if z["fid"] in gesehen or SYSTEMDATEIEN.match(z.get("uri", "")):
                continue
            gesehen.add(z["fid"])
            pfad = self._datei_pfad(z)
            name = z["dateiname"]
            if pfad is None:
                self.warnung(f"node/{nid}: Datei „{name}“ fehlt im Export (privat? neue drupal-export.sh nehmen).")
                continue
            endung = Path(name).suffix.lower().lstrip(".")
            if endung not in settings.ANHANG_ENDUNGEN:
                self.warnung(f"node/{nid}: Datei „{name}“ hat eine nicht erlaubte Endung – übersprungen.")
                continue
            if pfad.stat().st_size > settings.ANHANG_MAX_BYTES:
                self.warnung(f"node/{nid}: Datei „{name}“ ist zu groß – übersprungen.")
                continue
            # Bilder bekommen beim Speichern einen neuen Namen (Endung), daher am Stamm vergleichen
            alt = next((a for a in s.anhaenge.all() if Path(a.dateiname).stem == Path(name).stem[:240]), None)
            if name in vorhanden or alt:
                self.anhaenge[Path(name).name] = alt or s.anhaenge.get(dateiname=name)
                continue
            # wie beim Hochladen: Bilder werden ohne Metadaten neu geschrieben und verkleinert
            an = Anhang(seite=s, dateiname=name[:255], datei=ContentFile(pfad.read_bytes(), name=name))
            an._change_reason = f"{GRUND} (node/{nid})"
            an.save()
            if self.probelauf:
                self._probedateien(an)          # Dateien des Probelaufs nicht liegen lassen
            self.anhaenge[Path(name).name] = an

    def _probedateien(self, an):
        for f in (an.datei, an.bild, an.vorschaubild):
            if f:
                f.storage.delete(f.name)

    def _links(self, html, seite):
        def ersetze(m):
            ziel = unquote(m.group(2))
            pfad = re.sub(r"^https?://[^/]+", "", ziel)
            # Dateien: /system/files/…, /sites/default/files/…
            d = re.match(r"^/(?:system/files|sites/[^/]+/files)/(.+)$", pfad)
            if d:
                name = Path(d.group(1)).name
                # lieber der Anhang dieser Seite, sonst der gleichnamige einer anderen
                an = next((a for a in seite.anhaenge.all() if a.dateiname == name), None) \
                    or self.anhaenge.get(name)
                if an:
                    return f'{m.group(1)}"{an.get_absolute_url()}"'
                self.warnung(f"Link auf Datei {pfad} ohne passenden Anhang – bleibt stehen.")
                return m.group(0)
            n = re.match(r"^/node/(\d+)/?$", pfad)
            if n and n.group(1) in self.neu:
                return f'{m.group(1)}"{self.neu[n.group(1)].get_absolute_url()}"'
            for z in self.adressen:
                if pfad.rstrip("/").lower() == unquote(z["adresse"]).rstrip("/").lower():
                    k = re.fullmatch(r"/node/(\d+)", z["systempfad"])
                    if k and k.group(1) in self.neu:
                        return f'{m.group(1)}"{self.neu[k.group(1)].get_absolute_url()}"'
            return m.group(0)
        return re.sub(r'(href=)"([^"]+)"', ersetze, html)

    def _weiterleitungen(self, alias_von):
        def anlegen(pfad, nid):
            norm = alte_adresse(pfad)
            ziel = self.neu.get(str(nid)) if nid is not None else None
            if nid is not None and ziel is None:
                self.warnung(f"Weiterleitung /{norm}: Seite {nid} wurde nicht übernommen – „gibt es nicht mehr“.")
            if ziel and ziel.kurzadresse == norm:
                return                                   # die Kurzadresse selbst
            try:
                kurzadressen.pruefe_pfad(norm)
            except ValidationError as e:
                self.warnung(f"Weiterleitung /{norm} nicht möglich: {e.messages[0]}")
                return
            if Seite.objects.filter(kurzadresse=norm).exclude(pk=getattr(ziel, "pk", None)).exists():
                self.warnung(f"Weiterleitung /{norm}: Adresse gehört einer anderen Seite – übersprungen.")
                return
            Weiterleitung.objects.update_or_create(
                pfad=norm, defaults={"seite_id": ziel.pk if ziel else None, "art": Weiterleitung.ALT})

        for nid, aliase in alias_von.items():
            for alias in aliase:
                anlegen(alias, nid if nid in self.neu else None)
        for pfad, nid in self.plan.get("weiterleitungen", {}).items():
            anlegen(pfad, nid)

    def _webseite(self):
        w = Webseite.aktuell()
        for feld in ("impressum", "datenschutz", "nutzungsordnung"):
            nid = self.plan.get("webseite", {}).get(feld)
            if nid is not None:
                setattr(w, feld, self.neu.get(str(nid)))
        for feld in ("name", "slogan"):
            if feld in self.plan.get("webseite", {}):
                setattr(w, feld, self.plan["webseite"][feld])
        w.save()
        st = self.plan.get("startseite")
        if st:
            s = w.startseite or Seite(titel="Startseite", datum=timezone.localdate(), stufe=None)
            s.titel = st.get("titel", s.titel)
            s.inhalt = st.get("inhalt", s.inhalt)
            s._change_reason = GRUND + " (Startseite)"
            s.save()
            if not w.startseite_id:
                w.startseite = s
                w.save()

    def _menue(self):
        for i, m in enumerate(self.plan.get("menue", []), 1):
            ort = m.get("ort", Menuepunkt.KOPF)
            ober = self._menuepunkt(m, ort, None, i)
            if ober is None:
                continue
            if m.get("unterpunkte") and ort not in Menuepunkt.MIT_UNTERPUNKTEN:
                self.warnung(f"Menüpunkt „{m['beschriftung']}“: Unterpunkte gibt es nur in Kopfzeile und "
                             "Seitenleiste – übersprungen.")
                continue
            for j, u in enumerate(m.get("unterpunkte", []), 1):
                self._menuepunkt(u, ort, ober, j)

    def _menuepunkt(self, m, ort, ober, i):
        seite = self.neu.get(str(m["seite"])) if "seite" in m else None
        if "seite" in m and seite is None:
            self.warnung(f"Menüpunkt „{m['beschriftung']}“: Seite {m['seite']} nicht übernommen – übersprungen.")
            return None
        punkt, _ = Menuepunkt.objects.update_or_create(
            ort=ort, beschriftung=m["beschriftung"], obermenue=ober,
            defaults={"seite": seite, "adresse": m.get("adresse", "") if seite is None else "",
                      "reihenfolge": m.get("reihenfolge", i * 10),
                      "neues_fenster": bool(m.get("neues_fenster", False))})
        try:
            punkt.full_clean()
        except ValidationError as e:
            self.warnung(f"Menüpunkt „{m['beschriftung']}“: {'; '.join(e.messages)}")
        return punkt

    def _formulare(self):
        """Formulare anlegen bzw. aktualisieren (nach Name) und unter Seiten setzen."""
        for f in self.plan.get("formulare", []):
            form = Formular.objects.filter(name=f["name"]).first() or Formular(name=f["name"])
            for feld in ("einleitung", "empfaenger", "aufbau", "loeschfrist_tage", "aktiv"):
                if feld in f:
                    setattr(form, feld, f[feld])
            try:
                form.full_clean()
            except ValidationError as e:
                self.warnung(f"Formular „{f['name']}“ nicht angelegt: {'; '.join(e.messages)}")
                continue
            form._change_reason = GRUND
            form.save()
            for nid in f.get("seiten", []):
                seite = self.neu.get(str(nid))
                if seite is None:
                    self.warnung(f"Formular „{f['name']}“: Seite {nid} nicht übernommen.")
                    continue
                seite.formular = form
                seite._change_reason = GRUND + " (Formular)"
                seite.save()
