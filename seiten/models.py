import re
from pathlib import Path
from uuid import uuid4

import nh3

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.contrib.auth.models import Group
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import Truncator
from simple_history.models import HistoricalRecords

from . import farben

from .bilder import fassungen, ist_bildname, pruefe_bild
from .kurzadressen import normalisiere, pruefe_kurzadresse, pruefe_pfad
from .stufen import OEFFENTLICH

# Erlaubte HTML-Elemente im Seiteninhalt; alles andere entfernt nh3.
ERLAUBTE_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "sub", "sup",
    "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "hr",
    "a", "table", "thead", "tbody", "tr", "th", "td", "caption",
}
ERLAUBTE_ATTRIBUTE = {
    "a": {"href", "title"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}


def bereinige_html(html: str) -> str:
    return nh3.clean(
        html or "",
        tags=ERLAUBTE_TAGS,
        attributes=ERLAUBTE_ATTRIBUTE,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def private_storage():
    """Ablage für Anhänge außerhalb des Webverzeichnisses (ohne öffentliche URL).

    Als Funktion angegeben, damit der Pfad aus den Einstellungen kommt und nicht
    in den Migrationen festgeschrieben wird.
    """
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


class Stufe(models.Model):
    """Eine Stufe (Gruppe) – frei benennbar, nach Rang geordnet.

    Wer einer Stufe angehört, sieht alle Seiten dieser und aller niedrigeren Stufen.
    „Öffentlich“ (ohne Anmeldung) ist fest die unterste Stufe und hat keinen Eintrag.
    Zu jeder Stufe gehört eine gleichnamige Django-Gruppe; über sie werden Personen
    zugeordnet.
    """

    name = models.CharField(max_length=60, unique=True)
    rang = models.PositiveSmallIntegerField(
        unique=True, validators=[MinValueValidator(1)],
        help_text="Höhere Zahl = höhere Stufe. Abstände (10, 20, 30 …) lassen Platz für spätere Stufen.",
    )
    darf_bearbeiten = models.BooleanField(
        "darf bearbeiten", default=False,
        help_text="Seiten anlegen und ändern, Benutzer verwalten, Versionsverlauf, Newsletter. "
                  "Für diese Stufe ist die Zwei-Faktor-Anmeldung Pflicht.",
    )
    gruppe = models.OneToOneField(Group, on_delete=models.PROTECT, related_name="stufe",
                                  editable=False)

    class Meta:
        verbose_name = "Stufe"
        verbose_name_plural = "Stufen"
        ordering = ["rang"]

    def __str__(self):
        return self.name

    def clean(self):
        andere = Group.objects.filter(name=self.name)
        if self.gruppe_id:
            andere = andere.exclude(pk=self.gruppe_id)
        if andere.filter(stufe__isnull=False).exists() or (self.gruppe_id and andere.exists()):
            raise ValidationError({"name": "Diesen Namen trägt bereits eine andere Gruppe."})

    def save(self, *args, **kwargs):
        # Gruppe anlegen bzw. mit umbenennen
        if self.gruppe_id:
            if self.gruppe.name != self.name:
                self.gruppe.name = self.name
                self.gruppe.save(update_fields=["name"])
        else:
            self.gruppe, _ = Group.objects.get_or_create(name=self.name)
        super().save(*args, **kwargs)

    @classmethod
    def voreinstellung(cls):
        """Vorschlag für neue Seiten: die höchste Stufe ohne Bearbeitungsrecht."""
        return cls.objects.filter(darf_bearbeiten=False).order_by("-rang").first()


class Webseite(models.Model):
    """Name und feste Texte der Webseite (genau ein Eintrag, Pflege durch Administratoren).

    Damit lässt sich die Anwendung ohne Änderung am Quellcode für andere Vereine
    oder Zwecke verwenden.
    """

    name = models.CharField(
        max_length=100, default="Meine Webseite",
        help_text="Kopfzeile, Fenstertitel, Betreff der E-Mails, Eintrag in der Authenticator-App.",
    )
    slogan = models.CharField(max_length=200, blank=True, help_text="Unter dem Namen in der Kopfzeile.")
    SEITENBREITEN = [
        ("schmal", "Schmal (ca. 830 px, am besten lesbar)"),
        ("mittel", "Mittel (ca. 1020 px)"),
        ("breit", "Breit (ca. 1280 px)"),
        ("voll", "Volle Fensterbreite"),
    ]
    seitenbreite = models.CharField(
        "Seitenbreite", max_length=10, choices=SEITENBREITEN, default="schmal",
        help_text="Größte Breite von Kopfzeile und Inhalt. Eingebettete HTML-Seiten und PDF "
                  "nutzen auf großen Bildschirmen ohnehin mehr Platz als der Text.",
    )
    farbschema = models.CharField(
        "Farbschema", max_length=10, choices=farben.AUSWAHL, default="rot",
        help_text="Farbe für Links, Knöpfe, die Linie unter dem Menü und die Kopfzeile.",
    )
    akzentfarbe = models.CharField(
        "Eigene Akzentfarbe", max_length=7, default="#b3141b", validators=[farben.pruefe_hex],
        help_text="Nur bei „Eigene Farben“: Links, Knöpfe, Linie unter dem Menü. "
                  "Muss auf Weiß gut lesbar sein (wird geprüft).",
    )
    kopffarbe = models.CharField(
        "Eigene Farbe der Kopfzeile", max_length=7, default="#f4f5f7", validators=[farben.pruefe_hex],
        help_text="Nur bei „Eigene Farben“: Hintergrund von Kopf- und Menüzeile – sehr hell wählen.",
    )
    logo = models.FileField(
        "Logo", storage=private_storage, upload_to="webseite/", blank=True,
        validators=[FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"]), pruefe_bild],
        help_text="Optional: Bild links in der Kopfzeile (JPG, PNG oder WebP, wird auf höchstens "
                  "800 px verkleinert, Metadaten werden entfernt). Leer: nur der Name als Text.",
    )
    kopfbild = models.FileField(
        "Kopfbild", storage=private_storage, upload_to="webseite/", blank=True,
        validators=[FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"]), pruefe_bild],
        help_text="Optional: breites Bildband rechts neben Logo und Name, z. B. 1200 × 120 px. "
                  "Wird auf dem Telefon ausgeblendet.",
    )
    favicon = models.FileField(
        "Favicon", storage=private_storage, upload_to="webseite/", blank=True,
        validators=[FileExtensionValidator(allowed_extensions=["png", "jpg", "jpeg", "webp"]), pruefe_bild],
        help_text="Optional: kleines Symbol im Browser-Tab und für Lesezeichen (PNG, am besten "
                  "quadratisch, mindestens 180 px, z. B. 512 × 512). Daraus entstehen /favicon.ico "
                  "und das Symbol für Smartphones.",
    )
    name_anzeigen = models.BooleanField(
        "Name und Slogan als Text zeigen", default=True,
        help_text="Ausschalten, wenn Logo oder Kopfbild den Namen schon enthalten.",
    )
    ueberschriften_akzent = models.BooleanField(
        "Überschriften in der Akzentfarbe", default=False,
        help_text="Überschriften im Inhalt in der Farbe des Farbschemas statt schwarz.",
    )
    suchfeld = models.BooleanField(
        "Suchfeld zeigen", default=False,
        help_text="Suchfeld oben in der Seitenleiste (falls vorhanden), sonst oben rechts. "
                  "Gefunden werden nur Seiten, die die Person lesen darf.",
    )
    brotkrumen = models.BooleanField(
        "Brotkrumen zeigen", default=False,
        help_text="Über dem Titel einer Seite ihren Platz im Menü zeigen, z. B. „Name › Obermenü › Seite“.",
    )
    stand_zeigen = models.BooleanField(
        "Stand der letzten Änderung zeigen", default=False,
        help_text="Rechts über dem Titel „Stand: <Datum der letzten Änderung>“.",
    )
    inhaber = models.CharField(
        "Inhaber", max_length=200, blank=True,
        help_text="Vollständiger Name für die Fußzeile (© …), z. B. mit „e. V.“. Leer = Name.",
    )
    ansprechpartner = models.CharField(
        "Ansprechpartner", max_length=100, default="den Vorstand",
        help_text="Ergänzt „Für ein Konto wenden Sie sich bitte an …“, z. B. „den Vorstand“.",
    )
    unterschrift = models.CharField(
        max_length=100, default="Der Vorstand",
        help_text="Unter den E-Mails, z. B. der Einladung.",
    )
    antwort_an = models.EmailField(
        "Weitere Antwortadresse", blank=True,
        help_text="Antworten auf einen Newsletter gehen an die versendende Person und an diese "
                  "Adresse, z. B. die des Vorstands.",
    )

    startseite = models.ForeignKey(
        "Seite", verbose_name="Startseite", null=True, blank=True,
        on_delete=models.PROTECT, related_name="+",
        limit_choices_to={"stufe__isnull": True, "kreis__isnull": True},
        help_text="Öffentliche Seite, die unter „/“ erscheint (z. B. „Willkommen“). Leer: die Startseite "
                  "zeigt die Beiträge. Mit Startseite stehen die Beiträge unter „/aktuelles/“ – dafür "
                  "einen Menüpunkt anlegen. Diese Seite lässt sich nicht löschen.",
    )
    impressum = models.ForeignKey(
        "Seite", verbose_name="Impressum", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        limit_choices_to={"stufe__isnull": True},
        help_text="Öffentliche Seite mit dem Impressum (§ 5 DDG); wird in der Fußzeile jeder Seite verlinkt.",
    )
    datenschutz = models.ForeignKey(
        "Seite", verbose_name="Datenschutzerklärung", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        limit_choices_to={"stufe__isnull": True},
        help_text="Öffentliche Seite mit der Datenschutzerklärung; wird in der Fußzeile verlinkt.",
    )
    nutzungsordnung = models.ForeignKey(
        "Seite", verbose_name="Nutzungsordnung der Postfächer", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        help_text="Seite mit der Nutzungsordnung; wird im Bereich „Mail“ des Kontos verlinkt.",
    )

    class Meta:
        verbose_name = "Einstellungen der Webseite"
        verbose_name_plural = "Einstellungen der Webseite"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1   # immer genau ein Eintrag
        alt = Webseite.objects.filter(pk=1).values("logo", "kopfbild", "favicon").first() or {}
        for feld, max_px in (("logo", 800), ("kopfbild", 2400), ("favicon", 512)):
            f = getattr(self, feld)
            if f and not getattr(f, "_committed", True):
                # neu hochgeladen: neu schreiben (ohne Metadaten, verkleinert)
                from django.core.files.base import ContentFile

                from .bilder import _laden, _speichern, favicon_quadrat
                if feld == "favicon":
                    daten, endung = favicon_quadrat(_laden(f.file), max_px), ".png"
                else:
                    daten, endung = _speichern(_laden(f.file), max_px)
                f.save(f"{feld}-{uuid4().hex[:12]}{endung}", ContentFile(daten), save=False)
        super().save(*args, **kwargs)
        for feld in ("logo", "kopfbild", "favicon"):
            vorher = alt.get(feld)
            if vorher and vorher != getattr(self, feld).name:
                private_storage().delete(vorher)

    @classmethod
    def aktuell(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def fuss(self):
        return self.inhaber or self.name

    def clean(self):
        super().clean()
        if self.farbschema == farben.EIGENE and farben.HEX.match(self.akzentfarbe or "") \
                and farben.HEX.match(self.kopffarbe or ""):
            fehler = farben.fehler_eigene(self.akzentfarbe, self.kopffarbe)
            if fehler:
                raise ValidationError(fehler)

    def _bild_url(self, feld):
        f = getattr(self, feld)
        if not f:
            return ""
        # Dateiname im Pfad: neues Bild = neue Adresse (Browser dürfen dauerhaft zwischenspeichern)
        return reverse("webseite_bild", args=[feld, Path(f.name).name])

    @property
    def logo_url(self):
        return self._bild_url("logo")

    @property
    def kopfbild_url(self):
        return self._bild_url("kopfbild")

    @property
    def favicon_url(self):
        return self._bild_url("favicon")

    @property
    def name_als_text(self):
        """Name und Slogan als Text – außer ausgeschaltet und ein Logo oder Kopfbild trägt den Namen."""
        return self.name_anzeigen or not (self.logo or self.kopfbild)

    @property
    def eigene_farben(self):
        return self.farbschema == farben.EIGENE

    @property
    def farben_version(self):
        return farben.version(self.akzentfarbe, self.kopffarbe)


class Kreis(models.Model):
    """Benannte Personenliste, z. B. „Ausflug 2027“ – beschränkt Seiten und Anhänge
    zusätzlich zur Stufe; auch als Newsletter-Empfänger und in Verteilern nutzbar."""

    name = models.CharField(max_length=100, unique=True)
    beschreibung = models.CharField(max_length=200, blank=True)
    personen = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="kreise")

    history = HistoricalRecords(verbose_name="Fassung", m2m_fields=[personen])

    class Meta:
        verbose_name = "Kreis"
        verbose_name_plural = "Kreise"
        ordering = ["name"]

    def __str__(self):
        return self.name


KREIS_HILFE = ("Zusätzlich zur Stufe: nur Personen in diesem Kreis (und wer bearbeiten darf) "
               "sehen das. Leer = keine Einschränkung.")


class Seite(models.Model):
    titel = models.CharField(max_length=200)
    datum = models.DateField(default=timezone.localdate)
    stufe = models.ForeignKey(
        Stufe, verbose_name="Sichtbar für", null=True, blank=True,
        on_delete=models.PROTECT, related_name="seiten",
        help_text=f"Die Seite sehen diese Stufe und alle höheren. Leer = {OEFFENTLICH} (ohne Anmeldung).",
    )
    kreis = models.ForeignKey(
        Kreis, verbose_name="Nur für Kreis", null=True, blank=True,
        on_delete=models.PROTECT, related_name="seiten", help_text=KREIS_HILFE,
    )
    datum_zeigen = models.BooleanField(
        "Datum anzeigen", default=True,
        help_text="Ausschalten für feste Seiten wie Kontakt oder Impressum: Das Datum erscheint dann "
                  "weder auf der Seite noch in Übersichten und Suchergebnissen.",
    )
    angeheftet = models.BooleanField(
        "Auf der Startseite oben anheften", default=False,
        help_text="Steht auf der Startseite vor allen anderen Beiträgen (mehrere angeheftete: "
                  "neuestes zuerst). Das Datum bleibt unverändert.",
    )
    inhalt = models.TextField(blank=True)
    formular = models.ForeignKey(
        "Formular", verbose_name="Formular", null=True, blank=True, on_delete=models.PROTECT,
        related_name="seiten",
        help_text="Optional: Formular unter dem Text der Seite (z. B. Kontaktformular). Ausfüllen darf, "
                  "wer die Seite lesen darf.",
    )
    kurzadresse = models.CharField(
        "Kurzadresse", max_length=60, unique=True, null=True, blank=True,
        validators=[pruefe_kurzadresse],
        error_messages={"unique": "Diese Kurzadresse hat schon eine andere Seite."},
        help_text="Optional, z. B. „impressum“ für /impressum. Kleinbuchstaben, Ziffern, Bindestriche. "
                  "Die Nummer der Seite bleibt gültig; eine geänderte Kurzadresse leitet weiter.",
    )
    erstellt = models.DateTimeField(auto_now_add=True)
    geaendert = models.DateTimeField(auto_now=True)

    history = HistoricalRecords(verbose_name="Fassung")

    class Meta:
        verbose_name = "Seite"
        verbose_name_plural = "Seiten"
        ordering = ["-datum", "-pk"]

    def __str__(self):
        return self.titel

    def clean(self):
        super().clean()
        self.kurzadresse = self.kurzadresse or None
        if self.kurzadresse:
            fremd = Weiterleitung.objects.filter(pfad=self.kurzadresse)
            if self.pk:
                fremd = fremd.exclude(seite_id=self.pk)
            w = fremd.first()
            if w:
                ziel = w.ziel()
                if ziel:
                    text = (f"Diese Adresse leitet auf die Seite „{ziel.titel}“ weiter (frühere Adresse). "
                            "Ein Administrator kann die Weiterleitung in der Verwaltung löschen.")
                else:
                    text = ("Diese Adresse gehörte zu einer gelöschten Seite. Ein Administrator kann sie "
                            "in der Verwaltung unter „Weiterleitungen“ freigeben.")
                raise ValidationError({"kurzadresse": text})

    def save(self, *args, **kwargs):
        self.inhalt = bereinige_html(self.inhalt)
        self.kurzadresse = self.kurzadresse or None
        alt = None
        if self.pk:
            alt = Seite.objects.filter(pk=self.pk).values_list("kurzadresse", flat=True).first()
        super().save(*args, **kwargs)
        if alt != self.kurzadresse:
            # frühere Kurzadresse leitet weiter; die eigene (wieder) benutzte wird frei
            if alt:
                Weiterleitung.objects.update_or_create(
                    pfad=alt, defaults={"seite_id": self.pk, "art": Weiterleitung.UMBENANNT})
        if self.kurzadresse:
            Weiterleitung.objects.filter(pfad=self.kurzadresse, seite_id=self.pk).delete()

    def get_absolute_url(self):
        if self.kurzadresse:
            return reverse("kurzadresse", args=[self.kurzadresse])
        return reverse("seite", args=[self.pk])

    @property
    def stufe_name(self):
        return self.stufe.name if self.stufe_id else OEFFENTLICH

    def vorschau(self, woerter=40):
        # Absätze, Listenpunkte usw. trennen, damit Wörter nicht zusammenkleben;
        # Listenpunkte mit Komma („Begrüßung, Bericht, Wahlen“)
        text = re.sub(r"</li>\s*(?=<li)", ", ", self.inhalt or "")
        text = re.sub(r"<(/(p|h[1-6]|li|td|th|blockquote)|br\s*/?)>", " ", text)
        return Truncator(" ".join(strip_tags(text).split())).words(woerter, truncate=" …")

    # Anhänge aufgeteilt: Bilder (Titelbild zuerst) und übrige Dateien.
    # Arbeiten mit .all(), damit prefetch_related("anhaenge") genutzt wird.
    # Sichtbar sind nur die Anhänge, die rechte.anhaenge_zuordnen() für die
    # angemeldete Person eingetragen hat; ohne Zuordnung nur die ohne Kreis.
    def sichtbare_anhaenge(self):
        zugeordnet = getattr(self, "_fv_anhaenge", None)
        if zugeordnet is not None:
            return zugeordnet
        return [a for a in self.anhaenge.all() if a.kreis_id is None]

    def bilder(self):
        bilder = [a for a in self.sichtbare_anhaenge() if a.ist_bild and not a.wird_eingebettet]
        return sorted(bilder, key=lambda a: (not a.titelbild, a.pk))

    def eingebettet(self):
        """Anhänge, die auf der Seite selbst erscheinen (HTML, PDF, Bild), in Reihenfolge."""
        return [a for a in self.sichtbare_anhaenge() if a.wird_eingebettet]

    def einbettung_arten(self):
        """Welche Skripte die Seite braucht: {"html", "pdf", "bild"} der eingebetteten Anhänge."""
        return {a.art_einbettung for a in self.eingebettet()}

    def titelbild(self):
        bilder = self.bilder()
        return bilder[0] if bilder else None

    def galerie(self):
        return self.bilder()[1:]

    def dateien(self):
        return [a for a in self.sichtbare_anhaenge() if not a.ist_bild and not a.wird_eingebettet]


def anhang_pfad(instance, filename):
    # Zufälliger Name verhindert Kollisionen und erratbare Pfade;
    # der ursprüngliche Name bleibt im Feld "dateiname" erhalten.
    if not instance.dateiname:
        instance.dateiname = Path(filename).name[:255]
    endung = Path(filename).suffix.lower()
    return f"anhaenge/{uuid4().hex}{endung}"


def pruefe_groesse(datei):
    if datei.size > settings.ANHANG_MAX_BYTES:
        mb = settings.ANHANG_MAX_BYTES // (1024 * 1024)
        raise ValidationError(f"Die Datei ist größer als {mb} MB.")


# HTML-Anhänge liefert die Anwendung nur im Sandkasten aus (siehe views._ausliefern)
HTML_ENDUNGEN = {"html", "htm"}


class Anhang(models.Model):
    seite = models.ForeignKey(Seite, on_delete=models.CASCADE, related_name="anhaenge")
    datei = models.FileField(
        storage=private_storage,
        upload_to=anhang_pfad,
        validators=[
            FileExtensionValidator(allowed_extensions=settings.ANHANG_ENDUNGEN),
            pruefe_groesse,
            pruefe_bild,
        ],
    )
    dateiname = models.CharField(max_length=255, editable=False)
    bezeichnung = models.CharField(max_length=200, blank=True)
    # Bilder: verkleinerte Fassungen, beim Hochladen erzeugt (ohne Metadaten)
    ist_bild = models.BooleanField(default=False, editable=False)
    titelbild = models.BooleanField(
        "Titelbild", default=False,
        help_text="Erscheint oben auf der Seite und als Vorschau auf der Startseite. "
                  "Ohne Auswahl ist es das erste Bild.",
    )
    kreis = models.ForeignKey(
        Kreis, verbose_name="Nur für Kreis", null=True, blank=True,
        on_delete=models.PROTECT, related_name="anhaenge", help_text=KREIS_HILFE,
    )
    einbetten = models.BooleanField(
        "Auf der Seite einbetten", default=False,
        help_text="HTML-Seiten, PDF und Bilder erscheinen direkt auf der Seite statt nur als Link. "
                  "Office-Dateien lassen sich nicht einbetten.",
    )
    bild = models.FileField(storage=private_storage, upload_to=anhang_pfad, blank=True, editable=False)
    vorschaubild = models.FileField(storage=private_storage, upload_to=anhang_pfad, blank=True,
                                    editable=False)
    hochgeladen = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords(verbose_name="Fassung")

    class Meta:
        verbose_name = "Anhang"
        verbose_name_plural = "Anhänge"
        ordering = ["pk"]

    def __str__(self):
        return self.bezeichnung or self.dateiname

    @property
    def endung(self):
        return Path(self.dateiname or (self.datei.name if self.datei else "")).suffix.lower().lstrip(".")

    @property
    def ist_html(self):
        return self.endung in HTML_ENDUNGEN

    @property
    def ist_pdf(self):
        return self.endung == "pdf"

    @property
    def einbettbar(self):
        return self.ist_bild or self.ist_html or self.ist_pdf

    @property
    def art_einbettung(self):
        """Wie der Anhang eingebettet wird: "html", "pdf", "bild" oder None."""
        if self.ist_html:
            return "html"
        if self.ist_pdf:
            return "pdf"
        if self.ist_bild:
            return "bild"
        return None

    @property
    def wird_eingebettet(self):
        return self.einbetten and self.einbettbar

    def anzeige_url(self):
        """Zum Öffnen im Browser (eigenes Fenster) statt zum Herunterladen."""
        if self.ist_pdf:
            return reverse("anhang", args=[self.pk]) + "?anzeigen=1"
        return reverse("anhang", args=[self.pk])

    def save(self, *args, **kwargs):
        # HTML-Seiten sind zum Ansehen gedacht: beim Hochladen gleich zum Einbetten vormerken
        if self._state.adding and self.ist_html:
            self.einbetten = True
        # Neu hochgeladenes Bild: ohne Metadaten neu schreiben und verkleinern
        if self.datei and not self.datei._committed and ist_bildname(self.datei.name):
            original = self.datei.name
            f = fassungen(self.datei.file, original)
            self.dateiname = Path(original).stem[:240] + Path(f["datei"].name).suffix
            self.datei = f["datei"]
            self.bild = f["bild"]
            self.vorschaubild = f["vorschau"]
            self.ist_bild = True
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("anhang", args=[self.pk])

    def bild_url(self):
        return reverse("anhang_variante", args=[self.pk, "bild"])

    def vorschau_url(self):
        return reverse("anhang_variante", args=[self.pk, "vorschau"])


@models.signals.post_delete.connect
def _anhang_datei_loeschen(sender, instance, **kwargs):
    """Beim Löschen eines Anhangs (auch über das Löschen der Seite) die Datei entfernen."""
    if sender is Anhang:
        for feld in (instance.datei, instance.bild, instance.vorschaubild):
            if feld:
                feld.delete(save=False)


class Profil(models.Model):
    """Zusätzliche Angaben zu einem Konto: Vereinsadresse (Postfach) und Zustellung.

    Die externe Adresse ist User.email. Sie ist immer vorhanden und wird für
    „Passwort vergessen“ und Einladungen verwendet. Die Vereinsadresse gibt es nur
    bei Konten mit Postfach auf dem Mailserver des Vereins; dessen Passwort ist das
    der Webseite (Dovecot liest die Sicht „dovecot_benutzer“).
    """

    class Zustellung(models.TextChoices):
        EXTERN = "extern", "an die externe Adresse"
        VEREIN = "verein", "an die Vereinsadresse"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="profil")
    vereins_email = models.EmailField(
        "Vereinsadresse (Postfach)", blank=True, null=True, unique=True,
        help_text="Nur bei Konten mit Postfach auf dem Mailserver des Vereins. "
                  "Anmelden geht auch mit dieser Adresse.",
    )
    zustellung = models.CharField(
        "Vereinsmails (z. B. Newsletter)", max_length=10,
        choices=Zustellung.choices, default=Zustellung.EXTERN,
        help_text="„Passwort vergessen“ und Einladungen gehen immer an die externe Adresse.",
    )

    # Postfach auf dem Mailserver (Verzeichnis nach der Nummer des Kontos, nicht nach der
    # Adresse). Bleibt bestehen, bis es nach der Löschfrist entfernt wurde.
    ablage = models.BooleanField(
        "Kopie in die Ablage", default=True,
        help_text="Jede ein- und ausgehende Mail dieses Postfachs zusätzlich in der Mail-Ablage "
                  "speichern (Rückfallebene für den Notfall, Gedächtnis des Vereins).",
    )
    hat_postfach = models.BooleanField(default=False, editable=False)
    postfach_gesperrt_seit = models.DateTimeField(null=True, blank=True, editable=False)
    vorwarnung_am = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Profil"
        verbose_name_plural = "Profile"

    def __str__(self):
        return f"Profil von {self.user}"

    def save(self, *args, **kwargs):
        self.vereins_email = (self.vereins_email or "").strip().lower() or None
        if not self.vereins_email:
            self.zustellung = self.Zustellung.EXTERN
        else:
            self.hat_postfach = True
        super().save(*args, **kwargs)


def profil_von(user) -> "Profil":
    profil, _ = Profil.objects.get_or_create(user=user)
    return profil


def zustelladresse(user) -> str:
    """Adresse für Vereinsmails (Newsletter): nach Wahl der Person."""
    profil = getattr(user, "profil", None)
    if profil and profil.vereins_email and profil.zustellung == Profil.Zustellung.VEREIN:
        return profil.vereins_email
    return user.email


@models.signals.post_delete.connect
def _stufe_gruppe_loeschen(sender, instance, **kwargs):
    """Wird eine Stufe gelöscht, verschwindet auch ihre Gruppe (und damit die Zuordnungen)."""
    if sender is Stufe and instance.gruppe_id:
        Group.objects.filter(pk=instance.gruppe_id).delete()


class Versand(models.Model):
    """Ein Newsletter: eine Seite, verschickt an ausgewählte Stufen."""

    class Modus(models.TextChoices):
        VOLLTEXT = "volltext", "Seite in der E-Mail"
        LINK = "link", "Nur Vorschau und Link"

    class Status(models.TextChoices):
        LAEUFT = "laeuft", "läuft"
        FERTIG = "fertig", "abgeschlossen"
        ABGEBROCHEN = "abgebrochen", "abgebrochen"

    seite = models.ForeignKey(Seite, on_delete=models.SET_NULL, null=True, related_name="versaende")
    titel = models.CharField(max_length=200)   # bleibt, auch wenn die Seite gelöscht wird
    absender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                 related_name="+")
    modus = models.CharField(max_length=10, choices=Modus.choices, default=Modus.LINK)
    ankuendigung = models.TextField("Ankündigung", blank=True)
    mit_anhaengen = models.BooleanField("Anhänge mitsenden", default=False)
    stufen = models.ManyToManyField(Stufe, blank=True, related_name="+")
    kreise = models.ManyToManyField(Kreis, blank=True, related_name="+")
    ohne_stufe = models.BooleanField("Konten ohne Stufe", default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.LAEUFT)
    erstellt = models.DateTimeField(auto_now_add=True)
    weiter_ab = models.DateTimeField(null=True, blank=True)   # Pause nach der Probe / Abstand
    beendet = models.DateTimeField(null=True, blank=True)
    abgebrochen_von = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "Newsletter-Versand"
        verbose_name_plural = "Newsletter-Versände"
        ordering = ["-erstellt"]

    def __str__(self):
        return f"{self.titel} ({self.erstellt:%d.%m.%Y %H:%M})"

    def get_absolute_url(self):
        return reverse("newsletter_status", args=[self.pk])

    def zaehlung(self):
        z = dict(self.empfaenge.values_list("status").annotate(n=models.Count("pk")))
        return {s: z.get(s, 0) for s in Empfang.Status.values}

    def in_pause(self, jetzt=None):
        """Probe ist verschickt, die Pause läuft noch, an andere ging noch nichts."""
        jetzt = jetzt or timezone.now()
        return (self.status == self.Status.LAEUFT and self.weiter_ab is not None
                and self.weiter_ab > jetzt
                and self.empfaenge.filter(reihenfolge=0, zeit__isnull=False).exists()
                and not self.empfaenge.filter(reihenfolge__gt=0, zeit__isnull=False).exists())


class Empfang(models.Model):
    """Ein Empfänger eines Versands (Reihenfolge 0 = Probe an die versendende Person)."""

    class Status(models.TextChoices):
        OFFEN = "offen", "wartet"
        GESENDET = "gesendet", "gesendet"
        FEHLER = "fehler", "Fehler"
        OHNE_ADRESSE = "ohne", "keine E-Mail-Adresse"
        NICHT_GESENDET = "nicht", "nicht gesendet (abgebrochen)"

    versand = models.ForeignKey(Versand, on_delete=models.CASCADE, related_name="empfaenge")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                             related_name="+")
    name = models.CharField(max_length=200)
    adresse = models.EmailField(blank=True)
    stufe = models.CharField(max_length=60, blank=True)
    reihenfolge = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OFFEN)
    fehler = models.TextField(blank=True)
    zeit = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Empfänger"
        verbose_name_plural = "Empfänger"
        ordering = ["reihenfolge", "pk"]

    def __str__(self):
        return f"{self.name} <{self.adresse}>"


