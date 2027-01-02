// Filter für Tabellen (Mail-Übersicht, Benutzer): Suchfeld #suche, Tabelle aus data-tabelle
(function () {
  var feld = document.getElementById("suche");
  if (!feld) return;
  var tabelle = document.getElementById(feld.getAttribute("data-tabelle") || "adresstabelle");
  if (!tabelle) return;
  feld.addEventListener("input", function () {
    var q = feld.value.trim().toLowerCase();
    tabelle.querySelectorAll("tbody tr").forEach(function (tr) {
      tr.hidden = q && tr.textContent.toLowerCase().indexOf(q) < 0;
    });
  });
})();
