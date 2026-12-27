pdf.js 6.5.438 (pdfjs-dist), lizenziert unter Apache-2.0 (siehe LICENSE; Lizenzen der
Schriften und WebAssembly-Teile in standard_fonts/, wasm/ und iccs/).

Verwendet von static/js/pdf-ansicht.mjs (eingebettete PDF-Anhänge). Enthalten sind nur
build/pdf.min.mjs, build/pdf.worker.min.mjs, cmaps/, standard_fonts/, iccs/ und wasm/
ohne QuickJS (JavaScript in PDF-Dateien wird nicht ausgeführt).

Aktualisieren: npm pack pdfjs-dist@6, dieselben Dateien kopieren, Version hier anpassen.