# ---------------------------------------------------------------- Mail

class Verteiler(models.Model):
    """Funktionsadresse (z. B. vorstand@): verteilt an Personen, kein eigenes Postfach."""

    adresse = models.EmailField(unique=True)
    beschreibung = models.CharField(max_length=200, blank=True)
    stufen = models.ManyToManyField(
        Stufe, blank=True, related_name="verteiler", verbose_name="Empfänger: Stufen",
        help_text="Alle aktiven Personen dieser Stufen (genau dieser, nicht der höheren).",
    )
    personen = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="verteiler",
        verbose_name="Empfänger: Personen",
    )
    kreise = models.ManyToManyField(
        Kreis, blank=True, related_name="verteiler", verbose_name="Empfänger: Kreise",
        help_text="Alle aktiven Personen dieser Kreise, z. B. die Mitfahrenden eines Ausflugs.",
    )
    weitere_adressen = models.TextField(
        "Weitere Empfänger", blank=True,
        help_text="Zusätzliche Adressen ohne Konto, eine je Zeile – z. B. die Betreuung des "
                  "Servers für postmaster@ und abuse@.",
    )
    offen = models.BooleanField(
        "Alle dürfen schreiben", default=True,
        help_text="Aus: Nur angemeldete Vereinspostfächer dürfen an diesen Verteiler senden.",
    )
    aktiv = models.BooleanField(default=True)
    archiv = models.BooleanField(
        "Archiv", default=False,
        help_text="Jede Mail an den Verteiler und jede Mail, die im Namen des Verteilers verschickt "
                  "wird, zusätzlich im Ordner „Archiv“ ablegen. Lesen dürfen ihn alle, die gerade "
                  "Empfänger sind und ein Postfach haben – ein neuer Vorstand sieht ihn sofort. "
                  "Das Archiv ist im Mailprogramm nur lesbar.",
    )
    archiv_tage = models.PositiveIntegerField(
        "Aufbewahrung (Tage)", null=True, blank=True,
        help_text="Leer = unbegrenzt. Ältere Mails löscht der Mailserver automatisch.",
    )

    class Meta:
        verbose_name = "Verteiler"
        verbose_name_plural = "Verteiler"
        ordering = ["adresse"]

    def __str__(self):
        return self.adresse

    def save(self, *args, **kwargs):
        self.adresse = self.adresse.strip().lower()
        super().save(*args, **kwargs)

    def weitere(self):
        return [a.strip().lower() for a in self.weitere_adressen.split() if a.strip()]


