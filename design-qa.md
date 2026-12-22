# Signal Check design QA

final result: blocked

## Reference and implementation

- Source: Figma file `uzx92q7GQ6iCxM1wEg92ZU`, desktop frame `25:3` (1440 × 880 CSS px) and mobile frame `25:59` (390 × 803 CSS px).
- Source evidence: design-context responses with rendered screenshots; the mobile reference was inspected at 390 × 803 pixels.
- Implementation: `frontend/src/App.jsx` and `frontend/src/index.css`, intended local URL `http://localhost:5173/`.
- Implementation screenshot: unavailable. The browser tool returned “The browser access host is unavailable.”
- Target states: empty, loading, predicted FAKE, predicted REAL, close scores, truncated input, invalid/oversized input, unavailable service, timeout.
- Viewport/density normalization, full-view comparison, and focused comparison: blocked because no browser-rendered implementation screenshot could be captured.

## Verification

- `npm run build`: passed, Vite 6.4.6.
- Browser interactions and console errors: not verified, due to browser access blocker.
- Desktop and mobile layout, keyboard interactions, score display, copy action, and all demo scenarios still require browser verification.

## Fidelity surfaces

- Typography: source specifies Inter and Instrument Serif; implemented with Google Fonts and system fallbacks. Actual font loading and wrapping are unverified.
- Layout: responsive two-column desktop and single-column mobile, source container sizes, panel padding/radii, and header overlap implemented. Rendered geometry is unverified.
- Colors: source green/cream/white palette implemented as CSS tokens, with semantic result and error colors. Rendered contrast is unverified.
- Assets: Figma decorative-ring download failed due to network restrictions. User explicitly authorized recreation, so the rings use CSS. No temporary asset URLs are used at runtime.
- Content: result explanations replaced by actual classifier outputs and general verification guidance. Input-limit helper, model limitations, About details, and demo controls are intentional scope additions.

## Checklist to unblock

1. Open the local app at 1440px and 390px widths and capture it.
2. Compare the same empty state to the corresponding Figma source at equal density.
3. Exercise every demo scenario and input validation; inspect keyboard focus and overflow.
4. Check the console and verify the real API error behavior. Live successful inference requires a backend.
5. Fix any P0/P1/P2 issues and repeat comparison before marking visual QA passed.
