# Konzept: Formulare (Daten-Collector)

Stand 28.12.2026. Todo-Punkt **FV-3**. **Stufe 1 (Kontaktformular) ist umgesetzt** – siehe
Abschnitt „Umsetzung Stufe 1“ am Ende; Stufe 2 (Pflichtenheft) folgt.

FreiVerein soll Online-Formulare anbieten, deren Aufbau **Administratoren als JSON** festlegen.
Zwei Anwendungen sind vorgesehen (Festlegung 24.12.2026):

- **Kontaktformular:** öffentlich, wenige Felder, dazu einfache optionale Angaben
- **Pflichtenheft:** dynamisches Formular, in dem ein Kunde seine Anforderungen Schritt für Schritt
  zusammenstellt; Fragen erscheinen abhängig von den Antworten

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
| Pflege durch Administratoren | Verwaltung mit Zwei-Faktor-Pflicht |
| Änderungen nachvollziehen | Versionsverlauf (django-simple-history) |
| Ablage der Antworten | `JSONField` von Django, mit SQLite und PostgreSQL |

Eine neue Abhängigkeit ist dafür voraussichtlich nicht nötig.

### Die beiden Anwendungen

| | Kontaktformular | Pflichtenheft |
|---|---|---|
| Zugang | öffentlich | Kunde über einen persönlichen Link, ohne Konto |
| Umfang | wenige Felder | viele Abschnitte, abhängige Fragen |
| Ausfüllen | in einem Zug | mit Zwischenspeichern, auch über mehrere Tage |
| Danach ändern | nein | bis zur Abgabe; danach nur nach Freigabe |
| Ergebnis | E-Mail, Antwort geht an den Absender | Eintrag, E-Mail, Druckansicht |
| Aufbewahrung | kurze Löschfrist | je Formular einstellbar |

### Aufbau in JSON

Felder stehen in einer **Liste** und haben einen festen Schlüssel (`id`). Beim Vorbild ist die
Beschriftung zugleich der Schlüssel. Das passt hier nicht: PostgreSQL behält in einem `JSONField` die
Reihenfolge von Objekt-Schlüsseln nicht bei, und eine geänderte Beschriftung würde alte Antworten
abhängen.

Feldarten: `text`, `mehrzeilig`, `email`, `telefon`, `zahl` (mit `einheit`), `datum`, `auswahl`,
`mehrfach`, `ja_nein`. Jedes Feld kann `pflicht` und `hilfe` haben. Mit `wenn` erscheint ein Feld oder
Abschnitt nur bei einer bestimmten Antwort; das ersetzt die Unterformulare.

**Kontaktformular:**

```json
{
  "abschnitte": [
    { "titel": "Ihre Nachricht", "felder": [
      { "id": "name", "art": "text", "text": "Name", "pflicht": true },
      { "id": "email", "art": "email", "text": "E-Mail-Adresse", "pflicht": true },
      { "id": "nachricht", "art": "mehrzeilig", "text": "Nachricht", "pflicht": true }
    ] },
    { "titel": "Weitere Angaben (freiwillig)", "felder": [
      { "id": "thema", "art": "auswahl", "text": "Thema",
        "optionen": ["Beratung", "Support", "Schulung", "Sonstiges"] },
      { "id": "rueckruf", "art": "ja_nein", "text": "Bitte zurückrufen" },
      { "id": "telefon", "art": "telefon", "text": "Telefonnummer", "pflicht": true,
        "wenn": { "feld": "rueckruf", "ist": true } }
    ] }
  ]
}
```

**Pflichtenheft (Ausschnitt):**

```json
{
  "abschnitte": [
    { "titel": "Messstelle", "felder": [
      { "id": "ort", "art": "text", "text": "Standort", "pflicht": true },
      { "id": "groessen", "art": "mehrfach", "text": "Was soll gemessen werden?", "pflicht": true,
        "optionen": ["Wasserstand", "Temperatur", "Niederschlag"] }
    ] },
    { "titel": "Wasserstand", "wenn": { "feld": "groessen", "enthaelt": "Wasserstand" }, "felder": [
      { "id": "messbereich", "art": "zahl", "text": "Messbereich", "einheit": "m", "pflicht": true }
    ] },
    { "titel": "Stromversorgung", "felder": [
      { "id": "strom", "art": "auswahl", "text": "Versorgung", "optionen": ["Netz", "Solar"],
        "pflicht": true },
      { "id": "autarkie", "art": "zahl", "text": "Überbrückung ohne Sonne", "einheit": "Tage",
        "wenn": { "feld": "strom", "ist": "Solar" } }
    ] }
  ]
}
```

