# Todo

Geplante Erweiterungen von FreiVerein. Erledigte Punkte mit Datum und Commit abhaken (`[x]`), die
Nummern werden nicht neu vergeben.

## Offen

- [ ] **FV-3 Stufe 2** (Mittel) Dynamisches Pflichtenheft für Kunden (mehrseitig, Fortschritt)
  - Grundlage aus Stufe 1 vorhanden; Konzept [`docs/konzepte/formulare.md`](docs/konzepte/formulare.md)
- [ ] **FV-10** (Niedrig) „Neue Seite“ im Konto-Menü oben rechts (neben „Verwaltung“) für alle, die
  bearbeiten dürfen – bisher steht der Knopf nur auf der Startseite und unter Aktuelles, daher wirkt
  es, als könne der Vorstand keine Seiten anlegen (Rückmeldung Kreuzau, 01.01.2027)
- [ ] **FV-11** (Mittel) Passkeys (WebAuthn) als zweiter Faktor zusätzlich zur Authenticator-App – für
  viele einfacher (Fingerabdruck, Gesicht, PIN des Geräts), sicherer als App oder E-Mail-Code; allauth
  `MFA_SUPPORTED_TYPES` um `"webauthn"`, CSP/JS prüfen, Anleitungen. Passkeys sind an die Domain
  gebunden: erst **nach** der Umstellung von `neu.…` auf die Hauptdomain einführen (sonst neu anlegen).
  E-Mail-Code als zweiter Faktor vorerst nicht (Entscheidung 01.01.2027)
- [ ] **FV-8** (Niedrig) JSON-Editor für den Aufbau der Formulare: Farben, Zeilennummern, Einklappen,
  Fehler an der Stelle (z. B. CodeMirror, lokal mitgeliefert wegen CSP) – lohnt erst bei vielen oder
  großen Formularen
- [ ] **FV-9** (Niedrig) Formular-Baukasten ohne JSON: Felder per Klick anlegen und sortieren, Bedingungen
  auswählen, Vorschau daneben – sinnvoll mit FV-3 Stufe 2 oder wenn der Vorstand selbst Formulare baut
- [ ] **FV-12** (Mittel) Speicher je Postfach einstellbar: Feld „Speicher (GB)“ beim Postfach (leer =
  Standard), Standardwert in den Einstellungen der Webseite statt nur `FV_MAIL_QUOTA_GB` in
  `/etc/fv-web/env`; Dovecot liest die Grenze je Benutzer aus `dovecot_benutzer` (Userdb-Feld für die
  Quota, Syntax Dovecot 2.4 prüfen). Wichtig für geschäftliche Postfächer (deb-support, comtex)
- [ ] **FV-13** (Mittel) Archive ohne Speichergrenze: **alle** Archive – jedes Verteiler-Archiv und die
  Mail-Ablage – liegen als Ordner im einen internen Archivpostfach `fv-archiv@`, und dafür gilt heute
  dieselbe Grenze wie für Personen (5 GB, gemeinsam für alle Archive). Läuft es voll, werden die Kopien
  für sämtliche Archive abgelehnt. Grenze für `fv-archiv@` aufheben (oder eigene, großzügige Grenze);
  die Löschfristen je Archiv bleiben das Mittel gegen unbegrenztes Wachstum.
  Dazu die Standardordner (Drafts, Sent, Trash, Junk) dort nicht anlegen (`auto = subscribe` gilt heute
  für alle Benutzer). Kreuzau 01.01.2027: 33 MB, also kein akutes Problem
- [ ] **FV-14** (Niedrig) Mail-Übersicht `/mail/` ergänzen: Systemadressen (postmaster@, abuse@,
  hostmaster@, webmaster@, root@ → Betreuung), Spalte „Kopie in die Ablage“, Hinweis auf die weiteren
  Domains (-A, -D); ggf. eigenes Recht statt „darf bearbeiten“, falls mehr Stufen bearbeiten dürfen
- [ ] **FV-15** (Mittel) Administrator-Modus zum Einschalten: Administratoren arbeiten zunächst wie ihre
  Stufe (z. B. Vorstand); „Administrator-Modus einschalten“ im Konto-Menü mit erneuter Bestätigung
  (allauth-Reauthentifizierung, Passwort bzw. Zwei-Faktor), gilt nur für die Sitzung und zeitlich begrenzt
  (z. B. 30 min), Band „Administrator-Modus aktiv bis … · beenden“. Zentrale Prüfung „Administrator **und**
  Modus aktiv“ statt direkter `is_superuser`-Abfragen (Admin-Site, NurAdministrator, Stufen, Einstellungen,
  Benutzer, Mail-Ablage); Recht darf nie versehentlich gespeichert werden. Nebeneffekt: Vorstandsansicht
  zum Prüfen. Lohnt besonders bei mehreren betreuten Seiten (Anfrage 02.01.2027; bis dahin Variante
  „eigenes Administratorkonto“)
- [ ] **FV-16** (Mittel) Seite „Benutzer“ im Konto-Menü neben „Mail“ (für alle mit Bearbeitungsrecht, nur
  ansehen): Name, Benutzername, Stufe, Kreise, externe und Vereinsadresse, Status (aktiv / eingeladen, noch
  nicht angemeldet / deaktiviert); nach Stufen gruppiert mit Anzahl, darunter Kreise mit Mitgliedern;
  Filter, Suche, CSV; Link zum Konto in der Verwaltung. Letzte Anmeldung und Zwei-Faktor evtl. nur für
  Administratoren. Keine neuen Rechte (der Vorstand sieht das in der Verwaltung schon); Datenschutz-
  erklärung: Zugriff nur für den Vorstand (Anfrage Kreuzau 02.01.2027)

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
- [x] **FV-7** Brotkrumen aus dem Menü und „Stand: <letzte Änderung>“, beides abschaltbar – 27.12.2026, #54
- [x] **Drupal-Übernahme**: `drupal-export.sh` mit Medien, privaten Dateien, Tags und Zugriffsregeln;
  Befehl `drupal_importieren` (Plan als JSON, Probelauf, wiederholbar), alte Adressen mit Umlauten – 01.01.2027
- [x] **FV-3 Stufe 1** Formulare unter Seiten: Aufbau als JSON mit Bedingungen, Benachrichtigung
  mit Änderungen, persönlicher Link mit Vorgangsnummer (ändern bis „abgeschlossen“), Verlauf,
  Löschfrist ab letzter Änderung – 28.12.2026, #58
  - Aufbau in der Verwaltung eingerückt, darunter eine Übersicht (Abschnitt, Feld, Art, Pflicht,
    wann es erscheint)
- [x] **FV-6** Suche über lesbare Seiten und Anhänge, Suchfeld in Seitenleiste oder Kopfzeile – 27.12.2026, #55
  - Später: PostgreSQL-Volltext mit deutscher Wortstammbildung („Reise“ findet „Reisen“)
