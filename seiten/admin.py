"""Django-Verwaltung: Benutzer pflegen und einladen, Seiten (zusätzlich zur
eigenen Bearbeitungsoberfläche).

Zugang haben nur Benutzer der Gruppe Vorstand (und Administratoren). Die
Anmeldung läuft immer über die normale Anmeldeseite, damit die
Zwei-Faktor-Anmeldung nicht umgangen werden kann.
"""

import json

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from simple_history.admin import SimpleHistoryAdmin

from . import rechte
from .konto import mails_werden_verschickt, sende_einladung
from . import mail
from .forms import KurzadresseFeld, nur_aktive_formulare
from .models import (Ablage, AdressSperre, Alias, Anhang, Antwort, Formular, Kreis, Menuepunkt, Profil, Seite,
                     Stufe, Verteiler, Webseite, Weiterleitung)

User = get_user_model()


class NurVorstand:
    """Bearbeitungsrechte ausschließlich nach der zentralen Rechteprüfung."""

    def _erlaubt(self, request):
        return rechte.darf_bearbeiten(request.user)

    def has_module_permission(self, request):
        return self._erlaubt(request)

    def has_view_permission(self, request, obj=None):
        return self._erlaubt(request)

    def has_add_permission(self, request, *args):
        return self._erlaubt(request)

    def has_change_permission(self, request, obj=None):
        return self._erlaubt(request)

    def has_delete_permission(self, request, obj=None):
        return self._erlaubt(request)


class AnhangInline(NurVorstand, admin.TabularInline):
    model = Anhang
    extra = 1
    fields = ("datei", "bezeichnung", "titelbild", "kreis", "einbetten", "dateiname")
    readonly_fields = ("dateiname",)


class SeiteAdminForm(KurzadresseFeld, forms.ModelForm):
    class Meta:
        model = Seite
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "formular" in self.fields:
            nur_aktive_formulare(self.fields["formular"], self.instance)


@admin.register(Seite)
class SeiteAdmin(NurVorstand, SimpleHistoryAdmin):
    form = SeiteAdminForm
    list_display = ("titel", "datum", "angeheftet", "stufe", "kreis", "kurzadresse", "geaendert")
    list_filter = ("angeheftet", "stufe", "kreis")
    search_fields = ("titel", "inhalt", "kurzadresse")
    date_hierarchy = "datum"
    inlines = [AnhangInline]


@admin.register(Menuepunkt)
class MenuepunktAdmin(NurVorstand, SimpleHistoryAdmin):
    """Menü der Kopf- und Fußzeile (FV-2). Liste als Baum: Unterpunkte eingerückt
    unter ihrem Obermenü; Reihenfolge und „Aktiv“ direkt in der Liste änderbar."""

    list_display = ("baum", "ort", "ziel_anzeige", "sichtbar", "reihenfolge", "aktiv")
    list_display_links = ("baum",)
    list_editable = ("reihenfolge", "aktiv")
    list_filter = ("ort", "aktiv")
    search_fields = ("beschriftung", "adresse", "seite__titel")
    autocomplete_fields = ("seite",)
    fieldsets = (
        (None, {"fields": ("ort", "beschriftung", "obermenue", "reihenfolge", "aktiv")}),
        ("Ziel", {"fields": ("seite", "adresse", "neues_fenster", "stufe"),
                  "description": "Eine Seite <em>oder</em> eine Adresse. Ein Punkt der Kopfzeile ohne "
                                 "Ziel ist ein Obermenü, das nur seine Unterpunkte aufklappt."}),
    )

    def get_queryset(self, request):
        from django.db.models import F
        from django.db.models.functions import Coalesce

        return (super().get_queryset(request)
                .select_related("seite__stufe", "seite__kreis", "obermenue", "stufe")
                .order_by("ort", Coalesce("obermenue__reihenfolge", "reihenfolge"),
                          Coalesce("obermenue_id", "id"), F("obermenue_id").asc(nulls_first=True),
                          "reihenfolge", "id"))

    @admin.display(description="Menüpunkt")
    def baum(self, obj):
        if obj.obermenue_id:
            return format_html("<span style=\"padding-left:1.6em\">↳ {}</span>", obj.beschriftung)
        return format_html("<strong>{}</strong>", obj.beschriftung)

    @admin.display(description="Ziel")
    def ziel_anzeige(self, obj):
        if obj.seite_id:
            return format_html('Seite: <a href="{}">{}</a>', obj.seite.get_absolute_url(), obj.seite.titel)
        return obj.adresse or "– (Obermenü)"

    @admin.display(description="Sichtbar für")
    def sichtbar(self, obj):
        if obj.seite_id:
            text = obj.seite.stufe.name if obj.seite.stufe_id else "alle"
            if obj.seite.kreis_id:
                text += f", nur Kreis {obj.seite.kreis}"
            return text
        return f"ab {obj.stufe.name}" if obj.stufe_id else "alle"


