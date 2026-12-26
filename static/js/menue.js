// Menü der Kopfzeile: auf schmalen Bildschirmen hinter dem Knopf „Menü“;
// Unterpunkte (<details>) schließen sich gegenseitig und bei Klick daneben.
// Ohne JavaScript ist das Menü immer ausgeklappt und die Unterpunkte öffnen per Klick.
(function () {
  "use strict";
  var nav = document.getElementById("menue");
  if (!nav) { return; }
  var knopf = nav.querySelector(".menue-schalter");
  var liste = document.getElementById("menue-liste");
  var details = Array.prototype.slice.call(nav.querySelectorAll("details"));

  nav.classList.add("mit-js");
  knopf.hidden = false;
  knopf.addEventListener("click", function () {
    var offen = knopf.getAttribute("aria-expanded") === "true";
    knopf.setAttribute("aria-expanded", offen ? "false" : "true");
    liste.classList.toggle("offen", !offen);
  });

  details.forEach(function (d) {
    d.addEventListener("toggle", function () {
      if (d.open) { details.forEach(function (x) { if (x !== d) { x.open = false; } }); }
    });
  });
  document.addEventListener("click", function (e) {
    if (!nav.contains(e.target)) { details.forEach(function (d) { d.open = false; }); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      details.forEach(function (d) { if (d.open) { d.open = false; d.querySelector("summary").focus(); } });
    }
  });
})();
