# Signal Check product and delivery plan

Updated December 26, 2026. The project is reconciled with GitHub and published on `feature/real-time-credibility-analyzer` in `https://github.com/Eden426/Real-Time-News-Credibility-Analyzer.git`.

## What the app should do

Help readers inspect how a trained English-language news classifier scores text, then guide them toward independent verification. A REAL/FAKE model prediction must never be presented as proof of factual truth.

1. **Paste text:** accept a headline or article excerpt, validate input, and offer Quick or Deep scan. Quick uses the first 128 tokens; Deep combines up to six overlapping windows. Show the actual coverage and any omitted text clearly.
2. **Scan an article link:** fetch a public HTTP/HTTPS article, extract readable text and metadata, and compare headline and article predictions. Explain extraction failures and preserve the submitted URL for retry.
3. **Browse news:** show categorized RSS headlines with search and scan actions. Distinguish live, cached, and offline sample content and show source links and available publication dates.
4. **Explain the result:** show the prediction, both class scores, submitted text, coverage, section disagreement, and model limitations. Label deterministic writing-style cues as heuristics rather than evidence or model reasoning.
5. **Support verification:** link to the original article and external fact-check searches. Explain that opening a search is not an automatic fact check. Keep the existing session history limited and transparent.
6. **Handle failure well:** preserve input during loading, timeout, model unavailability, invalid input, and fetch errors; provide useful retry actions. Support mobile layouts, keyboard navigation, and accessible status announcements.

## Current implementation

React/Vite frontend and FastAPI backend already contain the three input flows, model inference, section scores, RSS fetching, article extraction, and session history. Local model weights and tokenizer files are present. The original build brief describes an earlier, smaller MVP; the backend and frontend READMEs describe the expanded implementation.

All 21 backend tests, the backend lint check, and the frontend production build have passed locally. A live HTTPS fetch from `example.com` also confirmed that the validated-address connection preserves TLS identity. The gap review restored score selection and token coverage, fixed history reruns and news quick scans, added health and feed timeouts, distinguished cached news, disclosed extraction limits, and strengthened URL and download validation. Regression tests cover malformed URLs, validated-address connections, redirect blocking, RSS cache metadata, and response and extraction limits. The existing design QA document records browser verification as blocked; rendered desktop and mobile interactions still need verification.

## Delivery order

### 1. Reconcile with the remote — complete

- Obtain the repository URL and determine its default branch and history.
- Fetch into an isolated checkout within the workspace and compare it with these local files before integrating changes.
- Preserve local work and resolve differences explicitly; avoid overwriting either version blindly.
- Check model artifact handling before any push: the local weight file is approximately 438 MB, so review the remote's artifact or Git LFS convention.

The local and remote histories have been combined on the feature branch, and the 438 MB model has been uploaded with Git LFS.

### 2. Establish a working baseline

- Run the existing backend tests and frontend production build after reconciliation.
- Exercise real text and URL scans with the backend running; verify that RSS fallback content is clearly labeled.
- Verify all major loading, error, and retry states at desktop and mobile widths, including keyboard use.

Done when verified behavior and remaining defects are recorded with reproducible steps.

### 3. Correct result interpretation

- Confirm class mapping against the original dataset documentation.
- Treat `T=2.5` as a fixed score adjustment unless evidence shows it was fitted and evaluated on suitable held-out data. Softening scores alone does not establish statistical calibration.
- Label the recorded 92.09% accuracy as historical validation accuracy, not current real-world accuracy.
- Describe Deep scanning as bounded window aggregation; disclose incomplete article coverage and avoid implying it was independently validated for full articles.
- Test calmly written false claims and other known blind spots, recording failures without claiming those examples establish overall quality.

Done when result copy and model documentation accurately distinguish classifier scores, measured performance, heuristics, and verified evidence.

### 4. Prepare a deployable release

- Review article-fetch restrictions across DNS resolution and redirects, response-size limits, and timeouts.
- Measure startup time, CPU inference latency, memory use, and concurrency behavior using the actual model.
- Document environment configuration, local setup, artifact delivery, and readiness checks.
- Choose hosting capacity from measurements and repeat the main user flows in the target environment before release.

Done when the app can start reliably from documented instructions and the tested environment supports its measured resource needs.

## Defer until the baseline is reliable

Accounts, persistent history, uploads, batch processing, automated evidence retrieval, and new model training. Any future factual-verification feature needs a separate evidence and citation workflow rather than stronger claims about classifier output.
