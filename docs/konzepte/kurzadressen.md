# FV-1 Kurzadressen für Seiten

Stand: 26.12.2026 – umgesetzt (Migration `0019_kurzadressen`).

Seiten sind zusätzlich unter einer sprechenden Adresse erreichbar, z. B. `/impressum`
statt `/seite/12/`. Die Nummer bleibt gültig. Alte Adressen – geänderte Kurzadressen und
Adressen der früheren Webseite – leiten weiter.

## Entscheidungen

| Frage | Entscheidung |
|---|---|
| Schreibweise | `/impressum` ohne Schrägstrich am Ende; `/impressum/` und Großbuchstaben leiten per 301 dorthin |
| Ebenen | eine Ebene (`/vorstand`); alte mehrteilige Pfade nur als Weiterleitung (`node/12`) |
| `/seite/12/` | wird weiter ausgeliefert, mit `<link rel="canonical">` auf die Kurzadresse (keine 301, die Browser dauerhaft merken) |
| Wer setzt sie | alle, die die Seite bearbeiten dürfen; Weiterleitungen verwalten nur Administratoren |

## Datenmodell

- `Seite.kurzadresse`: optional, eindeutig (`null` wenn leer), `^[a-z0-9]+(-[a-z0-9]+)*$`,
  2–60 Zeichen; im Versionsverlauf enthalten.
- `Weiterleitung`: `pfad` (eindeutig, darf `/` enthalten), `seite` (nur Nummer, ohne
  Fremdschlüssel in der Datenbank), `art` (frühere Kurzadresse / Adresse der früheren
  Webseite / Kurzadresse einer gelöschten Seite), `aufrufe`, `zuletzt`.

## Verhalten

- Sammelroute `<path:pfad>` als letzte Route (`seiten.views.kurzadresse`):
  Kurzadresse → Seite (Leserecht wie `/seite/<nr>/`), sonst Weiterleitung (301 auf die
  aktuelle Adresse, nur mit Leserecht), sonst 404. Ohne Leserecht immer 404.
- Weiterleitung auf eine gelöschte oder keine Seite: 410 („gibt es nicht mehr“).
- `Seite.get_absolute_url()` liefert die Kurzadresse – Startseite, Newsletter, Fußzeile
  (Impressum/Datenschutz) und künftig das Menü (FV-2) verwenden sie automatisch.
- Kurzadresse ändern: die alte wird Weiterleitung; wer zur eigenen früheren Adresse
  zurückwechselt, löscht deren Weiterleitung. Titel ändern ändert die Kurzadresse nicht.
- Fassung wiederherstellen ändert die Kurzadresse nicht.
- Seite löschen: die Kurzadresse bleibt als Weiterleitung belegt (410); `seite_wiederherstellen`
  holt sie zurück (wenn sie inzwischen anders vergeben ist, bleibt die Seite ohne).
- Gesperrte Wörter: erste Teile aller Routen (aus `urlpatterns` gelesen) und feste Wörter
  (`static`, `.well-known`, `robots.txt`, `favicon.ico`, `admin` …). Die Sammelroute ersetzt
  `APPEND_SLASH` für diese Wörter (`/konto` → `/konto/`).
- Ein Test prüft, dass die Sammelroute die letzte ist und jede Route gesperrt ist.

## Bedienung

- Formular „Seite bearbeiten“: Feld „Kurzadresse“ mit vorangestellter Domain und Knopf
  „aus dem Titel vorschlagen“ (`static/js/kurzadresse.js`; Umlaute ausgeschrieben, nur auf
  Knopfdruck).
- Verwaltung → Weiterleitungen (Administratoren): Liste mit Aufrufen, anlegen, löschen
  (= Adresse freigeben).
- Import für den Umzug von der früheren Webseite:
  `fv-manage weiterleitungen_importieren datei.csv [--probe]`, Spalten `alter_pfad;seiten_nr`.

## Nicht umgesetzt

- Neue Bildschirmfotos des Formulars in der Vorstandsanleitung (`v04`, `v05`) – beim nächsten
  Lauf von `docs/anleitung-vorstand/werkzeuge/fotos_vorstand.py` erneuern.
