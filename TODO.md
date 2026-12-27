# Todo

Geplante Erweiterungen von FreiVerein. Erledigte Punkte mit Datum und Commit abhaken (`[x]`), die
Nummern werden nicht neu vergeben.

## Offen

- [ ] **FV-1** (Mittel) Kurzadressen für Seiten, z. B. `/impressum` statt `/seite/12/`
  - Heute: Seiten sind nur über ihre Nummer erreichbar (`config/urls.py`, `Seite.get_absolute_url` in
    `seiten/models.py`)
  - Optionales, eindeutiges Feld an der Seite, das Bearbeitende pflegen; die Nummer bleibt weiter gültig
  - Eine Titeländerung ändert die Kurzadresse nicht; wird die Kurzadresse geändert, leitet die alte weiter
  - Vorhandene Adressen (`konto`, `mail`, `newsletter`, `anhang`, Verwaltung usw.) als Kurzadresse sperren
  - Ohne Leserecht weiterhin 404, damit eine Kurzadresse keine geschützte Seite verrät
  - Adressen einer früheren Webseite als Weiterleitung hinterlegbar
- [ ] **FV-2** (Mittel) Frei pflegbares Menü
  - Heute: feste Kopfzeile, nur Impressum und Datenschutz in der Fußzeile wählbar (`templates/base.html`,
    Modell `Webseite`)
  - Menüpunkte in der Verwaltung mit Beschriftung, Ziel (Seite oder Adresse) und Reihenfolge; eine Unterebene
  - Punkte zu geschützten Seiten nur zeigen, wenn die Person sie lesen darf (Entscheidung über
    `seiten/rechte.py`)
  - Auf dem Telefon bedienbar; Seiten im Menü beim Löschen schützen oder davor warnen
  - Baut auf FV-1 auf (Links mit Kurzadresse)
- [ ] **FV-3** (Mittel) Formulare nach dem Vorbild des Daten-Collectors
  - Aufbau legen nur Administratoren als JSON fest; Antworten in der Verwaltung, E-Mail an Empfänger
  - Zuerst ein öffentliches Kontaktformular mit optionalen Angaben, dann ein dynamisches Pflichtenheft für Kunden
  - Beschreibung und Vorschlag: [`docs/konzepte/formulare.md`](docs/konzepte/formulare.md)
