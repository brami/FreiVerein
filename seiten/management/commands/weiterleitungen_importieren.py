"""Weiterleitungen von Adressen der früheren Webseite einlesen.

    sudo fv-manage weiterleitungen_importieren datei.csv [--probe]

Die Datei hat zwei Spalten, getrennt durch Semikolon (oder Komma/Tabulator):

    alter_pfad;seiten_nr
    node/12;7
    verein/vorstand;7
    https://alte-webseite.example/termine/;12

Eine Kopfzeile wird erkannt und übersprungen. Der alte Pfad darf mit oder ohne
Domain und Schrägstriche angegeben werden. Vorhandene Weiterleitungen derselben
Adresse werden auf die neue Seite umgestellt. --probe prüft nur und ändert nichts.
"""

import csv
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from seiten.kurzadressen import normalisiere, pruefe_pfad
from seiten.models import Seite, Weiterleitung


class _Semikolon(csv.excel):
    delimiter = ";"


class Command(BaseCommand):
    help = "Weiterleitungen (alter Pfad → Seitennummer) aus einer CSV-Datei einlesen."

    def add_arguments(self, parser):
        parser.add_argument("datei", type=Path)
        parser.add_argument("--probe", action="store_true", help="nur prüfen, nichts ändern")

    def handle(self, datei, probe=False, **opts):
        if not datei.is_file():
            raise CommandError(f"Datei nicht gefunden: {datei}")
        text = datei.read_text(encoding="utf-8-sig")
        try:
            dialekt = csv.Sniffer().sniff(text[:2048], delimiters=";,\t")
        except csv.Error:
            dialekt = _Semikolon
        seiten = {s.pk: s for s in Seite.objects.only("pk", "titel", "kurzadresse")}
        kurz = {s.kurzadresse for s in seiten.values() if s.kurzadresse}

        neu = geaendert = gleich = 0
        fehler = []
        with transaction.atomic():
            for nr, zeile in enumerate(csv.reader(text.splitlines(), dialekt), start=1):
                if not zeile or not "".join(zeile).strip() or zeile[0].lstrip().startswith("#"):
                    continue
                if len(zeile) < 2:
                    fehler.append((nr, "zwei Spalten erwartet: alter_pfad;seiten_nr"))
                    continue
                roh, ziel = zeile[0].strip(), zeile[1].strip()
                if not ziel.isdigit():
                    if nr == 1:
                        continue          # Kopfzeile
                    fehler.append((nr, f"„{ziel}“ ist keine Seitennummer"))
                    continue
                pfad = normalisiere(roh)
                try:
                    pruefe_pfad(pfad)
                except ValidationError as e:
                    fehler.append((nr, f"/{pfad}: {e.messages[0]}"))
                    continue
                seite = seiten.get(int(ziel))
                if seite is None:
                    fehler.append((nr, f"Seite Nr. {ziel} gibt es nicht"))
                    continue
                if pfad in kurz:
                    fehler.append((nr, f"/{pfad} ist schon eine Kurzadresse"))
                    continue
                w = Weiterleitung.objects.filter(pfad=pfad).first()
                if w is None:
                    Weiterleitung.objects.create(pfad=pfad, seite=seite, art=Weiterleitung.ALT)
                    neu += 1
                elif w.seite_id == seite.pk:
                    gleich += 1
                else:
                    w.seite_id, w.art = seite.pk, Weiterleitung.ALT
                    w.save(update_fields=["seite", "art"])
                    geaendert += 1
            if probe:
                transaction.set_rollback(True)

        for nr, grund in fehler:
            self.stderr.write(f"Zeile {nr}: {grund}")
        vorsatz = "Probe – nichts geändert. Es wären: " if probe else ""
        self.stdout.write(f"{vorsatz}{neu} neu, {geaendert} umgestellt, {gleich} unverändert, "
                          f"{len(fehler)} Fehler.")
        if fehler and not probe:
            self.stdout.write("Fehlerhafte Zeilen wurden übersprungen.")
