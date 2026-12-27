// Eingebettete HTML-Anhänge: Höhe des Fensters (iframe) an den Inhalt anpassen.
// Die Seite im Fenster läuft im Sandkasten und meldet ihre Höhe per postMessage
// (eingefügt beim Ausliefern, seiten/views.py). Angenommen werden nur Meldungen
// aus den eigenen Fenstern; Höhen, die immer weiter wachsen (Inhalt richtet sich
// nach der Fensterhöhe), werden nach einigen Runden nicht mehr übernommen.
(function () {
  "use strict";
  var fenster = Array.prototype.slice.call(document.querySelectorAll("iframe.einbettung-html"));
  if (!fenster.length) return;
  var MIN = 240, MAX = 50000;
  var stand = new Map();
  fenster.forEach(function (f) { stand.set(f, { anzahl: 0, seit: Date.now(), fest: false }); });

  window.addEventListener("message", function (e) {
    var d = e.data;
    if (!d || typeof d.fvHoehe !== "number") return;
    var f = fenster.find(function (x) { return x.contentWindow === e.source; });
    if (!f) return;
    var s = stand.get(f);
    if (s.fest) return;
    var h = Math.min(MAX, Math.max(MIN, Math.ceil(d.fvHoehe)));
    var alt = f.getBoundingClientRect().height;
    if (Math.abs(h - alt) < 4) return;
    if (Date.now() - s.seit > 3000) { s.anzahl = 0; s.seit = Date.now(); }
    if (h > alt && ++s.anzahl > 25) {
      // wächst ohne Ende: feste Höhe mit eigener Bildlaufleiste
      s.fest = true;
      f.style.height = "85vh";
      return;
    }
    f.style.height = h + "px";
  });
})();
