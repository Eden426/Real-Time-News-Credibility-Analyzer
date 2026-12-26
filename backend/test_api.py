from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.news_fetcher import (
    ArticleFetchError,
    extract_article_from_html,
    fetch_article_from_url,
    fetch_news_feed,
    validate_public_url,
)


@pytest.fixture(scope="module")
def client():
    # These tests load the real local weights once; no mocked predictions.
    with TestClient(app) as session:
        yield session


def test_ready(client):
    assert client.get("/api/health").json()["status"] == "ready"


@pytest.mark.parametrize("text,label", [
    ("scientists confirm drinking coffee makes you immortal doctors hate this", "FAKE"),
    ("us senate passes annual defense spending bill after lengthy debate", "REAL"),
])
def test_real_model_predictions(client, text, label):
    response = client.post("/api/predict", json={"text": text})
    assert response.status_code == 200
    data = response.json()
    assert data["label"] == label
    assert sum(data["scores"].values()) == pytest.approx(1, abs=1e-6)
    assert sum(data["calibrated_scores"].values()) == pytest.approx(1, abs=1e-6)
    assert data["model_score"] == data["scores"][label]
    assert data["calibrated_score"] == data["calibrated_scores"][label]
    # Temperature scaling (T=2.5) softens extreme overconfidence compared to raw softmax.
    assert data["calibrated_score"] < data["model_score"]
    assert data["truncated"] is False
    assert data["predicted_class"] == (1 if label == "FAKE" else 0)
    assert client.post("/api/predict", json={"text": text}).json() == data


def test_token_truncation(client):
    data = client.post("/api/predict", json={"text": "transport policy " * 200}).json()
    assert data["truncated"] is True
    assert data["input_token_count"] > 128
    assert data["analyzed_token_count"] == 128


def test_deep_mode_multi_chunk(client):
    long_text = (
        "City officials published a detailed commuter rail expansion budget on Tuesday after public hearings. "
        * 25
    )
    response = client.post("/api/predict", json={"text": long_text, "mode": "deep"})
    assert response.status_code == 200
    data = response.json()
    assert data["analysis_mode"] == "deep"
    assert data["chunks_analyzed"] >= 2
    assert len(data["chunks"]) == data["chunks_analyzed"]
    assert data["analyzed_token_count"] > 128


@pytest.mark.parametrize("payload", [{}, {"text": ""}, {"text": "   "}, {"text": 123}, {"text": "a" * 10001}, {"text": "https://example.com/news"}])
def test_invalid_input(client, payload):
    assert client.post("/api/predict", json=payload).status_code == 422


def test_ssrf_url_blocking(client):
    for bad_url in [
        "http://127.0.0.1/secret",
        "http://localhost:8000/api/health",
        "http://192.168.1.1/admin",
        "http://10.0.0.1/internal",
        "ftp://example.com/news",
        "https://example.com:invalid/news",
        "https://[::1]/news",
        "https://example.com\\@127.0.0.1/news",
    ]:
        with pytest.raises(ArticleFetchError):
            validate_public_url(bad_url, resolve_dns=False)
        resp = client.post("/api/analyze-url", json={"url": bad_url})
        assert resp.status_code == 422


def test_article_fetch_pins_address_and_checks_redirects():
    responses = []

    def transport(request):
        responses.append(request)
        return httpx.Response(302, headers={"location": "https://private.example/news"})

    real_client = httpx.Client
    with (
        patch("backend.news_fetcher.httpx.Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(transport), **kwargs)),
        patch("backend.news_fetcher.socket.getaddrinfo", side_effect=[[(None, None, None, None, ("93.184.216.34", 443))], [(None, None, None, None, ("127.0.0.1", 443))]]),
        pytest.raises(ArticleFetchError) as error,
    ):
        fetch_article_from_url("https://public.example/news")

    assert error.value.status_code == 422
    assert len(responses) == 1
    assert responses[0].url.host == "93.184.216.34"
    assert responses[0].headers["Host"] == "public.example"
    assert responses[0].extensions["sni_hostname"] == "public.example"


def test_feed_cache_distinguishes_cached_and_fresh_results():
    story = {"title": "Example headline", "summary": "Example summary", "source": "Sample", "published_at": ""}
    with patch("backend.news_fetcher._FEED_CACHE", {}), patch("backend.news_fetcher._fetch_single_rss", return_value=[story]) as fetch:
        fresh = fetch_news_feed("top")
        cached = fetch_news_feed("top", query="headline")
        refreshed = fetch_news_feed("top", force_refresh=True)
    assert fresh["cached"] is False
    assert cached["cached"] is True
    assert cached["total"] == 1
    assert refreshed["cached"] is False
    assert fetch.call_count == 8


def test_article_download_rejects_oversized_response():
    real_client = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * 100))
    with (
        patch("backend.news_fetcher.MAX_RESPONSE_BYTES", 50),
        patch("backend.news_fetcher._resolve_public_ips", return_value=["93.184.216.34"]),
        patch("backend.news_fetcher.httpx.Client", side_effect=lambda **kwargs: real_client(transport=transport, **kwargs)),
        pytest.raises(ArticleFetchError) as error,
    ):
        fetch_article_from_url("https://public.example/news")
    assert error.value.status_code == 422
    assert "size limit" in str(error.value)


