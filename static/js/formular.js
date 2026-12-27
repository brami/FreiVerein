// Formulare (FV-3): Abschnitte und Felder mit Bedingung (data-wenn-*) ein- und ausblenden.
// Nur Bequemlichkeit – welche Felder gelten, entscheidet der Server. Ohne JavaScript sind
// alle Felder sichtbar. Dazu: Knopf „Kopieren“ für den persönlichen Link.
(function () {
  "use strict";
  document.querySelectorAll("[data-kopieren]").forEach(function (knopf) {
    knopf.addEventListener("click", function () {
      var feld = document.getElementById(knopf.dataset.kopieren);
      feld.select();
      if (navigator.clipboard) { navigator.clipboard.writeText(feld.value); }
      knopf.textContent = "Kopiert";
    });
  });

  document.querySelectorAll("form.formular-felder").forEach(function (form) {
    var bedingt = Array.prototype.slice.call(form.querySelectorAll("[data-wenn-feld]"));
    if (!bedingt.length) { return; }

    function sichtbar(el) {
      for (var e = el; e && e !== form; e = e.parentElement) { if (e.hidden) { return false; } }
      return true;
    }
    function wert(name) {
      var felder = Array.prototype.slice.call(form.elements).filter(function (f) { return f.name === name; });
      if (!felder.length || !sichtbar(felder[0])) { return null; }
      var f = felder[0];
      if (f.type === "checkbox" && f.closest(".art-ja_nein")) {
        return f.checked ? "true" : "false";
      }
      if (f.type === "checkbox") {
        return felder.filter(function (x) { return x.checked; }).map(function (x) { return x.value; });
      }
      if (f.type === "radio") {
        var r = felder.filter(function (x) { return x.checked; })[0];
        return r ? r.value : "";
      }
      return f.value;
    }
    function aktualisieren() {
      bedingt.forEach(function (el) {            // der Reihe nach: Abhängigkeiten stehen weiter oben
        var w = wert(el.dataset.wennFeld);
        var an;
        if (w === null) { an = false; }
        else if ("wennEnthaelt" in el.dataset) { an = Array.isArray(w) && w.indexOf(el.dataset.wennEnthaelt) >= 0; }
        else { an = String(w) === el.dataset.wennIst; }
        el.hidden = !an;
      });
    }
    form.addEventListener("change", aktualisieren);
    form.addEventListener("input", aktualisieren);
    aktualisieren();
  });
})();