class Ablage(models.Model):
    """Mail-Ablage: Kopie aller Mails der Postfächer mit „Kopie in die Ablage“.

    Rückfallebene für den Notfall und Gedächtnis des Vereins. Der Mailserver legt die Kopien
    im Archiv (Ordner „ablage“) ab; lesen darf ihn standardmäßig niemand.
    """

    aktiv = models.BooleanField(
        "Ablage führen", default=True,
        help_text="Aus: Es werden keine neuen Kopien mehr abgelegt (vorhandene bleiben).",
    )
    tage = models.PositiveIntegerField(
        "Aufbewahrung (Tage)", null=True, blank=True,
        help_text="Leer = unbegrenzt. Ältere Mails löscht der Mailserver automatisch.",
    )
    leser = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="ablage_leser",
        verbose_name="Lesen dürfen",
        help_text="Standard: niemand. Nur im Notfall freigeben – wer hier steht und ein Postfach "
                  "hat, sieht die Ablage im Mailprogramm (nur lesen). Danach wieder entfernen.",
    )

    class Meta:
        verbose_name = "Mail-Ablage"
        verbose_name_plural = "Mail-Ablage"

    def __str__(self):
        return "Mail-Ablage"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def aktuell(cls) -> "Ablage":
        return cls.objects.get_or_create(pk=1)[0]