def test_article_extraction_discloses_truncation():
    article = extract_article_from_html(
        "<h1>Regional rail expansion</h1><article><p>" + "Regional rail expansion details. " * 400 + "</p></article>",
        "https://public.example/news",
    )
    assert article["extraction_truncated"] is True
    assert len(article["analysis_text"]) == 10000


def test_html_article_extraction():
    html = """
    <html>
      <head>
        <title>Fallback Title</title>
        <meta property="og:title" content="Senate approves regional rail bill" />
        <meta property="og:site_name" content="Metro Chronicle" />
        <meta name="author" content="Jordan Lee" />
        <meta property="article:published_time" content="2026-12-01T14:00:00Z" />
      </head>
      <body>
        <nav><p>Subscribe to our newsletter for daily updates and breaking alerts right now.</p></nav>
        <article>
          <h1>Senate approves regional rail bill</h1>
          <p>Lawmakers voted Tuesday to approve a five-year commuter rail modernization package covering four metropolitan corridors.</p>
          <p>Transportation officials said construction on station accessibility upgrades will begin next spring after final engineering reviews.</p>
        </article>
      </body>
    </html>
    """
    extracted = extract_article_from_html(html, "https://metrochronicle.example/rail-bill")
    assert extracted["title"] == "Senate approves regional rail bill"
    assert extracted["site_name"] == "Metro Chronicle"
    assert extracted["author"] == "Jordan Lee"
    assert extracted["domain"] == "metrochronicle.example"
    assert "commuter rail modernization" in extracted["analysis_text"]
    assert "newsletter" not in extracted["analysis_text"].lower()


def test_analyze_url_endpoint_with_real_model(client):
    fake_article = {
        "url": "https://news.example/coffee",
        "final_url": "https://news.example/coffee",
        "domain": "news.example",
        "https": True,
        "title": "Scientists confirm drinking coffee makes you immortal doctors hate this",
        "description": "Viral claim about immortality",
        "site_name": "Viral Example",
        "author": "",
        "published_at": "",
        "image": "",
        "body_preview": "Scientists confirm drinking coffee makes you immortal doctors hate this.",
        "analysis_text": "Scientists confirm drinking coffee makes you immortal doctors hate this. Anonymous insiders reveal shocking secret!",
        "word_count": 16,
        "extraction_quality": "partial",
    }
    with patch("backend.main.fetch_article_from_url", return_value=fake_article):
        resp = client.post("/api/analyze-url", json={"url": "https://news.example/coffee", "mode": "deep"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["prediction"]["label"] == "FAKE"
    assert data["headline_prediction"]["label"] == "FAKE"
    assert data["article"]["domain"] == "news.example"
    assert len(data["source_checks"]) == 4


def test_model_info_and_news_endpoints(client):
    info = client.get("/api/model-info")
    assert info.status_code == 200
    assert info.json()["calibration_temperature"] == 2.5

    news = client.get("/api/news?category=top")
    assert news.status_code == 200
    payload = news.json()
    assert payload["category"] == "top"
    assert len(payload["items"]) >= 1


def test_busy_model(client):
    with app.state.predictor.lock:
        assert client.post("/api/predict", json={"text": "A headline"}).status_code == 429


def test_model_unavailable(client):
    predictor = app.state.predictor
    try:
        app.state.predictor = None
        assert client.get("/api/health").status_code == 503
        assert client.post("/api/predict", json={"text": "A headline"}).status_code == 503
    finally:
        app.state.predictor = predictor
