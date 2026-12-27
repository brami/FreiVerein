# Firmenseite mit FreiVerein (FV-4 bis FV-7)

Stand: 27.12.2026. Ziel: Eine klassische Firmen- oder Vereinsseite wie die frühere Wiki-Seite
von deb-support mit FreiVerein darstellen – Logo und Bildband oben, Menü links, feste
Startseite („Willkommen / Wer? / Was?“), Kundenbereich, Suche, Brotkrumen und Datum.

## Was es schon gibt

| Element | Umsetzung |
|---|---|
| Akzentfarbe, volle Breite | Farbschema und Seitenbreite in den Einstellungen (#45, #48) |
| Menüpunkte (Embedded Systeme, Schulungen, …) | Menü (FV-2), Links über Kurzadressen (FV-1) |
| Kundenbereich | eigene Stufe, z. B. „Kunden“; Seiten und Menüpunkte erst nach Anmeldung sichtbar |
| externe Links (RequestTracker) | Menüpunkt mit Adresse und „neues Fenster“ |
| alte Adressen (`/bin/view/…`) | Weiterleitungen (FV-1), CSV-Import |

## Neu

1. **FV-4 Feste Startseite** – umgesetzt: Einstellung `Webseite.startseite` (öffentlich, ohne
   Kreis, `PROTECT`). `/` zeigt diese Seite (canonical `/`), die Beiträge stehen unter
   `/aktuelles/` (ohne Einstellung leitet `/aktuelles/` auf `/`). Bearbeitende sehen auf der
   Startseite einen Hinweis mit „+ Neue Seite“ und Link zu den Beiträgen; Löschen ist gesperrt.
   Ist die Seite nicht (mehr) lesbar, zeigt `/` die Beiträge. Ein Menüpunkt zur Startseite zeigt
   auf `/`. Eine vorhandene Kurzadresse `aktuelles` benennt die Migration um.
2. **FV-5 Menü links und Kopfbild** – umgesetzt, anders als zuerst geplant ohne Schalter „oben/links“:
   Menüpunkte haben vier Orte – Kopfzeile, Kopfzeile rechts (neben Anmelden), Seitenleiste,
   Fußzeile. Eine Seitenleiste erscheint, sobald es Punkte dafür gibt; Obermenüs ohne Ziel werden
   dort zu Kästen mit Überschrift (mehrere Blöcke untereinander), Obermenüs mit Ziel zeigen ihre
   Unterpunkte nur im eigenen Bereich. Unterpunkte übernehmen den Ort ihres Obermenüs und ziehen
   beim Wechsel Kopfzeile ↔ Seitenleiste mit. Logo und Kopfbild (freiwillig) werden ohne Metadaten
   neu geschrieben und unter `/ueber/bild/<art>/<datei>` mit dauerhaftem Zwischenspeicher
   ausgeliefert (neuer Dateiname je Hochladen). „Name als Text“ und „Überschriften in der
   Akzentfarbe“ als Schalter. Auf dem Telefon liegen Hauptmenü und Seitenleiste hinter je einem
   Knopf, das Kopfbild ist ausgeblendet.
3. **FV-6 Suche** – umgesetzt (`seiten/suche.py`, `/suche/?q=…`): Schalter „Suchfeld zeigen“ (Standard
   aus; Feld in der Seitenleiste, sonst oben rechts). Kandidaten aus der Datenbank
   (`rechte.sichtbare_seiten`, alle Wörter in Titel, Text oder Anhang), genaue Prüfung im Klartext
   ohne HTML und nur mit sichtbaren Anhängen; Titeltreffer zuerst, dann neueste; Ausschnitt mit
   `<mark>`, maskiert; 20 je Seite, `noindex`. Später: PostgreSQL-Volltext mit deutscher
   Wortstammbildung.
4. **FV-7 Brotkrumen und Datum** – umgesetzt: Schalter „Brotkrumen zeigen“ und „Stand der letzten
   Änderung zeigen“ (Standard aus). Der Pfad kommt aus dem schon geladenen Menü (eine Abfrage je
   Anfrage, `menue.fuer_anfrage`): erster Treffer in Seitenleiste, Kopfzeile, Kopfzeile rechts,
   Fußzeile; Kasten-Überschriften ohne Link; außerhalb des Menüs „Aktuelles“ (bei fester
   Startseite) und der Titel; keine Brotkrumen auf der Startseite.

Alle Einstellungen sind so gewählt, dass bestehende Installationen (Vereine) ohne Änderung
gleich aussehen.

## Betrieb

deb-support als weitere Installation auf prox01 (`FV_INSTANZEN`, z. B. `223 debsupport …`),
zuerst unter Testnamen; Mail über einen fremden SMTP-Zugang, solange die Firmen-Mail woanders liegt.
