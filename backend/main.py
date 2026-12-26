from __future__ import annotations

import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Literal

import torch
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from backend.news_fetcher import (
    ArticleFetchError,
    fetch_article_from_url,
    fetch_news_feed,
)

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = Path(os.environ.get("MODEL_PATH", ROOT / "fake_news_model" / "best_fake_news_model"))
MAX_TOKENS = 128
DEEP_CHUNK_STRIDE = 96
DEEP_MAX_CHUNKS = 6
# Epoch 3 validation loss rose from 0.2095 (epoch 2) to 0.3055 (epoch 3). A fixed
# T=2.5 softens the output scores; it is not fitted calibration and does not establish
# that scores are reliable real-world probabilities.
CALIBRATION_TEMPERATURE = 2.5
MODEL_VERSION = "bert-fake-news-v1"
# Matches the inference mapping recorded in train_model.ipynb.
LABELS = ("REAL", "FAKE")

SENSATIONAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("urgent prefix", re.compile(r"\b(breaking|urgent|alert|bombshell|shocking)\b", re.IGNORECASE)),
    ("clickbait hook", re.compile(r"(doctors hate|you won['’]t believe|one weird trick|what happens next|exposed)", re.IGNORECASE)),
    ("anonymous insider", re.compile(r"\b(insider reveals|secret lab|leaked memo|whistleblower|they don['’]t want you)\b", re.IGNORECASE)),
    ("miracle/extreme claim", re.compile(r"\b(immortal|cures all|cures every|100% proven|miracle cure|permanently banned)\b", re.IGNORECASE)),
    ("viral prompt", re.compile(r"\b(share this|before it['’]s deleted|going viral|mainstream media won['’]t)\b", re.IGNORECASE)),
]

ATTRIBUTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("named attribution", re.compile(r"\b(according to|said in a statement|spokesperson|officials said|told reporters)\b", re.IGNORECASE)),
    ("reporting verbs", re.compile(r"\b(announced|confirmed|published|approved|reported|cited)\b", re.IGNORECASE)),
    ("date or data reference", re.compile(r"\b(\d{4}|\d+%|monday|tuesday|wednesday|thursday|friday|saturday|sunday|quarter)\b", re.IGNORECASE)),
]


def analyze_style_signals(text: str) -> dict[str, Any]:
    words = re.findall(r"[A-Za-z0-9'’-]+", text)
    word_count = len(words)
    all_caps = [w for w in words if len(w) >= 4 and w.isupper() and any(c.isalpha() for c in w)]
    # Exclude common uppercase acronyms like NASA, NATO, OPEC, FDIC, etc. when counting shouting
    common_acronyms = {"NASA", "NATO", "OPEC", "USDA", "FEMA", "CERN", "FIFA", "UEFA", "WHO", "CDC", "FDA", "FBI", "CIA", "IRS", "BBC", "CNN", "NPR", "USA", "USSR", "COVID", "AIDS", "LGBT", "HTML", "HTTP", "HTTPS"}
    shouting_words = [w for w in all_caps if w not in common_acronyms]
    exclamation_count = text.count("!")
    question_count = text.count("?")
    quote_count = text.count('"') + text.count("“") + text.count("”")

    sensational_hits = [name for name, pat in SENSATIONAL_PATTERNS if pat.search(text)]
    if shouting_words:
        sensational_hits.append(f"all-caps emphasis ({', '.join(shouting_words[:3])})")
    if exclamation_count >= 2:
        sensational_hits.append(f"multiple exclamations ({exclamation_count})")

    attribution_hits = [name for name, pat in ATTRIBUTION_PATTERNS if pat.search(text)]
    if quote_count >= 2:
        attribution_hits.append("direct quotation")

    return {
        "word_count": word_count,
        "short_input": word_count < 8,
        "all_caps_count": len(shouting_words),
        "exclamation_count": exclamation_count,
        "question_count": question_count,
        "sensational_cues": sensational_hits,
        "journalistic_cues": attribution_hits,
    }


