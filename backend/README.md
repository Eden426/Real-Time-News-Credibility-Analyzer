# Signal Check backend

Run these commands from the repository root:

```powershell
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Wait for `Application startup complete`. Model loading can take a while on the first start. The model runs on CPU, loads once per process, and reads only the local safetensors and tokenizer files. No retraining or external model download is needed.

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite (normally `http://localhost:5173`). Vite forwards `/api` requests to the backend on port 8000.

Alternatively, run `npm run build` in `frontend` before starting the backend, then open `http://127.0.0.1:8000`. The backend serves the built frontend directly from `frontend/dist`.

## Endpoints

- `GET /api/health`: ready status after model loading.
- `GET /api/model-info`: historical validation metrics, Epoch 1–3 loss diagnostics, fixed temperature (`T=2.5`), and known model limitations.
- `POST /api/predict`: accepts `{"text": "A headline", "mode": "standard" | "deep"}`.
  - `standard` (default): single 128-token window matching the original notebook.
  - `deep`: aggregates up to 6 overlapping 128-token windows across longer articles and returns per-section scores (`chunks`).
  - Returns both raw softmax `scores` (`T=1.0`) and temperature-adjusted `calibrated_scores` (`T=2.5`), plus `raw_logits`, `confidence_band`, rule-based `style_signals`, and transparent `cautions`. The adjustment is a fixed heuristic, with no fitted probability calibration.
- `POST /api/analyze-url`: accepts `{"url": "https://...", "mode": "deep" | "standard"}`.
  - Validates public HTTP/HTTPS URLs, blocks non-public addresses, and connects to a validated DNS address while preserving the HTTP host and TLS identity on each redirect.
  - Extracts article metadata and clean body paragraphs from HTML/OpenGraph/JSON-LD, scores the full article and headline separately, and returns `article`, `source_checks`, `prediction`, and `headline_prediction`.
- `GET /api/news?category=top&q=&refresh=false`: fetches live RSS feeds (`top`, `world`, `tech`, `business`, `health`) with 5-minute caching, a `cached` indicator, and graceful offline fallback.
- `GET /docs`: interactive API documentation.

## Tests

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m pytest backend/test_api.py -v
```
