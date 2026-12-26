# Signal Check Frontend

React + Vite + Tailwind CSS v4 frontend for the **Signal Check — Forensic News Signal Studio**.

## Run locally

Start the Python backend from the repository root first:

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then run Vite dev server:

```powershell
cd frontend
npm ci
npm run dev
```

Or build once (`npm run build`) and visit `http://127.0.0.1:8000` directly served by FastAPI.

## Key Features

- **Article Link Scanner**: Paste any public news URL to extract clean article text & metadata on the backend and compare **Headline vs. Full Article** predictions.
- **Live News Desk**: Browse categorized RSS feeds (`Top Stories`, `World`, `Tech & Science`, `Business`, `Health`) with search and 1-click full-article or quick headline scanning (with graceful offline fallback).
- **Paste Text Lab**: Includes smart URL auto-detection, interactive test presets (including a plain-language falsehood blind-spot test), and Deep Multi-Section vs. Quick 128-Token scan modes.
- **Transparent Forensic Output**: Radial SVG signal gauge, temperature-adjusted (`T=2.5`) vs. raw softmax (`T=1.0`) toggle, token coverage, multi-section chunk heatmap, visible extraction limits, model cautions, deterministic writing-style cues, one-click external fact-check links, and a session scan log.