def _build_cautions(
    *,
    label: str,
    calibrated_margin: float,
    truncated: bool,
    style_signals: dict[str, Any],
    chunk_disagreement: bool,
    mode: str,
) -> list[dict[str, str]]:
    cautions: list[dict[str, str]] = []

    if style_signals["short_input"]:
        cautions.append({
            "kind": "short_input",
            "title": "Very short input",
            "detail": "Texts under 8 words give BERT very little journalistic context. Short claims can trigger unreliable style guesses.",
        })

    if label == "REAL" and not style_signals["sensational_cues"]:
        cautions.append({
            "kind": "style_bias",
            "title": "Writing style ≠ verified fact",
            "detail": "This BERT classifier learned writing-style cues (not world facts). Plainly written false statements frequently score REAL — always confirm claims with independent sources.",
        })

    if calibrated_margin < 0.24:
        cautions.append({
            "kind": "close_scores",
            "title": "Temperature-adjusted scores are close",
            "detail": "After temperature scaling for Epoch-3 overconfidence, the margin between REAL and FAKE is narrow. Treat this prediction with extra caution.",
        })

    if chunk_disagreement:
        cautions.append({
            "kind": "mixed_sections",
            "title": "Sections gave mixed signals",
            "detail": "Different 128-token sections of this article leaned in opposite directions. Inspect the section breakdown below.",
        })

    if truncated:
        if mode == "deep":
            cautions.append({
                "kind": "truncated",
                "title": "Long article sampled across 6 sections",
                "detail": "Only the first 6 overlapping 128-token sections were scored by BERT to keep local CPU inference fast.",
            })
        else:
            cautions.append({
                "kind": "truncated",
                "title": "Input truncated at 128 tokens",
                "detail": "Standard mode analyzes only the first 128 tokens. Switch to Deep Scan mode to score multiple sections of a long article.",
            })

    return cautions


def _confidence_band(calibrated_margin: float, short_input: bool, chunk_disagreement: bool) -> Literal["high", "moderate", "low", "uncertain"]:
    if chunk_disagreement or calibrated_margin < 0.16:
        return "uncertain"
    if short_input or calibrated_margin < 0.34:
        return "low"
    if calibrated_margin < 0.62:
        return "moderate"
    return "high"


class PredictionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(strict=True, min_length=1, max_length=10000)
    mode: Literal["standard", "deep"] = "standard"

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a headline or short excerpt before analyzing.")
        if re.fullmatch(r"https?://\S+", value, re.IGNORECASE):
            raise ValueError("Use the Article URL tab (or /api/analyze-url) to check a website link.")
        return value


class UrlAnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(strict=True, min_length=4, max_length=2048)
    mode: Literal["standard", "deep"] = "deep"


class ChunkScore(BaseModel):
    index: int
    token_start: int
    token_end: int
    preview: str
    label: Literal["REAL", "FAKE"]
    scores: dict[str, float]
    calibrated_scores: dict[str, float]


class CautionItem(BaseModel):
    kind: str
    title: str
    detail: str


class PredictionOutput(BaseModel):
    label: Literal["REAL", "FAKE"]
    predicted_class: int
    model_score: float
    scores: dict[str, float]
    calibrated_score: float
    calibrated_scores: dict[str, float]
    calibration_temperature: float
    raw_logits: dict[str, float]
    logit_margin: float
    confidence_band: Literal["high", "moderate", "low", "uncertain"]
    analysis_mode: Literal["standard", "deep"]
    truncated: bool
    input_token_count: int
    analyzed_token_count: int
    max_tokens: int
    chunks_analyzed: int
    chunks: list[ChunkScore]
    style_signals: dict[str, Any]
    cautions: list[CautionItem]
    model_version: str