Beim Speichern in der Verwaltung prüft FreiVerein den Aufbau: bekannte Feldarten, eindeutige `id`,
Bedingungen nur auf Felder, die weiter oben stehen. Eine Vorschau zeigt das Formular, bevor es
veröffentlicht wird.

### Datenmodell

- **Formular:** Name, Einleitung, Aufbau (JSON), Zugang (öffentlich, Stufe, Kreis, persönlicher Link),
  mit oder ohne Zwischenspeichern, Empfänger der Benachrichtigung, Löschfrist in Tagen, aktiv
- **Antwort:** Vorgangsnummer, Formular, Person (falls angemeldet), Aufbau zum Zeitpunkt des Anlegens, Werte (JSON),
  Status (Entwurf, abgegeben), angelegt, geändert, abgegeben

### Regeln

- **Pflegen:** Formulare legen nur Administratoren an und ändern sie.
- **Sehen:** Antworten sehen nur, wer bearbeiten darf, und beim Pflichtenheft der Kunde über seinen Link.
- **Ausgeblendete Felder** werden nicht gespeichert und sind keine Pflichtfelder. Darüber entscheidet
  der Server, nicht der Browser.
- **Pflichtenheft:** Pflichtfelder gelten erst bei der Abgabe, ein Entwurf darf unvollständig sein.
  E-Mails gibt es bei der Abgabe, nicht bei jedem Zwischenspeichern. Eine abgegebene Fassung bleibt
  erhalten, wenn das Formular zur Änderung wieder freigegeben wird.
- **Persönlicher Link:** Wer bearbeiten darf, legt ihn für einen Kunden an. Er gehört zu genau einem
  Pflichtenheft, ist nicht erratbar, befristet und widerrufbar. Nach der Abgabe zeigt er die Antworten
  nur noch an, bis das Pflichtenheft wieder freigegeben wird.
- **Öffentliche Formulare:** Anzahl je Zeitraum und Länge der Eingaben begrenzen, ein verstecktes Feld
  gegen automatische Eingaben. Text wird unverändert übernommen und bei der Ausgabe maskiert, damit
  Zeichen wie `<` nicht verloren gehen.
- **Datenschutz:** Link zur Datenschutzerklärung im Formular, automatische Löschung nach der Frist,
  keine IP-Adresse an der Antwort.
- **Abhängige Felder** blendet ein kleines eigenes Skript unter `static/js/` ein, damit die
  Content-Security-Policy bleibt, wie sie ist.

### Stufen der Umsetzung

1. **Kontaktformular:** Grundgerüst, Aufbau als JSON mit Prüfung und Vorschau, Pflichtfelder, einfache
   Bedingungen (`wenn`), öffentlicher Zugang mit Schutz vor Missbrauch, E-Mail, Löschfrist
2. **Pflichtenheft:** abhängige Abschnitte, Zwischenspeichern, Abgabe, persönlicher Link,
   Übersicht der Antworten, Druckansicht
3. **Ergänzungen nach Bedarf:** Hochladen von Plänen und Fotos, CSV-Export, fertige PDF-Datei

### Später: Dateien hochladen

Vorerst nicht vorgesehen. Bis dahin steht am Ende des Pflichtenhefts ein Hinweis, Pläne per E-Mail mit
der Vorgangsnummer zu schicken; jedes Pflichtenheft bekommt dafür eine kurze Nummer.

Grundlage sind die vorhandenen Anhänge: zufälliger Dateiname, Ablage außerhalb des Webverzeichnisses,
Prüfung von Dateityp und Größe, Fotos werden ohne Metadaten neu geschrieben (`seiten/models.py`,
`seiten/bilder.py`). Neu dazu kommen:

- **Feldart `datei`** mit erlaubten Dateitypen und Höchstzahl je Feld
- **Nur im Pflichtenheft**, also mit persönlichem Link; öffentliche Formulare bleiben ohne Upload
- **Grenzen** für den Anfang: PDF, JPG und PNG, 20 MB je Datei, etwa 100 MB je Pflichtenheft
- **Zugriff:** wer bearbeiten darf, und der Kunde über seinen Link; nach der Abgabe nicht mehr änderbar
- **E-Mail** nur mit Hinweis und Link, ohne die Dateien
- **Löschen** zusammen mit dem Pflichtenheft nach der Löschfrist; in den Sicherungen bleiben die Dateien
  bis zu deren Ablauf

**Schadprogramme:** Solange nur PDF und Fotos von bekannten Kunden kommen, genügen wenige Dateitypen und
der Virenschutz auf den Rechnern der Bearbeitenden. Sollen Office-, ZIP- oder CAD-Dateien erlaubt werden,
ist vorher eine Virenprüfung auf dem Server nötig (z. B. ClamAV): Dateien sind erst nach der Prüfung
abrufbar. Das braucht spürbar Arbeitsspeicher und einen weiteren Dienst.

### Festlegungen (24.12.2026)

- Kunden füllen das Pflichtenheft über einen persönlichen Link aus, ein Konto ist nicht nötig.
- Für den Anfang reicht eine Druckansicht; im Browser lässt sie sich als PDF speichern.
- Das Hochladen von Dateien ist vorerst nicht vorgesehen, siehe „Später: Dateien hochladen“.

## Umsetzung Stufe 1 (28.12.2026)

Festlegungen aus der Abstimmung, abweichend oder ergänzend zum Vorschlag oben:

- **Ort:** Ein Formular steht unter einer Seite (`Seite.formular`); ausfüllen darf, wer die Seite
  lesen darf. Ein Formular kann unter mehreren Seiten stehen; es gibt beliebig viele Formulare.
- **Aufbau:** `Formular.aufbau` als JSON mit Abschnitten, Feldern und Bedingungen (`wenn` mit `ist`
  oder `enthaelt`); Prüfung in `seiten/formulare.py`, Anzeige mit `static/js/formular.js`,
  Sichtbarkeit entscheidet der Server. Jede Antwort speichert den Aufbau beim Absenden mit.
- **Benachrichtigung:** an Adressen und/oder Verteiler, Reply-To = erstes E-Mail-Feld; bei
  Änderungen die Unterschiede je Feld. **Keine Kopie an die ausfüllende Person.** Ohne Mailversand
  wird trotzdem gespeichert (`Antwort.benachrichtigt`).
- **Persönlicher Link:** Vorgangsnummer und `/formular/antwort/<schlüssel>/` nach dem Absenden;
  ansehen und ändern, bis der Vorstand die Antwort **abschließt** (dann nur lesen). Neuer Link in der
  Verwaltung macht den alten ungültig. Seite mit `no-store`, `noindex` und `Referrer-Policy: same-origin` (nicht `no-referrer`: dann
  senden Browser beim Speichern `Origin: null`, und die CSRF-Prüfung lehnt ab).
- **Verlauf:** simple_history wie bei Seiten, mit Grund; der Schlüssel steht nicht im Verlauf.
- **Löschfrist:** je Formular (Voreinstellung 90 Tage), **ab der letzten Änderung**, samt Verlauf;
  `formulare_aufraeumen` läuft täglich in `fv-web-backup` vor dem Dump.
- **Datenschutz:** Hinweis mit Löschfrist und Link zur Datenschutzerklärung über dem Knopf, keine
  Einwilligungs-Checkbox.
- **Missbrauch:** Honigtopf, Mindestzeit 3 s (signierter Zeitstempel), 10 neue Antworten je Adresse
  und Stunde, 30 Änderungen je Antwort und Stunde (nur Zwischenspeicher), Längengrenzen.
- **Verwaltung:** Formulare nur Administratoren (mit Vorschau), Antworten der Vorstand (Aktionen
  abschließen, wieder öffnen, neuer Link; Werte korrigierbar; Löschen samt Verlauf).
