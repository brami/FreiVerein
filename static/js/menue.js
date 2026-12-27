// Menüs (FV-2, FV-5): auf schmalen Bildschirmen liegen Hauptmenü und Seitenleiste
// hinter einem Knopf; Unterpunkte (<details>) der Kopfzeile schließen sich gegenseitig
// und bei Klick daneben. Ohne JavaScript ist alles ausgeklappt.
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

  var kopf = document.getElementById("menue");
  if (!kopf) { return; }
  var details = Array.prototype.slice.call(kopf.querySelectorAll("details"));
  details.forEach(function (d) {
    d.addEventListener("toggle", function () {
      if (d.open) { details.forEach(function (x) { if (x !== d) { x.open = false; } }); }
    });
  });
  document.addEventListener("click", function (e) {
    if (!kopf.contains(e.target)) { details.forEach(function (d) { d.open = false; }); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      details.forEach(function (d) { if (d.open) { d.open = false; d.querySelector("summary").focus(); } });
    }
  });
})();