class Predictor:
    def __init__(self, path: Path):
        # A small CPU thread pool avoids oversubscription for single-headline inference.
        torch.set_num_threads(int(os.environ.get("TORCH_NUM_THREADS", "4")))
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            path, local_files_only=True, use_safetensors=True
        )
        self.model.eval()
        self.lock = Lock()
        if self.model.config.num_labels != len(LABELS):
            raise RuntimeError("Expected a two-class fake-news model.")

    def _run_window_ids(self, content_ids: list[int]) -> tuple[torch.Tensor, int]:
        cls_id = self.tokenizer.cls_token_id if self.tokenizer.cls_token_id is not None else 101
        sep_id = self.tokenizer.sep_token_id if self.tokenizer.sep_token_id is not None else 102
        pad_id = self.tokenizer.pad_token_id if self.tokenizer.pad_token_id is not None else 0

        trimmed = content_ids[: MAX_TOKENS - 2]
        seq = [cls_id, *trimmed, sep_id]
        real_len = len(seq)
        pad_len = MAX_TOKENS - real_len

        input_ids = torch.tensor([seq + [pad_id] * pad_len], dtype=torch.long)
        attention_mask = torch.tensor([[1] * real_len + [0] * pad_len], dtype=torch.long)
        token_type_ids = torch.zeros_like(input_ids)

        with torch.inference_mode():
            logits = self.model(
                input_ids=input_ids,
                attention_mask=attention_mask,
                token_type_ids=token_type_ids,
            ).logits[0]
        return logits, real_len

    def _predict_unlocked(self, text: str, mode: Literal["standard", "deep"] = "standard") -> dict[str, Any]:
        original_full = self.tokenizer(text, add_special_tokens=True, truncation=False)
        original_count = len(original_full["input_ids"])
        content_ids: list[int] = self.tokenizer(text, add_special_tokens=False, truncation=False)["input_ids"]

        chunk_results: list[dict[str, Any]] = []
        chunk_logits_list: list[torch.Tensor] = []

        if mode == "standard" or original_count <= MAX_TOKENS:
            enc = self.tokenizer(
                text,
                return_tensors="pt",
                truncation=True,
                max_length=MAX_TOKENS,
                padding="max_length",
            )
            with torch.inference_mode():
                logits = self.model(**enc).logits[0]
            analyzed_count = int(enc["attention_mask"].sum())
            chunk_logits_list.append(logits)

            raw_probs = torch.softmax(logits, dim=-1)
            cal_probs = torch.softmax(logits / CALIBRATION_TEMPERATURE, dim=-1)
            idx = int(raw_probs.argmax())
            preview = self.tokenizer.decode(content_ids[: MAX_TOKENS - 2], skip_special_tokens=True)[:220]
            chunk_results.append({
                "index": 1,
                "token_start": 0,
                "token_end": min(len(content_ids), MAX_TOKENS - 2),
                "preview": preview or text[:220],
                "label": LABELS[idx],
                "scores": {label: float(raw_probs[i]) for i, label in enumerate(LABELS)},
                "calibrated_scores": {label: float(cal_probs[i]) for i, label in enumerate(LABELS)},
            })
            truncated = original_count > MAX_TOKENS
        else:
            window_body = MAX_TOKENS - 2
            starts: list[int] = []
            pos = 0
            while pos < len(content_ids) and len(starts) < DEEP_MAX_CHUNKS:
                starts.append(pos)
                if pos + window_body >= len(content_ids):
                    break
                pos += DEEP_CHUNK_STRIDE

            covered_tokens = 0
            for chunk_idx, start in enumerate(starts, start=1):
                end = min(len(content_ids), start + window_body)
                slice_ids = content_ids[start:end]
                logits, _real_len = self._run_window_ids(slice_ids)
                chunk_logits_list.append(logits)
                covered_tokens = max(covered_tokens, end)

                c_raw = torch.softmax(logits, dim=-1)
                c_cal = torch.softmax(logits / CALIBRATION_TEMPERATURE, dim=-1)
                c_idx = int(c_raw.argmax())
                preview = self.tokenizer.decode(slice_ids, skip_special_tokens=True)[:220]
                chunk_results.append({
                    "index": chunk_idx,
                    "token_start": start,
                    "token_end": end,
                    "preview": preview,
                    "label": LABELS[c_idx],
                    "scores": {label: float(c_raw[i]) for i, label in enumerate(LABELS)},
                    "calibrated_scores": {label: float(c_cal[i]) for i, label in enumerate(LABELS)},
                })

            # Weight chunk 1 (headline + lead) slightly higher (1.35x) than body chunks
            weights = torch.tensor(
                [1.35 if i == 0 else 1.0 for i in range(len(chunk_logits_list))],
                dtype=torch.float32,
            )
            weights = weights / weights.sum()
            stacked = torch.stack(chunk_logits_list, dim=0)
            logits = (stacked * weights.unsqueeze(-1)).sum(dim=0)
            analyzed_count = min(original_count, covered_tokens + 2)
            truncated = covered_tokens < len(content_ids)

        probs = torch.softmax(logits, dim=-1)
        cal_probs = torch.softmax(logits / CALIBRATION_TEMPERATURE, dim=-1)
        index = int(probs.argmax())
        label = LABELS[index]
        logit_margin = float(abs(logits[0] - logits[1]))
        cal_margin = float(abs(cal_probs[0] - cal_probs[1]))

        chunk_labels = {c["label"] for c in chunk_results}
        chunk_disagreement = len(chunk_labels) > 1
        style_signals = analyze_style_signals(text)
        cautions = _build_cautions(
            label=label,
            calibrated_margin=cal_margin,
            truncated=truncated,
            style_signals=style_signals,
            chunk_disagreement=chunk_disagreement,
            mode=mode,
        )
        band = _confidence_band(cal_margin, style_signals["short_input"], chunk_disagreement)

        return {
            "label": label,
            "predicted_class": index,
            "model_score": float(probs[index]),
            "scores": {lbl: float(probs[i]) for i, lbl in enumerate(LABELS)},
            "calibrated_score": float(cal_probs[index]),
            "calibrated_scores": {lbl: float(cal_probs[i]) for i, lbl in enumerate(LABELS)},
            "calibration_temperature": CALIBRATION_TEMPERATURE,
            "raw_logits": {lbl: round(float(logits[i]), 4) for i, lbl in enumerate(LABELS)},
            "logit_margin": round(logit_margin, 4),
            "confidence_band": band,
            "analysis_mode": mode,
            "truncated": truncated,
            "input_token_count": original_count,
            "analyzed_token_count": analyzed_count,
            "max_tokens": MAX_TOKENS,
            "chunks_analyzed": len(chunk_results),
            "chunks": chunk_results,
            "style_signals": style_signals,
            "cautions": cautions,
            "model_version": MODEL_VERSION,
        }

    def predict(self, text: str, mode: Literal["standard", "deep"] = "standard") -> dict[str, Any]:
        if not self.lock.acquire(blocking=False):
            raise HTTPException(429, "The model is busy. Please try again in a moment.")
        try:
            return self._predict_unlocked(text, mode=mode)
        finally:
            self.lock.release()

    def predict_article(
        self,
        *,
        full_text: str,
        headline: str | None = None,
        mode: Literal["standard", "deep"] = "deep",
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        if not self.lock.acquire(blocking=False):
            raise HTTPException(429, "The model is busy. Please try again in a moment.")
        try:
            main_pred = self._predict_unlocked(full_text, mode=mode)
            headline_pred = None
            clean_headline = (headline or "").strip()
            if clean_headline and clean_headline.lower() != full_text.strip().lower():
                headline_pred = self._predict_unlocked(clean_headline, mode="standard")
            return main_pred, headline_pred
        finally:
            self.lock.release()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.predictor = None
    LOGGER.info("Loading local fake-news model")
    # Fail startup if weights/tokenizer cannot load; never silently use demo scores.
    app.state.predictor = Predictor(MODEL_PATH)
    LOGGER.info("Fake-news model ready")
    yield
    app.state.predictor = None


app = FastAPI(title="Signal Check API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, exc: RequestValidationError):
    # Do not echo submitted text in validation errors.
    errors = exc.errors()
    message = "Send a valid JSON payload matching the endpoint requirements."
    if errors and errors[0]["type"] == "value_error":
        message = errors[0]["msg"].removeprefix("Value error, ")
    return JSONResponse(status_code=422, content={"detail": message})


@app.get("/api/health")
def health(request: Request):
    if getattr(request.app.state, "predictor", None) is None:
        raise HTTPException(503, "The model is not ready yet.")
    return {"status": "ready", "model_version": MODEL_VERSION}


@app.get("/api/model-info")
def model_info():
    return {
        "model_version": MODEL_VERSION,
        "architecture": "bert-base-uncased (12 layers, 768 hidden, 2-class sequence classifier)",
        "max_tokens": MAX_TOKENS,
        "calibration_temperature": CALIBRATION_TEMPERATURE,
        "training_summary": {
            "total_cleaned_rows": 57689,
            "train_rows": 46151,
            "val_rows": 11538,
            "class_balance": {"REAL": 30654, "FAKE": 27035},
            "epochs": [
                {"epoch": 1, "train_loss": 0.2126, "val_loss": 0.2190, "accuracy": 0.9165, "precision": 0.9578, "recall": 0.8596, "f1": 0.9060},
                {"epoch": 2, "train_loss": 0.1496, "val_loss": 0.2095, "accuracy": 0.9178, "precision": 0.9481, "recall": 0.8724, "f1": 0.9087},
                {"epoch": 3, "train_loss": 0.0932, "val_loss": 0.3055, "accuracy": 0.9209, "precision": 0.9378, "recall": 0.8901, "f1": 0.9134},
            ],
        },
        "known_limitations": [
            "Writing-style classifier: BERT scores linguistic patterns from training news corpora, not factual truth against real-world knowledge.",
            "REAL bias on neutral prose: Calmly written false statements (without clickbait words) often score REAL; validation FAKE recall (89.01%) trails precision (93.78%).",
            "Fixed temperature adjustment: Validation loss increased from 0.2095 (Epoch 2) to 0.3055 (Epoch 3). Scores are softened with T=2.5, but this fixed adjustment has not been established as reliable probability calibration or real-world confidence.",
            "128-token training window: Standard mode analyzes the first 128 tokens; Deep Scan mode aggregates up to 6 overlapping 128-token windows across full articles.",
        ],
    }


@app.post("/api/predict", response_model=PredictionOutput)
def predict(payload: PredictionInput, request: Request):
    predictor = getattr(request.app.state, "predictor", None)
    if predictor is None:
        raise HTTPException(503, "The model is not ready yet. Please try again.")
    try:
        return predictor.predict(payload.text, mode=payload.mode)
    except HTTPException:
        raise
    except Exception:
        LOGGER.exception("Model inference failed")
        raise HTTPException(500, "The model could not analyze this text. Please try again.") from None


@app.post("/api/analyze-url")
def analyze_url(payload: UrlAnalysisInput, request: Request):
    predictor = getattr(request.app.state, "predictor", None)
    if predictor is None:
        raise HTTPException(503, "The model is not ready yet. Please try again.")

    try:
        article = fetch_article_from_url(payload.url)
    except ArticleFetchError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except Exception:
        LOGGER.exception("Unexpected error fetching article URL")
        raise HTTPException(502, "Could not fetch or parse that article link.") from None

    try:
        prediction, headline_prediction = predictor.predict_article(
            full_text=article["analysis_text"],
            headline=article["title"],
            mode=payload.mode,
        )
    except HTTPException:
        raise
    except Exception:
        LOGGER.exception("Model inference failed on fetched article")
        raise HTTPException(500, "The model could not analyze the extracted article text.") from None

    source_checks = [
        {"label": "HTTPS connection", "passed": bool(article["https"]), "detail": "Encrypted transport" if article["https"] else "Unencrypted HTTP"},
        {"label": "Author byline found", "passed": bool(article["author"]), "detail": article["author"] or "Not listed in page metadata"},
        {"label": "Publish date found", "passed": bool(article["published_at"]), "detail": article["published_at"] or "No structured timestamp"},
        {"label": "Substantial article text extracted", "passed": article["extraction_quality"] == "full" and not article.get("extraction_truncated", False), "detail": f"{article['word_count']} words extracted ({article['extraction_quality'].replace('_', ' ')})"},
    ]

    return {
        "article": {
            "url": article["url"],
            "final_url": article["final_url"],
            "domain": article["domain"],
            "https": article["https"],
            "title": article["title"],
            "description": article["description"],
            "site_name": article["site_name"],
            "author": article["author"],
            "published_at": article["published_at"],
            "image": article["image"],
            "body_preview": article["body_preview"],
            "word_count": article["word_count"],
            "extraction_quality": article["extraction_quality"],
            "extraction_truncated": article.get("extraction_truncated", False),
        },
        "source_checks": source_checks,
        "prediction": prediction,
        "headline_prediction": headline_prediction,
        "analyzed_text": article["analysis_text"],
    }


@app.get("/api/news")
def browse_news(
    category: str = Query("top", max_length=24),
    q: str = Query("", max_length=120),
    refresh: bool = Query(False),
):
    return fetch_news_feed(category=category, query=q, force_refresh=refresh)


# A built frontend can also run on the API origin without Vite or CORS.
FRONTEND_DIST = ROOT / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
