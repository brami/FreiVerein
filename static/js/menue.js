// Menüs (FV-2, FV-5): auf schmalen Bildschirmen liegen Hauptmenü und Seitenleiste
// hinter einem Knopf; Unterpunkte der Kopfzeile und das Konto-Menü (<details>) schließen
// sich gegenseitig und bei Klick daneben oder Esc. Ohne JavaScript per Klick bedienbar.
(function () {
  "use strict";
  ["menue", "seitenmenue"].forEach(function (id) {
    var nav = document.getElementById(id);
    if (!nav) { return; }
    var knopf = nav.querySelector(".menue-schalter");
    var liste = document.getElementById(knopf.getAttribute("aria-controls"));
    nav.classList.add("mit-js");
    knopf.hidden = false;
    knopf.addEventListener("click", function () {
      var offen = knopf.getAttribute("aria-expanded") === "true";
      knopf.setAttribute("aria-expanded", offen ? "false" : "true");
      liste.classList.toggle("offen", !offen);
    });
  });

  // aufklappbare Teile: Untermenüs der Kopfzeile und das Konto-Menü
  var details = Array.prototype.slice.call(
    document.querySelectorAll("#menue details, details.konto-menue"));
  if (!details.length) { return; }
  details.forEach(function (d) {
    d.addEventListener("toggle", function () {
      if (d.open) { details.forEach(function (x) { if (x !== d) { x.open = false; } }); }
    });
  });
  document.addEventListener("click", function (e) {
    details.forEach(function (d) { if (!d.contains(e.target)) { d.open = false; } });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      details.forEach(function (d) { if (d.open) { d.open = false; d.querySelector("summary").focus(); } });
    }
  });
})();
