# FV-2 Menü in Kopf- und Fußzeile

Stand: 26.12.2026 – umgesetzt (Migration `0020_menue`).

Der Vorstand pflegt in der Verwaltung ein Hauptmenü in der Kopfzeile (eine Unterebene)
und Links in der Fußzeile. Menüpunkte zu Seiten sieht nur, wer die Seite lesen darf.

## Entscheidungen

| Frage | Entscheidung |
|---|---|
| Wer pflegt | alle mit Bearbeitungsrecht (Verwaltung → Menü), Versionsverlauf wie bei Seiten |
| Unterpunkte | per Klick/Tippen (`<details>`), ohne JavaScript bedienbar; nur eine Ebene |
| Fußzeile | zweites Menü (`ort = fuss`), ohne Unterpunkte; Impressum und Datenschutz bleiben fest in den Einstellungen der Webseite |
| Löschen einer Seite im Menü | nicht möglich (`on_delete=PROTECT`); Rückfrage und Verwaltung nennen den Menüpunkt |

## Datenmodell `Menuepunkt`

`ort` (kopf/fuss; seit FV-5 auch rechts – „Kopfzeile rechts“ – und links – Seitenleiste,
siehe [`firmenseite.md`](firmenseite.md)), `beschriftung` (40), `seite` (FK, PROTECT) *oder* `adresse` (`/…` oder
`http(s)://…`), `obermenue` (FK auf sich selbst, nur Kopfzeile, eine Ebene), `reihenfolge`,
`stufe` (nur für Adressen: sichtbar ab), `neues_fenster`, `aktiv`. Ein Punkt der Kopfzeile ohne
Ziel ist ein reines Obermenü. Prüfungen in `Menuepunkt.clean()`.

## Sichtbarkeit

- Seite: `rechte.darf_lesen` (Stufe und Kreis); Adresse mit Stufe: ab deren Rang.
- Obermenü mit nicht lesbarem Ziel, aber sichtbaren Unterpunkten: erscheint ohne Link.
- Obermenü ohne sichtbare Unterpunkte und ohne (lesbares) Ziel: verschwindet.
- `seiten/menue.py` baut das Menü mit **einer** Abfrage; der Kontextprozessor stellt es als
  `fv_menue` bereit, verzögert (`SimpleLazyObject`) – Seiten ohne Menü (Verwaltung) fragen nicht ab.
- Links zu Seiten nutzen die Kurzadresse (FV-1); `aria-current="page"` auch bei Aufruf über
  `/seite/<nr>/`, das Obermenü wird mitmarkiert.

## Darstellung

- Kopfzeile: zweite Zeile `<nav aria-label="Hauptmenü">`; Unterpunkte als `<details>`.
  `static/js/menue.js` (nur Verbesserung): Knopf „Menü“ auf schmalen Bildschirmen, schließt
  andere Untermenüs, Klick daneben und Esc schließen. Ohne JavaScript ist alles ausgeklappt.
- Fußzeile: Links nach Impressum und Datenschutz.

## Löschschutz

`seite_loeschen` zeigt bei Seiten im Menü keinen Löschknopf, sondern die Menüpunkte mit Link;
ein POST wird abgewiesen. Die Verwaltung meldet geschützte Verknüpfungen selbst. Die Kurzadresse
wird dabei nicht vorgemerkt (Prüfung vor dem Löschen). Obermenüs mit Unterpunkten sind ebenso
geschützt; Stufen, die ein Menüpunkt verwendet, auch.

## Tests

`tests/test_menue.py`: Sichtbarkeit je Benutzerart, Kreise, Obermenü-Regeln, Darstellung,
eine Abfrage, Prüfungen, Löschschutz (Bearbeitung und Modell), Hinweis beim Bearbeiten,
Rechte der Verwaltung.