class Alias(models.Model):
    """Zusätzliche Adresse, die im Postfach einer Person ankommt."""

    class Art(models.TextChoices):
        HAND = "hand", "von Hand"
        AUTOMATISCH = "auto", "frühere Vereinsadresse"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="aliase", verbose_name="Person")
    adresse = models.EmailField(unique=True)
    art = models.CharField(max_length=4, choices=Art.choices, default=Art.HAND, editable=False)
    angelegt = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Alias-Adresse"
        verbose_name_plural = "Alias-Adressen"
        ordering = ["adresse"]

    def __str__(self):
        return self.adresse

    def save(self, *args, **kwargs):
        self.adresse = self.adresse.strip().lower()
        super().save(*args, **kwargs)


class AdressSperre(models.Model):
    """Frei gewordene Adresse: erst nach der Sperrfrist neu vergeben.

    Mails an sie werden bis dahin mit Hinweis abgelehnt. Dieselbe Person darf ihre
    frühere Adresse wieder erhalten.
    """

    adresse = models.EmailField(unique=True)
    frei_ab = models.DateField("Frei ab")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                             blank=True, related_name="+", verbose_name="Zuletzt bei")
    grund = models.CharField(max_length=200, blank=True)
    angelegt = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Gesperrte Adresse"
        verbose_name_plural = "Gesperrte Adressen"
        ordering = ["adresse"]

    def __str__(self):
        return self.adresse


