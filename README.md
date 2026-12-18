# kopfsache

Rätsel-Vorrat für die Instagram-Automatik von Kopfsache.

- `posts/` – Bilder je Rätsel: `NN-frage.jpg`, `NN-loesung.jpg`, `NN-weg.jpg` (Lösungsweg, nur privat)
- `queue.json` – Tage (je 3 Rätsel) und Ersatzrätsel; daraus liest der Morgen-Workflow
- `archiv.json` – alle Rätsel, die es je gab; gegen diese Liste prüft der Nachschub auf Doppelte

## Nachschub

1. n8n-Workflow **Kopfsache Nachschub** (`tools/n8n-kopfsache-nachschub.json`) lässt Gemini neue Rätsel schreiben, prüft sie (richtig, eindeutig, nicht doppelt) und legt einen Auftrag in `neu/` ab.
2. Die GitHub Action **Kopfsache Nachschub** (`.github/workflows/nachschub.yml`) zeichnet daraus mit `tools/render.py` die Bilder, hängt neue Tage an `queue.json` an, ergänzt `archiv.json` und löscht den Auftrag.
