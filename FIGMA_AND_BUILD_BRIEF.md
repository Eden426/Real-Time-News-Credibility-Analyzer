# Fake News Detector: design and build brief

## Product goal
Help someone paste an English news headline or short excerpt and inspect a trained BERT model's classification. Present the result as a model prediction, with a clear explanation of its limits.

## Model inspection
- Model path: `fake_news_model/best_fake_news_model`.
- BERT sequence classifier: 12 layers, hidden size 768, two output classes.
- Weights: `model.safetensors`, 437,958,624 bytes. Tokenizer JSON and config are present.
- Notebook inference mapping: 0 = REAL, 1 = FAKE. Confirm against the original dataset label documentation before release; config does not explicitly name the classes.
- Training preprocessing: uncased tokenization, padding and truncation to 128 tokens, including special tokens. Tokenizer capacity of 512 does not change the training input length.
- Notebook records 57,689 cleaned rows; 46,151 training and 11,538 validation examples, three epochs, roughly 35 minutes.
- Saved validation metrics: accuracy 92.09%, precision 93.78%, recall 89.01%, F1 91.34%. These are recorded results, not independently reproduced evaluation.
- No separate held-out test evaluation or dataset provenance is included. Random stratified splitting is shown; duplicate or source leakage has not been assessed.
- The folder is named best_fake_news_model, but the notebook saves the final model without enabling best-checkpoint loading.
- Config records Transformers 5.12.1. Select and pin dependencies after local compatibility testing rather than blindly upgrading production.
- Local offline smoke inference succeeded with installed PyTorch 2.10.0+cpu and Transformers 4.57.6 using AutoTokenizer and AutoModelForSequenceClassification. The notebook's coffee-immortality example predicted FAKE (99.984% model score); its Senate example predicted REAL (99.986%). These two checks establish basic loading/inference compatibility, not independent model quality.

## MVP user flow
1. Open Analyze, with a brief explanation and English-language scope.
2. Paste a headline or short excerpt, or choose a sample that is visibly marked as a demo.
3. Select Analyze text. Disable repeat submission while loading and retain the input.
4. Backend validates input, tokenizes, runs inference, and returns class scores plus truncation metadata.
5. Show Predicted FAKE or Predicted REAL, model score, both class scores, and the submitted text.
6. If input exceeded the model limit, show that only the first 128 tokens, including special tokens, were processed. Offer editing and reanalysis.
7. Show verification guidance: check the original source, date, and independent reporting. Do not imply the app has performed those checks.
8. Allow Edit text, Analyze another, and optional Copy result.

No login is needed for this MVP. History, accounts, URL extraction, file uploads, batch analysis, and external fact checking are future scope.

## Figma screens and states
| Screen | Content and interactions |
| --- | --- |
| Analyze | App name, Analyze/About navigation, headline, short description, labeled multiline input, sample chips, Analyze text button, model-limit helper text |
| Loading | Existing input, progress indicator, Analyzing text label; no fabricated percentage or promised runtime |
| Result: predicted FAKE | Text and icon badge, model score, two-class score bars, input preview, limitations notice, edit/reset actions |
| Result: predicted REAL | Same layout; avoid a verified badge or wording that asserts factual truth |
| Close scores | Same binary prediction with a visible message that the class scores are close; do not present uncertainty as a separately trained class |
| Input error | Empty/whitespace or over server input limit; inline explanation and correction action |
| Service error | Model unavailable, timeout, or server error; preserve input and offer retry |
| About model | Recorded validation metrics, training/validation counts, preprocessing, known limits, distinction between prediction and fact verification |

Design desktop at 1440px and mobile at 390px. Use a calm, readable interface, accessible contrast, visible keyboard focus, text alongside color, and screen-reader announcements for loading and results. Keep the result immediately below the form on mobile. Use neutral styling for model scores; reserve strong colors for class identification without suggesting certification.

Suggested copy:
- Heading: "Check a news headline"
- Description: "See how a trained machine-learning model classifies your text."
- Input label: "Headline or short news excerpt"
- Helper: "English text. The model processes up to 128 tokens, including special tokens. Longer text is truncated."
- Result label: "Model prediction: FAKE" / "Model prediction: REAL"
- Score helper: "This score describes the model's output. It is not a verified probability that the claim is true or false."
- Limitations: "This model recognizes patterns learned from its training data. It does not check live news or verify sources."

Do not design generated explanations, highlighted suspicious words, citations, or source credibility scores as existing model features. This classifier returns logits, not evidence or reasoning.

## Copy-paste prompt for Figma
Design a responsive web app called Fake News Detector for people checking English news headlines and short excerpts. Create desktop (1440px) and mobile (390px) frames and a clickable prototype. The main flow is: paste text -> Analyze text -> loading -> model prediction -> edit or analyze another. Include empty, filled, loading, predicted FAKE, predicted REAL, close class scores, truncated input, validation error, and service error states. Include an About model screen with recorded validation metrics: accuracy 92.09%, precision 93.78%, recall 89.01%, F1 91.34%, clearly labeled validation results. Results must show a prediction label, model score, both class scores, original input, and a clear limitation that the model does not verify facts or consult sources. Explain that input is limited to the first 128 tokens including special tokens. Use a calm, accessible visual style with clear typography, generous spacing, visible focus states, and badges with text plus icons. Keep the form and results in one continuous flow. Create reusable input, button, badge, score-bar, notice, and error components. No authentication, URL checker, upload flow, fabricated citations, or AI-generated reasoning in this MVP.

## Proposed full-stack structure
Frontend: React with TypeScript and Vite. Backend: Python FastAPI with PyTorch and Transformers. This is a proposed implementation, not an existing application.

```text
React interface
    -> POST /api/predict {text}
FastAPI input validation
    -> tokenizer (max_length=128)
    -> BERT in eval mode under torch.inference_mode()
    -> softmax and class mapping
    -> response with scores and truncation metadata
React result view
```

Load model and tokenizer once during server startup using local files. Keep weights on the backend. Match training preprocessing and explicitly define class names. Use an input size limit before tokenization, bounded inference concurrency, and clear timeout/error handling. Avoid logging submitted text by default. No database is needed until persistent history or accounts are requested.

### API contract
`POST /api/predict`, request:
```json
{"text":"A news headline to analyze"}
```
Example response shape (scores are illustrative):
```json
{
  "label": "FAKE",
  "predicted_class": 1,
  "model_score": 0.91,
  "scores": {"REAL": 0.09, "FAKE": 0.91},
  "truncated": false,
  "input_token_count": 15,
  "max_tokens": 128,
  "model_version": "bert-fake-news-v1"
}
```
Count original input tokens including special tokens before truncation. Add a readiness endpoint that reports ready only after successful model loading. Return consistent errors for invalid input, oversized requests, and unavailable inference.

## Build sequence and acceptance
1. Confirm model/tokenizer load offline; run repeatable smoke predictions. Document dependency versions and verify class labels.
2. Complete and select the Figma design using this feature scope.
3. Implement inference API and verify empty input, normal text, truncation, deterministic repeated inference, and failure responses.
4. Implement responsive frontend and wire all designed states to real API behavior.
5. Validate the model on independent examples and inspect false positives/negatives before making broader accuracy claims. Assess dataset duplication and source leakage when data becomes available.
6. Package and deploy after measuring startup time, memory, and CPU inference latency. Choose hosting capacity from those measurements.