class Abwesenheit(models.Model):
    """Abwesenheitsnotiz einer Person (wird als Sieve-Regel an den Mailserver gegeben)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="abwesenheit")
    aktiv = models.BooleanField("Abwesenheitsnotiz einschalten", default=False)
    von = models.DateField("Von", null=True, blank=True)
    bis = models.DateField("Bis", null=True, blank=True)
    betreff = models.CharField(max_length=150, default="Abwesend")
    text = models.TextField(blank=True)
    geaendert = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Abwesenheitsnotiz"
        verbose_name_plural = "Abwesenheitsnotizen"

    def __str__(self):
        return f"Abwesenheit von {self.user}"

    def gilt_am(self, tag) -> bool:
        return (self.aktiv and (self.von is None or self.von <= tag)
                and (self.bis is None or tag <= self.bis))


class Belegung(models.Model):
    """Belegter Speicher eines Postfachs (vom Server regelmäßig eingelesen)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="belegung")
    bytes = models.BigIntegerField(default=0)
    grenze_bytes = models.BigIntegerField(null=True, blank=True)
    nachrichten = models.IntegerField(default=0)
    stand = models.DateTimeField()

    class Meta:
        verbose_name = "Belegung"
        verbose_name_plural = "Belegungen"

    @property
    def prozent(self):
        if not self.grenze_bytes:
            return None
        return min(100, round(100 * self.bytes / self.grenze_bytes))


