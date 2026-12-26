// Vorschlag für die Kurzadresse aus dem Titel – nur auf Knopfdruck, nie automatisch.
// „Über uns – Vorstand“ → „ueber-uns-vorstand“
(function () {
  "use strict";
  var ERSATZ = { "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss" };
  document.querySelectorAll("[data-kurzadresse-vorschlag]").forEach(function (knopf) {
    var feld = document.getElementById(knopf.dataset.feld);
    var titel = document.getElementById(knopf.dataset.titel);
    if (!feld || !titel) { return; }
    knopf.addEventListener("click", function () {
      var t = (titel.value || "").toLowerCase().replace(/[äöüß]/g, function (z) { return ERSATZ[z]; });
      t = t.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
      t = t.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60).replace(/-+$/, "");
      feld.value = t;
      feld.focus();
    });
  });
})();
