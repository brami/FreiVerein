# Todo

Geplante Erweiterungen von FreiVerein. Erledigte Punkte mit Datum und Commit abhaken (`[x]`), die
Nummern werden nicht neu vergeben.

## Offen

- [ ] **FV-3** (Mittel) Formulare nach dem Vorbild des Daten-Collectors
  - Aufbau legen nur Administratoren als JSON fest; Antworten in der Verwaltung, E-Mail an Empfänger
  - Zuerst ein öffentliches Kontaktformular mit optionalen Angaben, dann ein dynamisches Pflichtenheft für Kunden
  - Beschreibung und Vorschlag: [`docs/konzepte/formulare.md`](docs/konzepte/formulare.md)

- [ ] **FV-6** (Mittel) Suche – Feld in Kopf oder Seitenleiste; Titel und Text aller Seiten, die die
  Person lesen darf (`seiten/rechte.py`); Ergebnisliste mit Ausschnitten; später PostgreSQL-Volltext
- [ ] **FV-7** (Klein) Brotkrumen und Datum – „Name › Obermenü › Seite“ aus dem Menü über dem Titel,
  rechts „Stand: <letzte Änderung>“; beides abschaltbar
- Hintergrund zu FV-4 bis FV-7: Firmenseite (deb-support) mit FreiVerein, Konzept
  [`docs/konzepte/firmenseite.md`](docs/konzepte/firmenseite.md)

## Erledigt

- [x] **FV-1** Kurzadressen für Seiten mit Weiterleitungen – 26.12.2026, #35 (`e88902d`);
  Konzept [`docs/konzepte/kurzadressen.md`](docs/konzepte/kurzadressen.md)
  - Offen daraus: Bildschirmfotos v04/v05 der Vorstandsanleitung beim nächsten Lauf von
    `fotos_vorstand.py` erneuern
- [x] **FV-2** Pflegbares Menü in Kopf- und Fußzeile, Seiten im Menü nicht löschbar – 26.12.2026, #38
  (`93f59ce`); Konzept [`docs/konzepte/menue.md`](docs/konzepte/menue.md)
- [x] **FV-4** Feste Startseite, Beiträge unter `/aktuelles/`, Startseite nicht löschbar – 27.12.2026,
  #50 (`1ec6df7`); Konzept [`docs/konzepte/firmenseite.md`](docs/konzepte/firmenseite.md)
- [x] **FV-5** Vier Orte für Menüpunkte (Kopfzeile, Kopfzeile rechts, Seitenleiste mit Kästen,
  Fußzeile), Logo und Kopfbild, Name als Text abschaltbar, Überschriften in der Akzentfarbe –
  27.12.2026, #51
  - Feinschliff #52 (Slogan bricht um, Einzelpunkte der Seitenleiste mit Hintergrund), Konto-Menü
    oben rechts aufklappbar (Name ▾: Konto, Newsletter, Mail, Verwaltung, Abmelden)
  - Offen daraus: Bildschirmfotos der Kopfzeile in beiden Anleitungen (`04b`, `v03b`) erneuern
