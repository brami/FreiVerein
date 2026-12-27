"""Antworten nach Ablauf der Löschfrist löschen – samt Verlauf (FV-3).

Die Frist zählt ab der letzten Änderung (Antwort.geaendert) und ist je Formular einstellbar.
Läuft täglich mit der Sicherung (deploy/setup-server-fv-web.sh); von Hand:

    fv-manage formulare_aufraeumen [--probelauf]
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from seiten.models import Antwort, Formular


class Command(BaseCommand):
    help = "Antworten nach Ablauf der Löschfrist des Formulars löschen (samt Verlauf)."

    def add_arguments(self, parser):
        parser.add_argument("--probelauf", action="store_true", help="Nur anzeigen, nichts löschen.")

    def handle(self, *args, probelauf=False, **opts):
        jetzt = timezone.now()
        gesamt = 0
        for f in Formular.objects.all():
            alt = Antwort.objects.filter(formular=f, geaendert__lt=jetzt - timedelta(days=f.loeschfrist_tage))
            for a in alt:
                gesamt += 1
                if not probelauf:
                    a.loeschen_mit_verlauf()
        art = "würden gelöscht" if probelauf else "gelöscht"
        if gesamt or opts.get("verbosity", 1) > 1:
            self.stdout.write(f"Formulare: {gesamt} Antwort(en) {art}.")
