// Eingebettete PDF-Anhänge mit pdf.js anzeigen (static/vendor/pdfjs).
// Jede Seite des PDFs wird als Bild (canvas) in voller Breite gezeichnet – erst,
// wenn sie in die Nähe des sichtbaren Bereichs kommt. Bei geänderter Breite
// (Drehen des Handys, Fenstergröße) werden die Seiten neu gezeichnet.
import * as pdfjs from "../vendor/pdfjs/pdf.min.mjs";

const basis = new URL("../vendor/pdfjs/", import.meta.url).href;
pdfjs.GlobalWorkerOptions.workerSrc = basis + "pdf.worker.min.mjs";

function fehler(ansicht, text) {
  ansicht.classList.add("fehler");
  ansicht.textContent = text;
}

async function seiteZeichnen(pdf, nr, canvas, breite) {
  const seite = await pdf.getPage(nr);
  const roh = seite.getViewport({ scale: 1 });
  const massstab = breite / roh.width;
  const viewport = seite.getViewport({ scale: massstab * (window.devicePixelRatio || 1) });
  canvas.width = Math.floor(viewport.width);
  canvas.height = Math.floor(viewport.height);
  canvas.style.aspectRatio = `${roh.width} / ${roh.height}`;
  await seite.render({ canvas, viewport }).promise;
  canvas.dataset.breite = String(breite);
}

async function anzeigen(ansicht) {
  const url = ansicht.dataset.pdf;
  let pdf;
  try {
    pdf = await pdfjs.getDocument({
      url,
      cMapUrl: basis + "cmaps/",
      standardFontDataUrl: basis + "standard_fonts/",
      wasmUrl: basis + "wasm/",
      iccUrl: basis + "iccs/",
      enableScripting: false,
    }).promise;
  } catch (e) {
    fehler(ansicht, "Das PDF lässt sich hier nicht anzeigen. Bitte über den Link darunter öffnen.");
    return;
  }
  ansicht.textContent = "";
  ansicht.setAttribute("aria-busy", "false");
  const leinwaende = [];
  for (let nr = 1; nr <= pdf.numPages; nr++) {
    const c = document.createElement("canvas");
    c.className = "pdf-seite";
    c.dataset.nr = String(nr);
    c.setAttribute("role", "img");
    c.setAttribute("aria-label", `Seite ${nr} von ${pdf.numPages}`);
    ansicht.append(c);
    leinwaende.push(c);
  }
  const breite = () => Math.max(200, Math.round(ansicht.clientWidth));
  const zeichnen = (c) => {
    const b = breite();
    if (c.dataset.breite === String(b) || c.dataset.zeichnet) return;
    c.dataset.zeichnet = "1";
    seiteZeichnen(pdf, Number(c.dataset.nr), c, b)
      .catch(() => {})
      .finally(() => { delete c.dataset.zeichnet; });
  };
  const beobachter = new IntersectionObserver((eintraege) => {
    for (const e of eintraege) if (e.isIntersecting) zeichnen(e.target);
  }, { rootMargin: "800px 0px" });
  leinwaende.forEach((c) => beobachter.observe(c));
  // Erste Seite sofort, damit die Höhe stimmt
  zeichnen(leinwaende[0]);
  let warten;
  new ResizeObserver(() => {
    clearTimeout(warten);
    warten = setTimeout(() => {
      leinwaende.forEach((c) => {
        const r = c.getBoundingClientRect();
        if (r.bottom > -800 && r.top < innerHeight + 800) zeichnen(c);
        else delete c.dataset.breite;   // später beim Hineinscrollen neu zeichnen
      });
    }, 200);
  }).observe(ansicht);
}

document.querySelectorAll(".pdf-ansicht[data-pdf]").forEach(anzeigen);
