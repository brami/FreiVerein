# Konzept: Formulare (Daten-Collector)

Stand 24.12.2026, noch nicht umgesetzt. Todo-Punkt **FV-3**.

FreiVerein soll Online-Formulare anbieten, deren Aufbau Bearbeitende selbst festlegen, zum Beispiel
für die Anmeldung zu einem Ausflug, eine Bedarfsabfrage oder die Erfassung von Gerätedaten.
Teil 1 beschreibt die Funktion des Daten-Collectors, der als Vorbild dient, Teil 2 den Vorschlag für
FreiVerein.

## 1. Vorbild: der Daten-Collector

### Ablauf

1. Ein Administrator lädt eine **Vorlage** (JSON-Datei, bis 2 MB) hoch. Die zuletzt hochgeladene
   Vorlage bestimmt das Formular; es gibt also immer genau eines.
2. Besucher füllen das Formular **ohne Anmeldung** aus.
3. Beim Speichern entsteht ein **Eintrag** mit eigenem, nicht erratbarem Link. Über ihn lässt sich
   der Eintrag ansehen und später ändern.
4. Der Betreiber erhält eine **E-Mail** mit dem neuen Eintrag, bei Änderungen mit dem alten und dem
   neuen Wert jedes geänderten Feldes.
5. Administratoren sehen alle Einträge in einer Tabelle mit Filter. Angemeldete Benutzer sehen ihre
   eigenen im Profil.

### Aufbau eines Formulars

Ein Formular besteht aus Abschnitten, die sich verschachteln lassen, und drei Feldarten:

| Art | Bedeutung |
|---|---|
| `string` | einzeiliger Text |
| `select` | genau eine Auswahl aus `options` |
| `checkbox` | mehrere Auswahlen aus `options` |

Bei `select` und `checkbox` kann jede Auswahl ein **Unterformular** öffnen, auch mehrstufig:

```json
{
  "Station": {
    "Name": { "type": "string" },
    "Strom": {
      "type": "select",
      "options": ["Netz", "Solar"],
      "subform": {
        "Solar": { "Leistung": { "type": "string" } }
      }
    },
    "Sensoren": { "type": "checkbox", "options": ["Pegel", "Temperatur"] }
  }
}
```

### Was sich bewährt hat

- Neue Formulare brauchen keine Programmierung.
- Der Aufbau wird mit jedem Eintrag gespeichert. Ältere Einträge bleiben lesbar und änderbar, auch
  wenn sich die Vorlage ändert.
- Beim Speichern prüft der Server, ob Felder und Auswahlen zur Vorlage passen.
- Je IP-Adresse sind nur wenige neue Einträge pro Stunde möglich.

### Was fehlt

- mehrere Formulare nebeneinander
- Pflichtfelder, Hilfetexte und Feldarten wie Zahl, Datum, E-Mail oder mehrzeiliger Text
- Bearbeiten der Vorlage im Browser, Vorschau
- Export der Einträge, Löschfrist

## 2. Vorschlag für FreiVerein

### Was schon vorhanden ist

| Bedarf | Vorhanden in FreiVerein |
|---|---|
| Wer darf ausfüllen? | Stufen und Kreise, Entscheidung in `seiten/rechte.py` |
| Wer wird benachrichtigt? | E-Mail-Versand, Verteiler als Empfänger |
| Pflege durch Bearbeitende | Verwaltung, für diese Stufen mit Zwei-Faktor-Pflicht |
| Änderungen nachvollziehen | Versionsverlauf (django-simple-history) |
| Ablage der Antworten | `JSONField` von Django, mit SQLite und PostgreSQL |

Eine neue Abhängigkeit ist dafür voraussichtlich nicht nötig.

### Datenmodell

- **Formular:** Name, Einleitung, Aufbau (JSON), Stufe und Kreis, offen von/bis, Empfänger der
  Benachrichtigung, Löschfrist in Tagen
- **Antwort:** Formular, Person (falls angemeldet), Aufbau zum Zeitpunkt des Ausfüllens, Werte (JSON),
  angelegt, geändert

### Regeln

- **Bearbeiten einer Antwort:** Angemeldete ändern ihre eigenen Antworten, solange das Formular offen
  ist. Ohne Anmeldung nur über einen befristeten Link; danach ist die Antwort nicht mehr änderbar.
- **Sehen:** Antworten sehen nur Bearbeitende und die Person selbst.
- **Öffentliche Formulare:** Anlegen und Ändern begrenzen, Länge der Eingaben begrenzen, ein
  verstecktes Feld gegen automatische Eingaben.
- **E-Mail:** Änderungen kurz sammeln, damit nicht jede einzelne eine Nachricht auslöst.
- **Datenschutz:** Hinweis und Link zur Datenschutzerklärung im Formular, automatische Löschung nach
  der Frist, keine IP-Adresse an der Antwort.
- **Unterformulare:** kleines eigenes Skript unter `static/js/`, damit die Content-Security-Policy
  bleibt, wie sie ist. Der Server prüft unabhängig davon alles noch einmal.

### Stufen der Umsetzung

1. Mehrere Formulare, Aufbau als JSON in der Verwaltung mit Prüfung und Vorschau; Ausfüllen nur für
   Angemeldete; Übersicht der Antworten; E-Mail an Empfänger
2. Unterformulare, Pflichtfelder, weitere Feldarten, CSV-Export, Löschfrist
3. Öffentliche Formulare ohne Anmeldung mit befristetem Link und Schutz vor Missbrauch
4. Aufbau per Maske statt JSON zusammenstellen

Stufe 1 und 2 decken Vereinsaufgaben wie Anmeldungen und Abfragen ab. Öffentliche Formulare kommen
bewusst später, weil sie den meisten Schutz brauchen.

### Offene Fragen

- Reicht JSON für die Bearbeitenden, oder ist die Maske (Stufe 4) von Anfang an nötig?
- Sollen Dateien und Fotos hochgeladen werden können?
- Soll ein Formular in eine Seite eingebettet oder nur verlinkt werden?
