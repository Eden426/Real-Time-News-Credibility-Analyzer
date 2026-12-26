# Real-Time News Credibility Analyzer

**Signal Check** is a news analysis application that uses a fine-tuned BERT classifier to inspect English-language headlines and articles for patterns associated with real and fake news. It also provides article metadata, writing-style indicators, and links for independent verification.

## Features

- Analyze pasted headlines or article text with Quick Scan (128 tokens) or Deep Scan (up to six overlapping windows).
- Scan public article URLs and compare headline and article scores.
- Browse RSS news by category and search, with clear live, cached, and offline sample status.
- Inspect raw and temperature-adjusted class scores, token coverage, section-level results, and model limitations.

## Run locally

Install Git with Git LFS, Python 3.10 or later, and Node.js 22 with npm. The model runs on CPU and requires approximately 438 MB of disk space for its weights, plus space for dependencies.

```sh
git clone https://github.com/Eden426/Real-Time-News-Credibility-Analyzer.git
cd Real-Time-News-Credibility-Analyzer
git lfs install
git lfs pull
```

### 1. Start the backend

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`.

Wait for `Application startup complete`. Check [API health](http://127.0.0.1:8000/api/health) or open [interactive API docs](http://127.0.0.1:8000/docs).

### 2. Start the frontend

In a second terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite, normally [http://localhost:5173](http://localhost:5173). The development server proxies API requests to port 8000. No API key or external model download is required.

To serve the production build from FastAPI, run `npm run build` in `frontend`, then start or restart the backend and open [http://127.0.0.1:8000](http://127.0.0.1:8000).

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `MODEL_PATH` | `fake_news_model/best_fake_news_model` | Overrides the local model directory. |
| `VITE_API_BASE_URL` | Empty | Optional separate API origin; leave empty for the local proxy or same-origin production build. |

If model loading fails after cloning, run `git lfs pull` and restart the backend. If requests fail, verify that the backend health endpoint returns `ready` and that the frontend uses the documented port or proxy.

## Technology and layout

| Directory | Contents |
| --- | --- |
| `frontend/` | React, Vite, Tailwind CSS interface |
| `backend/` | FastAPI, PyTorch, Transformers, article extraction and RSS feeds |
| `fake_news_model/` | Training notebook and saved BERT model |
| `data/`, `src/` | Dataset loading and earlier training work |

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Model readiness |
| GET | `/api/model-info` | Training metrics and model limitations |
| POST | `/api/predict` | Score submitted text |
| POST | `/api/analyze-url` | Extract and score a public article |
| GET | `/api/news` | Browse and search RSS news |

## Tests and build

From the repository root with the virtual environment created above:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend/test_api.py -v
cd frontend
npm run build
```

## Model limitations

The model achieved 92.09% accuracy on its historical validation dataset. Its scores reflect learned writing patterns and may misclassify calmly written false claims, unfamiliar topics, and text outside its training distribution. The fixed temperature adjustment softens score extremes without establishing real-world probability calibration. Deep Scan has a bounded token budget. Verify factual claims independently using credible sources.

See the [backend README](backend/README.md) and [frontend README](frontend/README.md) for additional details.