class PlusAdresse(models.Model):
    """Plus-Adresse (name+zusatz@…), an die schon Mail kam. Die Person kann sie sperren."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="plusadressen")
    adresse = models.EmailField(unique=True)
    erste = models.DateTimeField("Erste Mail")
    letzte = models.DateTimeField("Letzte Mail")
    anzahl = models.PositiveIntegerField(default=0)
    gesperrt = models.BooleanField(default=False)
    gesperrt_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Plus-Adresse"
        verbose_name_plural = "Plus-Adressen"
        ordering = ["adresse"]

    def __str__(self):
        return self.adresse

    @property
    def zusatz(self):
        lokal = self.adresse.split("@")[0]
        return lokal.split("+", 1)[1] if "+" in lokal else ""


class Weiterleitung(models.Model):
    """Alte Adresse → Seite: frühere Kurzadressen und Adressen der früheren Webseite.

    Die Seite wird nur über ihre Nummer verknüpft (ohne Fremdschlüssel in der
    Datenbank): Wird sie gelöscht, antwortet die Adresse mit 410 („gibt es nicht
    mehr“); wird sie wiederhergestellt, leitet die Adresse wieder weiter.
    """

    UMBENANNT, ALT, GELOESCHT = "umbenannt", "alt", "geloescht"
    ARTEN = [
        (UMBENANNT, "frühere Kurzadresse"),
        (ALT, "Adresse der früheren Webseite"),
        (GELOESCHT, "Kurzadresse einer gelöschten Seite"),
    ]

    pfad = models.CharField(
        "Alte Adresse", max_length=255, unique=True,
        error_messages={"unique": "Für diese Adresse gibt es schon eine Weiterleitung."},
        help_text="Ohne Domain und ohne führenden Schrägstrich, z. B. „node/12“ oder „verein/vorstand“.",
    )
    seite = models.ForeignKey(
        Seite, verbose_name="Ziel", null=True, blank=True, related_name="+",
        on_delete=models.DO_NOTHING, db_constraint=False,
        help_text="Leer: die Adresse antwortet mit „gibt es nicht mehr“ (410).",
    )
    art = models.CharField("Art", max_length=20, choices=ARTEN, default=ALT)
    aufrufe = models.PositiveIntegerField("Aufrufe", default=0, editable=False)
    zuletzt = models.DateTimeField("Zuletzt aufgerufen", null=True, blank=True, editable=False)
    erstellt = models.DateTimeField("Angelegt", auto_now_add=True)

    class Meta:
        verbose_name = "Weiterleitung"
        verbose_name_plural = "Weiterleitungen"
        ordering = ["pfad"]

    def __str__(self):
        return f"/{self.pfad}"

    def ziel(self):
        """Die Zielseite oder None (keine angegeben oder gelöscht)."""
        if not self.seite_id:
            return None
        return Seite.objects.select_related("kreis").filter(pk=self.seite_id).first()

    def clean(self):
        super().clean()
        self.pfad = normalisiere(self.pfad)
        pruefe_pfad(self.pfad)
        s = Seite.objects.filter(kurzadresse=self.pfad).first()
        if s:
            raise ValidationError({"pfad": f"„/{self.pfad}“ ist die Kurzadresse der Seite „{s.titel}“."})


class Menuepunkt(models.Model):
    """Eintrag im Menü der Kopfzeile (mit einer Unterebene) oder der Fußzeile.

    Ziel ist eine Seite (Link über ihre Kurzadresse) oder eine Adresse; ein Punkt
    der Kopfzeile ohne Ziel ist ein reines Obermenü, das nur aufklappt. Sichtbar ist
    ein Punkt nur für Personen, die die Seite lesen dürfen bzw. die Stufe haben.
    Seiten im Menü lassen sich nicht löschen (erst den Menüpunkt entfernen).
    """

    KOPF, RECHTS, LINKS, FUSS = "kopf", "rechts", "links", "fuss"
    ORTE = [(KOPF, "Kopfzeile"), (RECHTS, "Kopfzeile rechts"), (LINKS, "Seitenleiste"),
            (FUSS, "Fußzeile")]
    MIT_UNTERPUNKTEN = (KOPF, LINKS)

    ort = models.CharField(
        "Menü", max_length=10, choices=ORTE, default=KOPF,
        help_text="Kopfzeile: Hauptmenü unter dem Namen. Kopfzeile rechts: kleine Links neben "
                  "„Anmelden“. Seitenleiste: Menü links neben dem Inhalt (Obermenüs ohne Ziel "
                  "werden dort zu Kästen mit Überschrift). Fußzeile: Links neben Impressum. "
                  "Unterpunkte übernehmen den Ort ihres Obermenüs.",
    )
    beschriftung = models.CharField("Beschriftung", max_length=40)
    seite = models.ForeignKey(
        Seite, verbose_name="Seite", null=True, blank=True, on_delete=models.PROTECT,
        related_name="menuepunkte",
        help_text="Ziel ist eine Seite der Webseite – sichtbar nur für Personen, die die Seite lesen dürfen.",
    )
    adresse = models.CharField(
        "Adresse", max_length=300, blank=True,
        help_text="Oder ein anderes Ziel: „/“ (Startseite), „/newsletter/“ oder „https://…“.",
    )
    obermenue = models.ForeignKey(
        "self", verbose_name="Obermenü", null=True, blank=True, on_delete=models.PROTECT,
        related_name="unterpunkte", limit_choices_to={"obermenue__isnull": True, "ort__in": MIT_UNTERPUNKTEN},
        help_text="Nur Kopfzeile und Seitenleiste: leer für die oberste Ebene, sonst Unterpunkt dieses Eintrags.",
    )
    reihenfolge = models.PositiveSmallIntegerField(
        "Reihenfolge", default=10, help_text="Kleinere Zahlen stehen weiter vorn.")
    stufe = models.ForeignKey(
        Stufe, verbose_name="Sichtbar ab", null=True, blank=True, on_delete=models.PROTECT,
        related_name="+", help_text="Nur für Adressen: erst ab dieser Stufe sichtbar (leer: für alle). "
                                     "Bei Seiten ergibt sich das aus der Seite.",
    )
    neues_fenster = models.BooleanField("In neuem Fenster öffnen", default=False)
    aktiv = models.BooleanField("Aktiv", default=True, help_text="Ausblenden, ohne zu löschen.")

    history = HistoricalRecords(verbose_name="Fassung")

    class Meta:
        verbose_name = "Menüpunkt"
        verbose_name_plural = "Menü"
        ordering = ["ort", "reihenfolge", "pk"]

    def __str__(self):
        if self.obermenue_id:
            return f"{self.obermenue.beschriftung} › {self.beschriftung}"
        return self.beschriftung

    @property
    def ziel(self):
        """Link oder None (reines Obermenü)."""
        if self.seite_id:
            return self.seite.get_absolute_url()
        return self.adresse or None

    @property
    def extern(self):
        return self.adresse.startswith(("http://", "https://"))

    def clean(self):
        super().clean()
        fehler = {}
        self.adresse = (self.adresse or "").strip()
        if self.seite_id and self.adresse:
            fehler["adresse"] = "Bitte entweder eine Seite oder eine Adresse angeben, nicht beides."
        elif self.adresse and not (
            (self.adresse.startswith("/") and not self.adresse.startswith("//"))
            or re.match(r"^https?://[^\s/]+\.[^\s]+$", self.adresse)
        ):
            fehler["adresse"] = "Erlaubt sind Adressen dieser Webseite („/…“) und Webadressen („https://…“)."
        if self.stufe_id and self.seite_id:
            fehler["stufe"] = "Bei einer Seite ergibt sich die Sichtbarkeit aus der Seite – bitte leer lassen."
        ohne_ziel = not self.seite_id and not self.adresse
        if self.obermenue_id and self.obermenue.ort in self.MIT_UNTERPUNKTEN:
            self.ort = self.obermenue.ort          # Unterpunkte stehen beim Obermenü
        if self.ort not in self.MIT_UNTERPUNKTEN:
            name = self.get_ort_display()
            if self.obermenue_id:
                fehler["obermenue"] = f"Im Menü „{name}“ gibt es keine Unterpunkte."
            if ohne_ziel:
                fehler["seite"] = f"Im Menü „{name}“ braucht jeder Punkt eine Seite oder eine Adresse."
        if self.obermenue_id:
            if self.pk and self.obermenue_id == self.pk:
                fehler["obermenue"] = "Ein Menüpunkt kann nicht sein eigenes Obermenü sein."
            elif self.obermenue.obermenue_id:
                fehler["obermenue"] = "Es gibt nur eine Unterebene – bitte einen Eintrag der obersten Ebene wählen."
            elif self.obermenue.ort not in self.MIT_UNTERPUNKTEN:
                fehler["obermenue"] = "Unterpunkte gibt es nur in der Kopfzeile und in der Seitenleiste."
            elif ohne_ziel:
                fehler["seite"] = "Ein Unterpunkt braucht eine Seite oder eine Adresse."
        if self.pk and (self.obermenue_id or self.ort not in self.MIT_UNTERPUNKTEN) \
                and Menuepunkt.objects.filter(obermenue_id=self.pk).exists():
            fehler["obermenue"] = ("Dieser Eintrag hat selbst Unterpunkte und muss in der obersten Ebene "
                                   "der Kopfzeile oder der Seitenleiste bleiben.")
        if fehler:
            raise ValidationError(fehler)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # wechselt ein Obermenü zwischen Kopfzeile und Seitenleiste, ziehen die Unterpunkte mit
        if self.ort in self.MIT_UNTERPUNKTEN:
            Menuepunkt.objects.filter(obermenue_id=self.pk).exclude(ort=self.ort).update(ort=self.ort)


class Formular(models.Model):
    """Formular, dessen Aufbau ein Administrator als JSON festlegt (FV-3, seiten/formulare.py).

    Es erscheint unter einer oder mehreren Seiten; die Antworten bekommen einen persönlichen
    Link zum Ansehen und Ändern und werden nach der Löschfrist ohne Änderung gelöscht.
    """

    name = models.CharField("Name", max_length=100, unique=True,
                            help_text="Für die Verwaltung und den Betreff der Benachrichtigung.")
    einleitung = models.TextField("Einleitung", blank=True, help_text="Optional: Text über dem Formular.")
    aufbau = models.JSONField(
        "Aufbau", default=dict,
        help_text="Abschnitte und Felder als JSON – Aufbau und Beispiele im Betriebshandbuch "
                  "(Abschnitt „Formulare“).",
    )
    empfaenger = models.TextField(
        "Empfänger", blank=True,
        help_text="E-Mail-Adressen für die Benachrichtigung, je Zeile oder durch Komma getrennt.",
    )
    verteiler = models.ForeignKey(
        "Verteiler", verbose_name="Verteiler", null=True, blank=True, on_delete=models.PROTECT,
        related_name="+", help_text="Zusätzlich oder statt der Adressen: an diesen Verteiler.",
    )
    loeschfrist_tage = models.PositiveIntegerField(
        "Löschfrist (Tage)", default=90, validators=[MinValueValidator(1)],
        help_text="Antworten werden so viele Tage nach der letzten Änderung gelöscht – samt Verlauf.",
    )
    aktiv = models.BooleanField("Aktiv", default=True,
                                help_text="Inaktive Formulare erscheinen auf keiner Seite.")

    history = HistoricalRecords(verbose_name="Fassung")

    class Meta:
        verbose_name = "Formular"
        verbose_name_plural = "Formulare"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def empfaenger_liste(self):
        adressen = [a.strip() for a in re.split(r"[,;\s]+", self.empfaenger or "") if a.strip()]
        if self.verteiler_id:
            adressen.append(self.verteiler.adresse)
        return list(dict.fromkeys(adressen))

    def clean(self):
        super().clean()
        from django.core.validators import validate_email

        from .formulare import pruefe_aufbau
        fehler = {}
        try:
            pruefe_aufbau(self.aufbau)
        except ValidationError as e:
            fehler["aufbau"] = e.messages
        for a in [a.strip() for a in re.split(r"[,;\s]+", self.empfaenger or "") if a.strip()]:
            try:
                validate_email(a)
            except ValidationError:
                fehler["empfaenger"] = f"„{a}“ ist keine gültige E-Mail-Adresse."
        if fehler:
            raise ValidationError(fehler)


def _neuer_schluessel():
    import secrets
    return secrets.token_urlsafe(32)


class Antwort(models.Model):
    """Eine ausgefüllte Formularantwort. Der Aufbau wird mitgespeichert, damit sie lesbar
    bleibt, wenn sich das Formular ändert. Keine IP-Adresse."""

    formular = models.ForeignKey(Formular, verbose_name="Formular", on_delete=models.PROTECT,
                                 related_name="antworten")
    nummer = models.CharField("Vorgangsnummer", max_length=20, unique=True, editable=False)
    schluessel = models.CharField(max_length=64, unique=True, default=_neuer_schluessel, editable=False)
    seite = models.ForeignKey(Seite, verbose_name="Gesendet von Seite", null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+", editable=False)
    person = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Angemeldet als", null=True,
                               blank=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    aufbau = models.JSONField("Aufbau beim Absenden", default=dict, editable=False)
    werte = models.JSONField("Angaben", default=dict)
    abgeschlossen = models.BooleanField(
        "Abgeschlossen", default=False,
        help_text="Abgeschlossen: Der persönliche Link zeigt die Angaben nur noch an.",
    )
    benachrichtigt = models.BooleanField(
        "Benachrichtigt", default=False, editable=False,
        help_text="Ob die letzte Benachrichtigung per E-Mail verschickt wurde.",
    )
    angelegt = models.DateTimeField("Angelegt", auto_now_add=True)
    geaendert = models.DateTimeField("Zuletzt geändert", auto_now=True)

    history = HistoricalRecords(verbose_name="Fassung", excluded_fields=["schluessel"])

    class Meta:
        verbose_name = "Antwort"
        verbose_name_plural = "Antworten"
        ordering = ["-angelegt"]

    def __str__(self):
        return f"{self.nummer} – {self.formular}"

    def save(self, *args, **kwargs):
        neu = self.pk is None
        if neu and not self.nummer:
            self.nummer = f"tmp-{_neuer_schluessel()[:12]}"
        super().save(*args, **kwargs)
        if neu and self.nummer.startswith("tmp-"):
            from django.utils import timezone
            self.nummer = f"{timezone.localdate().year}-{self.pk:04d}"
            Antwort.objects.filter(pk=self.pk).update(nummer=self.nummer)
            self.history.filter(id=self.pk).update(nummer=self.nummer)

    def get_absolute_url(self):
        return reverse("formular_antwort", args=[self.schluessel])

    def neuer_schluessel(self):
        """Neuer persönlicher Link; der alte wird ungültig."""
        self.schluessel = _neuer_schluessel()
        Antwort.objects.filter(pk=self.pk).update(schluessel=self.schluessel)

    def clean(self):
        super().clean()
        from .formulare import feld_namen
        if not isinstance(self.werte, dict):
            raise ValidationError({"werte": "Die Angaben müssen ein JSON-Objekt sein."})
        unbekannt = set(self.werte) - set(feld_namen(self.aufbau))
        if unbekannt:
            raise ValidationError({"werte": f"Unbekannte Felder: {', '.join(sorted(unbekannt))}."})

    def loeschen_mit_verlauf(self):
        """Antwort samt allen gespeicherten Fassungen löschen (Löschfrist, Datenschutz)."""
        pk = self.pk
        self.delete()
        Antwort.history.filter(id=pk).delete()


@models.signals.pre_delete.connect
def _kurzadresse_vormerken(sender, instance, **kwargs):
    """Kurzadresse einer gelöschten Seite bleibt belegt (410), damit alte Links
    nicht später auf eine fremde Seite zeigen."""
    if sender is Seite and instance.kurzadresse:
        Weiterleitung.objects.update_or_create(
            pfad=instance.kurzadresse, defaults={"seite_id": instance.pk, "art": Weiterleitung.GELOESCHT})