class NurMitMailserver:
    """Mail-Verwaltung (Verteiler, Ablage, Adresssperren) nur, wenn die Webseite einen eigenen
    Mailserver hat – sonst nicht in der Verwaltung und nicht aufrufbar."""

    def has_module_permission(self, request):
        return mail.mail_aktiv() and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return mail.mail_aktiv() and super().has_view_permission(request, obj)

    def has_add_permission(self, request, *args):
        return mail.mail_aktiv() and super().has_add_permission(request, *args)

    def has_change_permission(self, request, obj=None):
        return mail.mail_aktiv() and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return mail.mail_aktiv() and super().has_delete_permission(request, obj)


class NurAdministrator:
    def _admin(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_module_permission(self, request):
        return self._admin(request)

    def has_view_permission(self, request, obj=None):
        return self._admin(request)

    def has_add_permission(self, request, *args):
        return self._admin(request)

    def has_change_permission(self, request, obj=None):
        return self._admin(request)

    def has_delete_permission(self, request, obj=None):
        return self._admin(request)


@admin.register(Ablage)
class AblageAdmin(NurMitMailserver, NurAdministrator, admin.ModelAdmin):
    """Mail-Ablage: genau ein Eintrag, nur für Administratoren (Freigabe zum Lesen!)."""

    fields = ("aktiv", "tage", "leser")
    filter_horizontal = ("leser",)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "leser":
            kwargs["queryset"] = User.objects.filter(is_active=True, profil__vereins_email__isnull=False)
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def has_add_permission(self, request, *args):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        from django.shortcuts import redirect
        if not self._admin(request) or not mail.mail_aktiv():
            raise PermissionDenied
        return redirect("admin:seiten_ablage_change", Ablage.aktuell().pk)


@admin.register(Weiterleitung)
class WeiterleitungAdmin(NurAdministrator, admin.ModelAdmin):
    """Alte Adressen → Seiten. Löschen gibt eine Adresse frei (z. B. die
    Kurzadresse einer gelöschten Seite)."""

    list_display = ("adresse", "ziel_anzeige", "art", "aufrufe", "zuletzt", "erstellt")
    list_filter = ("art",)
    search_fields = ("pfad",)
    raw_id_fields = ("seite",)
    readonly_fields = ("aufrufe", "zuletzt", "erstellt")
    fields = ("pfad", "seite", "art", "aufrufe", "zuletzt", "erstellt")

    @admin.display(description="Alte Adresse", ordering="pfad")
    def adresse(self, obj):
        return f"/{obj.pfad}"

    @admin.display(description="Ziel")
    def ziel_anzeige(self, obj):
        ziel = obj.ziel()
        if ziel:
            return format_html('<a href="{}">{}</a>', ziel.get_absolute_url(), ziel.titel)
        if obj.seite_id:
            return f"gelöschte Seite Nr. {obj.seite_id} (410)"
        return "– (410)"


# ------------------------------------------------------------------ Benutzer

class EindeutigeEmail:
    """Jede E-Mail-Adresse nur einmal (Anmeldung auch mit der Adresse möglich)."""

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        andere = User.objects.filter(email__iexact=email)
        vereinsadressen = Profil.objects.filter(vereins_email__iexact=email)
        if self.instance.pk:
            andere = andere.exclude(pk=self.instance.pk)
        if email and (andere.exists() or vereinsadressen.exists()):
            raise forms.ValidationError("Diese E-Mail-Adresse gehört bereits zu einem anderen Konto.")
        mail.extern_pruefen(email)
        return email


class ProfilForm(forms.ModelForm):
    class Meta:
        model = Profil
        fields = ["vereins_email", "zustellung", "ablage"]

    def clean_vereins_email(self):
        adresse = (self.cleaned_data.get("vereins_email") or "").strip().lower() or None
        if adresse and User.objects.filter(email__iexact=adresse).exists():
            raise forms.ValidationError(
                "Diese Adresse ist bereits als externe Adresse eingetragen. Die Vereinsadresse "
                "muss sich von allen externen Adressen unterscheiden.")
        if adresse:
            user = self.instance.user if self.instance.user_id else None
            mail.adresse_pruefen(adresse, user=user, vereinsadresse=True)
        return adresse


class ProfilInline(admin.StackedInline):
    model = Profil
    form = ProfilForm
    can_delete = False
    max_num = 1
    verbose_name = "Postfach und Vereinsmails"
    verbose_name_plural = "Postfach und Vereinsmails"
    fields = ("vereins_email", "zustellung", "ablage", "postfach_hinweis")
    readonly_fields = ("postfach_hinweis",)

    @admin.display(description="Postfach")
    def postfach_hinweis(self, obj):
        if obj is None or not obj.pk or not obj.hat_postfach:
            return "–"
        if obj.postfach_gesperrt_seit:
            return format_html("gesperrt seit {} – wird am {} gelöscht. Konto aktivieren und "
                               "Vereinsadresse eintragen, um es zu behalten.",
                               obj.postfach_gesperrt_seit.strftime("%d.%m.%Y"),
                               mail.loeschdatum(obj).strftime("%d.%m.%Y"))
        return "vorhanden. Ändern Sie die Vereinsadresse, wird die bisherige automatisch zum Alias."

    def has_view_permission(self, request, obj=None):
        return rechte.darf_bearbeiten(request.user)

    has_add_permission = has_change_permission = has_view_permission


class AliasForm(forms.ModelForm):
    class Meta:
        model = Alias
        fields = ["adresse"]

    def clean_adresse(self):
        user = self.instance.user if self.instance.user_id else None
        return mail.adresse_pruefen(self.cleaned_data.get("adresse"), user=user, alias=self.instance)


class AliasInline(NurVorstand, admin.TabularInline):
    model = Alias
    form = AliasForm
    extra = 0
    fields = ("adresse", "art", "angelegt")
    readonly_fields = ("art", "angelegt")
    verbose_name = "Alias-Adresse"
    verbose_name_plural = "Alias-Adressen (kommen im selben Postfach an)"


STUFE_HILFE = ("Die höchste Stufe bestimmt, was die Person sieht und ob sie Seiten bearbeiten darf. "
               "Meist genügt eine.")


class StufenFilter(admin.SimpleListFilter):
    title = "Stufe"
    parameter_name = "stufe"

    def lookups(self, request, model_admin):
        return [(str(s.gruppe_id), s.name) for s in Stufe.objects.order_by("rang")] + [("ohne", "ohne Stufe")]

    def queryset(self, request, queryset):
        if self.value() == "ohne":
            return queryset.exclude(groups__stufe__isnull=False)
        if self.value():
            return queryset.filter(groups=self.value())
        return queryset


class BenutzerAnlegenForm(EindeutigeEmail, forms.ModelForm):
    einladen = forms.BooleanField(
        label="Einladung sofort per E-Mail senden", required=False, initial=True,
        help_text="Die Person setzt ihr Passwort über den Link selbst (7 Tage gültig).",
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "groups"]
        widgets = {"groups": forms.CheckboxSelectMultiple}
        labels = {"groups": "Stufe"}
        help_texts = {
            "username": "Zur Anmeldung, z. B. vorname.nachname. Anmelden geht auch mit der E-Mail-Adresse.",
            "groups": STUFE_HILFE,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["groups"].queryset = Group.objects.filter(stufe__isnull=False).order_by("stufe__rang")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_unusable_password()
        if commit:
            user.save()
            self.save_m2m()
        return user


class BenutzerAendernForm(EindeutigeEmail, forms.ModelForm):
    class Meta:
        model = User
        fields = "__all__"
        widgets = {"groups": forms.CheckboxSelectMultiple}
        labels = {"groups": "Stufe", "is_active": "Aktiv"}
        help_texts = {"groups": STUFE_HILFE,
                      "is_active": "Statt ausgeschiedene Personen zu löschen, hier den Haken entfernen."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "groups" in self.fields:
            self.fields["groups"].queryset = Group.objects.filter(stufe__isnull=False).order_by("stufe__rang")
        if "email" in self.fields:
            self.fields["email"].required = True


@admin.display(description="Stufe")
def gruppen(user):
    return ", ".join(g.name for g in user.groups.all()) or "–"


admin.site.unregister(User)
admin.site.unregister(Group)  # Gruppen entstehen automatisch zu jeder Stufe


@admin.register(User)
class BenutzerAdmin(NurVorstand, UserAdmin):
    inlines = [ProfilInline, AliasInline]

    def get_inlines(self, request, obj):
        if not mail.mail_aktiv():
            return []              # Postfach und Aliase nur mit eigenem Mailserver
        # Aliase erst nach dem Anlegen (sie brauchen die Vereinsadresse)
        return self.inlines if obj is not None else [ProfilInline]

    def get_list_display(self, request):
        felder = super().get_list_display(request)
        return felder if mail.mail_aktiv() else tuple(f for f in felder if f != "vereinsadresse")
    add_form = BenutzerAnlegenForm
    form = BenutzerAendernForm
    add_fieldsets = ((None, {"fields": ("username", "first_name", "last_name", "email",
                                        "groups", "einladen")}),)
    list_display = ("username", "first_name", "last_name", "email", "vereinsadresse", gruppen,
                    "is_active", "last_login")
    list_filter = (StufenFilter, "is_active")
    search_fields = ("username", "first_name", "last_name", "email")
    ordering = ("last_name", "first_name", "username")
    readonly_fields = ("last_login", "date_joined")
    actions = ["einladung_senden"]

    @admin.display(description="Vereinsadresse")
    def vereinsadresse(self, user):
        profil = getattr(user, "profil", None)
        return (profil.vereins_email if profil else None) or "–"

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return self.add_fieldsets
        felder = [
            (None, {"fields": ("username",)}),
            ("Person", {"fields": ("first_name", "last_name", "email"),
                        "description": "E-Mail-Adresse = externe Adresse: für „Passwort vergessen“, "
                                       "Einladungen und " + ("– je nach Einstellung – Vereinsmails."
                                                             if mail.mail_aktiv() else "Newsletter.")}),
            ("Zugang", {"fields": ("is_active", "groups"),
                        "description": "Deaktivierte Konten können sich nicht anmelden "
                                       "und erhalten keine Newsletter."}),
            ("Zeiten", {"fields": ("last_login", "date_joined")}),
        ]
        if request.user.is_superuser:
            felder.insert(3, ("Administrator", {"fields": ("password", "is_staff", "is_superuser")}))
        return felder

    def get_queryset(self, request):
        qs = super().get_queryset(request).prefetch_related("groups").select_related("profil")
        # Der Vorstand sieht und ändert keine Administratorkonten
        return qs if request.user.is_superuser else qs.filter(is_superuser=False)

    def _darf_konto(self, request, obj):
        return obj is None or request.user.is_superuser or not obj.is_superuser

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._darf_konto(request, obj)

    def has_delete_permission(self, request, obj=None):
        return (super().has_delete_permission(request, obj) and self._darf_konto(request, obj)
                and obj != request.user)

    def user_change_password(self, request, id, form_url=""):
        # Passwörter setzen die Personen selbst (Einladung / Passwort vergessen)
        if not request.user.is_superuser:
            raise PermissionDenied
        return super().user_change_password(request, id, form_url)

    def _einladen(self, request, user):
        if not user.email:
            self.message_user(request, f"Keine E-Mail-Adresse für {user} – keine Einladung gesendet.",
                              messages.WARNING)
            return
        link = sende_einladung(user)
        if mails_werden_verschickt():
            self.message_user(request, f"Einladung an {user.email} gesendet.", messages.SUCCESS)
        else:
            self.message_user(request, format_html(
                "Der Mailversand ist noch nicht eingerichtet. Bitte den Link für {} selbst "
                "weitergeben (7 Tage gültig, nur einmal verwendbar):<br><code>{}</code>",
                user, link), messages.WARNING)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if not change and form.cleaned_data.get("einladen"):
            self._einladen(request, form.instance)

    @admin.action(description="Einladung (erneut) senden")
    def einladung_senden(self, request, queryset):
        for user in queryset:
            self._einladen(request, user)


@admin.register(Stufe)
class StufeAdmin(admin.ModelAdmin):
    """Stufen anlegen, umbenennen, ordnen – nur für Administratoren.

    Eine Stufe lässt sich nur löschen, solange ihr keine Seite zugeordnet ist.
    """

    list_display = ("name", "rang", "darf_bearbeiten", "anzahl_seiten", "anzahl_personen")
    list_editable = ("rang",)
    ordering = ("rang",)

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    has_view_permission = has_add_permission = has_change_permission = has_delete_permission = (
        lambda self, request, obj=None: request.user.is_active and request.user.is_superuser
    )

    @admin.display(description="Seiten")
    def anzahl_seiten(self, obj):
        return obj.seiten.count()

    @admin.display(description="Personen")
    def anzahl_personen(self, obj):
        return obj.gruppe.user_set.count()


@admin.register(Webseite)
class WebseiteAdmin(admin.ModelAdmin):
    """Name und feste Texte der Webseite – genau ein Eintrag, nur für Administratoren."""

    def get_exclude(self, request, obj=None):
        # Nutzungsordnung der Postfächer nur mit eigenem Mailserver
        return None if mail.mail_aktiv() else ("nutzungsordnung",)

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in ("akzentfarbe", "kopffarbe"):
            from django import forms
            kwargs["widget"] = forms.TextInput(attrs={"type": "color"})
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def _admin(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_module_permission(self, request):
        return self._admin(request)

    def has_view_permission(self, request, obj=None):
        return self._admin(request)

    def has_change_permission(self, request, obj=None):
        return self._admin(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # Keine Liste: direkt zum einzigen Eintrag
        from django.shortcuts import redirect
        if not self._admin(request):
            raise PermissionDenied
        return redirect("admin:seiten_webseite_change", Webseite.aktuell().pk)


# ----------------------------------------------------------------- Mail

class VerteilerForm(forms.ModelForm):
    class Meta:
        model = Verteiler
        fields = ["adresse", "beschreibung", "stufen", "kreise", "personen", "weitere_adressen", "offen",
                  "aktiv", "archiv", "archiv_tage"]
        widgets = {"stufen": forms.CheckboxSelectMultiple, "kreise": forms.CheckboxSelectMultiple,
                   "weitere_adressen": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["personen"].queryset = User.objects.filter(is_active=True).order_by(
            "last_name", "first_name", "username")

    def clean_adresse(self):
        return mail.adresse_pruefen(self.cleaned_data.get("adresse"), verteiler=self.instance)

    def clean_weitere_adressen(self):
        zeilen = [z.strip().lower() for z in (self.cleaned_data.get("weitere_adressen") or "").split()]
        for z in zeilen:
            try:
                forms.EmailField().clean(z)
            except forms.ValidationError:
                raise forms.ValidationError(f"„{z}“ ist keine gültige E-Mail-Adresse.")
        return "\n".join(dict.fromkeys(zeilen))


@admin.register(Verteiler)
class VerteilerAdmin(NurMitMailserver, NurVorstand, admin.ModelAdmin):
    form = VerteilerForm
    list_display = ("adresse", "beschreibung", "empfaenger_text", "offen", "archiv", "aktiv")
    list_filter = ("aktiv", "offen", "archiv")
    search_fields = ("adresse", "beschreibung")
    filter_horizontal = ("personen",)
    readonly_fields = ("empfaenger_jetzt", "archiv_lesen")

    @admin.display(description="Archiv lesen dürfen zurzeit")
    def archiv_lesen(self, obj):
        if not obj.pk or not obj.archiv:
            return "–"
        return ", ".join(mail.archiv_leser(obj)) or "niemand (keine Empfänger mit Postfach)"

    @admin.display(description="Empfänger")
    def empfaenger_text(self, obj):
        return len(mail.verteiler_empfaenger(obj))

    @admin.display(description="Empfänger zurzeit")
    def empfaenger_jetzt(self, obj):
        if not obj.pk:
            return "–"
        return ", ".join(mail.verteiler_empfaenger(obj)) or "niemand"


@admin.register(AdressSperre)
class AdressSperreAdmin(NurMitMailserver, NurVorstand, admin.ModelAdmin):
    """Frei gewordene Adressen. Der Vorstand kann eine Sperre vorzeitig aufheben (löschen)."""

    list_display = ("adresse", "frei_ab", "user", "grund")
    search_fields = ("adresse",)
    fields = ("adresse", "frei_ab", "user", "grund")
    readonly_fields = ("adresse", "user", "grund")

    def has_add_permission(self, request, *args):
        return False


# ---------------------------------------------------------------- Kreise

@admin.register(Kreis)
class KreisAdmin(NurVorstand, SimpleHistoryAdmin):
    """Personenlisten wie „Ausflug 2027“: beschränken Seiten und Anhänge zusätzlich zur Stufe."""

    list_display = ("name", "beschreibung", "anzahl", "verwendet")
    search_fields = ("name", "beschreibung")
    filter_horizontal = ("personen",)
    fields = ("name", "beschreibung", "personen", "verwendung")
    readonly_fields = ("verwendung",)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "personen":
            kwargs["queryset"] = User.objects.filter(is_active=True).order_by(
                "last_name", "first_name", "username")
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    @admin.display(description="Personen")
    def anzahl(self, obj):
        return obj.personen.count()

    @admin.display(description="Verwendet bei")
    def verwendet(self, obj):
        return (f"{obj.seiten.count()} Seiten, {obj.anhaenge.count()} Anhänge, "
                f"{obj.verteiler.count()} Verteiler")

    @admin.display(description="Verwendet bei")
    def verwendung(self, obj):
        if not obj.pk:
            return "–"
        teile = [format_html('<a href="{}">{}</a>', s.get_absolute_url(), s.titel) for s in obj.seiten.all()]
        teile += [format_html('<a href="{}">{}</a> (Anhang „{}“)', a.seite.get_absolute_url(), a.seite.titel, a)
                  for a in obj.anhaenge.select_related("seite")]
        teile += [format_html("Verteiler {}", v.adresse) for v in obj.verteiler.all()]
        if not teile:
            return "noch nirgends"
        return format_html_join(mark_safe("<br>"), "{}", ((t,) for t in teile))


# ------------------------------------------------------------------ Formulare (FV-3)

class EingerueckterJSON(forms.JSONField):
    """JSON in der Verwaltung eingerückt anzeigen (Django zeigt sonst alles in einer Zeile).
    Gespeichert wird dasselbe; fehlerhafte Eingaben bleiben beim Fehler so stehen, wie getippt."""

    def prepare_value(self, value):
        from django.forms.fields import InvalidJSONInput
        if isinstance(value, InvalidJSONInput):
            return value
        return json.dumps(value, ensure_ascii=False, indent=2, cls=self.encoder)


class FormularAdminForm(forms.ModelForm):
    aufbau = EingerueckterJSON(
        label="Aufbau", initial=dict,
        help_text=Formular._meta.get_field("aufbau").help_text,
        widget=forms.Textarea(attrs={"rows": 30, "cols": 100, "class": "vLargeTextField",
                                     "style": "font-family: monospace", "spellcheck": "false"}))

    class Meta:
        model = Formular
        fields = "__all__"
        widgets = {"empfaenger": forms.Textarea(attrs={"rows": 3})}


@admin.register(Formular)
class FormularAdmin(NurAdministrator, SimpleHistoryAdmin):
    """Aufbau als JSON – nur für Administratoren. Antworten pflegt der Vorstand."""

    form = FormularAdminForm
    list_display = ("name", "aktiv", "seiten_anzeige", "antworten_anzahl", "loeschfrist_tage", "vorschau")
    list_filter = ("aktiv",)
    search_fields = ("name",)
    fields = ("name", "aktiv", "einleitung", "aufbau", "aufbau_uebersicht", "empfaenger", "verteiler",
              "loeschfrist_tage")
    readonly_fields = ("aufbau_uebersicht",)

    def has_delete_permission(self, request, obj=None):
        # Mit Antworten oder auf Seiten nicht löschbar (PROTECT) – stattdessen „Aktiv“ abschalten
        return super().has_delete_permission(request, obj) and (
            obj is None or not (obj.antworten.exists() or obj.seiten.exists()))

    @admin.display(description="Übersicht")
    def aufbau_uebersicht(self, obj):
        """Gespeicherter Aufbau als Tabelle: welche Felder es gibt und wann sie erscheinen."""
        from django.core.exceptions import ValidationError
        from .formulare import uebersicht
        if obj is None or not obj.pk:
            return "Erscheint nach dem ersten Speichern."
        try:
            zeilen_ = uebersicht(obj.aufbau)
        except ValidationError as e:
            return format_html('<ul class="errorlist">{}</ul>',
                               format_html_join("", "<li>{}</li>", ((m,) for m in e.messages)))
        kopf = mark_safe("<tr><th>Abschnitt</th><th>Feld</th><th>id</th><th>Art</th><th>Optionen</th>"
                         "<th>Pflicht</th><th>Erscheint</th></tr>")
        koerper = format_html_join("", "<tr><td><strong>{}</strong></td><td>{}</td><td><code>{}</code></td>"
                                       "<td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
                                   ((a, t, i, art, o, "✓" if p else "", b or "immer")
                                    for a, t, i, art, o, p, b in zeilen_))
        return format_html('<table class="formular-uebersicht"><thead>{}</thead><tbody>{}</tbody></table>'
                           '<p class="help">Stand: zuletzt gespeicherter Aufbau.</p>', kopf, koerper)

    @admin.display(description="Seiten")
    def seiten_anzeige(self, obj):
        return format_html_join(", ", '<a href="{}">{}</a>',
                                ((s.get_absolute_url(), s.titel) for s in obj.seiten.all())) or "–"

    @admin.display(description="Antworten")
    def antworten_anzahl(self, obj):
        n = obj.antworten.count()
        return format_html('<a href="../antwort/?formular__id__exact={}">{}</a>', obj.pk, n)

    @admin.display(description="Vorschau")
    def vorschau(self, obj):
        from django.urls import reverse
        return format_html('<a href="{}" target="_blank">ansehen</a>', reverse("formular_vorschau", args=[obj.pk]))


class AntwortAdminForm(forms.ModelForm):
    class Meta:
        model = Antwort
        fields = ("werte", "abgeschlossen")
        widgets = {"werte": forms.Textarea(attrs={"rows": 12, "cols": 90, "style": "font-family: monospace"})}
        help_texts = {"werte": "Korrekturen nur, wenn nötig – Schlüssel wie im Aufbau des Formulars. "
                               "Jede Änderung steht im Verlauf."}


@admin.register(Antwort)
class AntwortAdmin(NurVorstand, SimpleHistoryAdmin):
    form = AntwortAdminForm
    list_display = ("nummer", "formular", "kurzfassung", "angelegt", "geaendert", "abgeschlossen", "mail")
    list_filter = ("formular", "abgeschlossen", "benachrichtigt")
    search_fields = ("nummer", "werte")
    date_hierarchy = "angelegt"
    readonly_fields = ("nummer", "formular", "seite", "person", "angelegt", "geaendert", "benachrichtigt",
                       "angaben", "link", "loeschung")
    fields = ("nummer", "formular", "seite", "person", "angelegt", "geaendert", "loeschung", "benachrichtigt",
              "angaben", "abgeschlossen", "link", "werte")
    actions = ["abschliessen", "wieder_oeffnen", "neuer_link"]
    history_list_display = ("aenderungen",)

    def has_add_permission(self, request, *args):
        return False                    # Antworten entstehen nur über das Formular

    @admin.display(description="Angaben (Anfang)")
    def kurzfassung(self, obj):
        from .formulare import zeilen
        teile = [w for _, w in zeilen(obj.aufbau, obj.werte) if w and w != "–"][:3]
        text = " · ".join(teile)
        return text[:80] + ("…" if len(text) > 80 else "")

    @admin.display(description="Mail", boolean=True, ordering="benachrichtigt")
    def mail(self, obj):
        return obj.benachrichtigt

    @admin.display(description="Angaben")
    def angaben(self, obj):
        from .formulare import zeilen
        return format_html('<table class="angaben">{}</table>', format_html_join(
            "", '<tr><th style="text-align:left;padding-right:1em">{}</th><td style="white-space:pre-wrap">{}</td></tr>',
            zeilen(obj.aufbau, obj.werte)))

    @admin.display(description="Persönlicher Link")
    def link(self, obj):
        from django.conf import settings
        url = settings.FV_BASIS_URL + obj.get_absolute_url()
        return format_html('<a href="{0}" target="_blank" rel="noreferrer">{0}</a><br><small>Nur an die Person '
                           'weitergeben, die das Formular ausgefüllt hat. „Neuen Link erzeugen“ macht den alten '
                           'ungültig.</small>', url)

    @admin.display(description="Wird gelöscht am")
    def loeschung(self, obj):
        from datetime import timedelta
        from django.utils.formats import date_format
        return date_format(obj.geaendert + timedelta(days=obj.formular.loeschfrist_tage), "j. F Y")

    @admin.display(description="Änderungen")
    def aenderungen(self, obj):
        from .formulare import unterschiede
        vorher = obj.prev_record
        if vorher is None:
            return "angelegt"
        zeilen_ = unterschiede(obj.aufbau, vorher.werte, obj.werte)
        if vorher.abgeschlossen != obj.abgeschlossen:
            zeilen_.append(("Abgeschlossen", "ja" if vorher.abgeschlossen else "nein",
                            "ja" if obj.abgeschlossen else "nein"))
        return format_html_join(mark_safe("<br>"), "{}: {} → {}", zeilen_) or "–"

    def save_model(self, request, obj, form, change):
        obj._change_reason = "in der Verwaltung geändert"
        super().save_model(request, obj, form, change)

    def _setzen(self, request, queryset, abgeschlossen, grund):
        n = 0
        for a in queryset.filter(abgeschlossen=not abgeschlossen):
            a.abgeschlossen = abgeschlossen
            a._change_reason = grund
            a.save()
            n += 1
        return n

    @admin.action(description="Abschließen (Link nur noch zum Lesen)")
    def abschliessen(self, request, queryset):
        n = self._setzen(request, queryset, True, "abgeschlossen")
        self.message_user(request, f"{n} Antwort(en) abgeschlossen.", messages.SUCCESS)

    @admin.action(description="Wieder öffnen (Link erlaubt Änderungen)")
    def wieder_oeffnen(self, request, queryset):
        n = self._setzen(request, queryset, False, "wieder geöffnet")
        self.message_user(request, f"{n} Antwort(en) wieder geöffnet.", messages.SUCCESS)

    @admin.action(description="Neuen persönlichen Link erzeugen (alter wird ungültig)")
    def neuer_link(self, request, queryset):
        for a in queryset:
            a.neuer_schluessel()
        self.message_user(request, f"{queryset.count()} neue(r) Link(s) erzeugt – den neuen Link finden Sie "
                                   "in der jeweiligen Antwort.", messages.SUCCESS)

    def delete_model(self, request, obj):
        obj.loeschen_mit_verlauf()          # Datenschutz: auch alle gespeicherten Fassungen

    def delete_queryset(self, request, queryset):
        for a in queryset:
            a.loeschen_mit_verlauf()
