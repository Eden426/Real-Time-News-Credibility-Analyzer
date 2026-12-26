import { useEffect, useState } from 'react'
import SignalGauge, { formatPercent } from './SignalGauge.jsx'

const BAND_LABELS = {
  high: 'Strong style signal',
  moderate: 'Moderate style signal',
  low: 'Low certainty',
  uncertain: 'Uncertain / Split signal',
}

function buildFactCheckLinks(headline) {
  const q = encodeURIComponent((headline || '').slice(0, 140).trim())
  return [
    { label: 'Google Fact Check', href: `https://toolbox.google.com/factcheck/explorer/search/${q}` },
    { label: 'Reuters', href: `https://www.reuters.com/site-search/?query=${q}` },
    { label: 'AP News', href: `https://apnews.com/search?q=${q}` },
    { label: 'Snopes', href: `https://www.snopes.com/?s=${q}` },
    { label: 'Google News', href: `https://news.google.com/search?q=${q}` },
  ]
}


function explainCaution(caution, mode) {
  const guidance = {
    short_input: ['Not much context to go on', 'Try adding more of the article. Very short claims can produce unreliable results.'],
    style_bias: ['Writing style does not establish truth', 'A false claim can sound like professional reporting. Confirm the claim with independent sources.'],
    close_scores: ['The result is close', 'The writing patterns do not strongly favor either result. Treat this prediction with extra caution.'],
    mixed_sections: ['Different sections tell different stories', 'Parts of this article produced different signals. Review the section breakdown below.'],
    truncated: ['Only part of this story was analyzed', mode === 'deep' ? 'This scan covered up to six overlapping sections, starting at the beginning. Text beyond those sections was not analyzed.' : 'Quick scan covers only the opening text. Choose Deep scan to explore more of the article.'],
  }
  const [title, detail] = guidance[caution.kind] || [caution.title, caution.detail]
  return { ...caution, title, detail }
}

export default function ResultPanel({
  state,
  payload,
  error,
  submittedText,
  onRetry,
  onEditInTextLab,
  onRerunMode,
}) {
  const [scoreView, setScoreView] = useState('calibrated')
  const [copied, setCopied] = useState('')
  const [showRawText, setShowRawText] = useState(false)

  useEffect(() => {
    setCopied('')
    setShowRawText(false)
    setScoreView('calibrated')
  }, [payload])

  const prediction = payload?.prediction
  const article = payload?.article || null
  const headlinePrediction = payload?.headline_prediction || null
  const sourceChecks = payload?.source_checks || []

  const activeScores = prediction
    ? scoreView === 'calibrated' && prediction.calibrated_scores
      ? prediction.calibrated_scores
      : prediction.scores
    : null

  const realScore = activeScores?.REAL ?? 0.5
  const fakeScore = activeScores?.FAKE ?? 0.5
  const adjustedScores = prediction?.calibrated_scores || prediction?.scores
  const isUncertain = prediction && (prediction.confidence_band === 'uncertain' || Math.abs(adjustedScores.REAL - adjustedScores.FAKE) < 0.18)
  const verdictTone = !prediction
    ? 'idle'
    : isUncertain
      ? 'uncertain'
      : prediction.label === 'FAKE'
        ? 'fake'
        : 'real'

  const querySeed = article?.title || submittedText.split(/[.!?\n]/)[0] || submittedText
  const factLinks = prediction ? buildFactCheckLinks(querySeed) : []

  async function copyReport() {
    if (!prediction) return
    const lines = [
      `Signal Check Report`,
      `Predicted class: ${prediction.label} (${BAND_LABELS[prediction.confidence_band] || prediction.confidence_band})`,
      `${scoreView === 'calibrated' ? 'Temperature-adjusted' : 'Raw'} writing-pattern scores: REAL ${formatPercent(realScore)} | FAKE ${formatPercent(fakeScore)}`,
      `Scan: ${prediction.analysis_mode === 'deep' ? 'Deep scan' : 'Quick scan'}`,
      `Coverage: ${prediction.analyzed_token_count} of ${prediction.input_token_count} tokens`,
      article?.final_url ? `Source URL: ${article.final_url}` : null,
      `Excerpt: ${querySeed.slice(0, 240)}`,
      `Note: This automated prediction reflects writing patterns, not verified facts.`,
    ].filter(Boolean)
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      setCopied('Report copied')
    } catch {
      setCopied('Copy unavailable')
    }
  }

  return (
    <section className="panel result-panel" aria-labelledby="result-heading" aria-busy={state === 'loading'}>
      <div className="panel-head">
        <div>
          <p className="eyebrow">YOUR NEXT PERSPECTIVE</p>
          <h2 id="result-heading">The signal report</h2>
        </div>

      </div>

      <div aria-live="polite" aria-atomic="true">
        {state === 'idle' && (
          <div className="idle-stage">
            <div className="report-illustration" aria-hidden="true"><div className="report-sheet"><span className="sheet-symbol">&#10023;</span><i /><i /><i /><div className="sheet-bars"><b /><b /><b /><b /><b /><b /><b /></div></div><span className="report-orbit" /></div>
            <h3>Your perspective starts here.</h3>
            <p>
              Your report will bring together writing patterns, model scores, and ways to check the bigger picture.
            </p>
            <div className="report-features"><span>Section analysis</span><span>Writing patterns</span><span>Source exploration</span></div><div className="report-footnote"><span aria-hidden="true">&#9432;</span> A model prediction is a starting point, not a fact check.</div>
          </div>
        )}

        {state === 'loading' && (
          <div className="loading-stage">
            <div className="scan-bar" aria-hidden="true" />
            <div className="loading-row">
              <span className="spinner" aria-hidden="true" />
              <div>
                <h3>Taking a closer look...</h3>
                <p>Reading your story and checking patterns across the selected sections.</p>
              </div>
            </div>
          </div>
        )}

        {state === 'error' && (
          <div className="error-stage" role="alert">
            <h3>Could not complete scan</h3>
            <p>{error}</p>
            <div className="result-actions">
              <button type="button" className="btn-primary-sm" onClick={onRetry}>
                Try again
              </button>
              <button type="button" className="btn-subtle" onClick={onEditInTextLab}>
                Paste text instead
              </button>
            </div>
          </div>
        )}

        {state === 'success' && prediction && (
          <div className="report-body">
            {/* Hero Verdict + SVG Gauge */}
            <div className={`verdict-banner tone-${verdictTone}`}>
              <div className="verdict-copy">
                <span className="verdict-pill">
                  {BAND_LABELS[prediction.confidence_band] || prediction.confidence_band}
                </span>
                <h3>
                  {isUncertain
                    ? `Split Lean · ${prediction.label}`
                    : `Predicted ${prediction.label}`}
                </h3>
                <p className="verdict-sub">
                  {prediction.analysis_mode === 'deep'
                    ? `Deep scan across ${prediction.chunks_analyzed} sections`
                    : `Quick scan of the opening text`}
                </p>

              </div>

              <SignalGauge
                realScore={realScore}
                fakeScore={fakeScore}
                label={prediction.label}
                isUncertain={isUncertain}
                scoreView={scoreView}
              />
            </div>

            {/* Dual score bars */}
            <div className="score-toggle" role="group" aria-label="Score display">
              <button type="button" className={scoreView === 'calibrated' ? 'is-active' : ''} aria-pressed={scoreView === 'calibrated'} onClick={() => setScoreView('calibrated')}>Adjusted</button>
              <button type="button" className={scoreView === 'raw' ? 'is-active' : ''} aria-pressed={scoreView === 'raw'} onClick={() => setScoreView('raw')}>Raw</button>
            </div>
            <div className="score-bars">
              {['REAL', 'FAKE'].map((lbl) => {
                const val = activeScores[lbl]
                return (
                  <div className="score-row" key={lbl}>
                    <div className="score-row-top">
                      <span className={`lbl-tag tag-${lbl.toLowerCase()}`}>{lbl}</span>
                      <span className="score-nums">
                        <strong>{formatPercent(val)}</strong>
                      </span>
                    </div>
                    <div className="bar-track" aria-hidden="true">
                      <div
                        className={`bar-fill fill-${lbl.toLowerCase()}`}
                        style={{ width: `${val * 100}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
            <p className="cue-disclaimer">
              Scores are softened with a fixed temperature adjustment because the final training epoch showed increased validation loss. This adjustment has not been established as reliable probability calibration; scores describe this model’s output, not the chance a claim is true.
            </p>
            <p className="cue-disclaimer">
              Token coverage: {prediction.analyzed_token_count} of {prediction.input_token_count} ({formatPercent(prediction.analyzed_token_count / Math.max(1, prediction.input_token_count))}){prediction.truncated ? ' · Remaining tokens were not scored.' : ' · All submitted tokens covered.'}
            </p>

            {/* Cautions / Blind-spot notices */}
            {prediction.cautions?.length > 0 && (
              <div className="caution-stack">
                {prediction.cautions.map((c) => explainCaution(c, prediction.analysis_mode)).map((c) => (
                  <div key={c.kind} className={`caution-card kind-${c.kind}`}>
                    <strong>{c.title}</strong>
                    <p>{c.detail}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Extracted Article Metadata (URL mode) */}
            {article && (
              <div className="extracted-box">
                <div className="box-header">
                  <h4>Extracted article</h4>
                  <a href={article.final_url} target="_blank" rel="noopener noreferrer" className="ext-link">
                    Open original ↗
                  </a>
                </div>
                <div className="extracted-card">
                  {article.image && (
                    <img
                      src={article.image}
                      alt=""
                      className="extracted-thumb"
                      referrerPolicy="no-referrer"
                      onError={(e) => {
                        e.currentTarget.style.display = 'none'
                      }}
                    />
                  )}
                  <div className="extracted-meta">
                    <span className="extracted-domain">
                      {article.site_name} · {article.domain}
                    </span>
                    <h5>{article.title}</h5>
                    {article.description && <p>{article.description}</p>}
                  </div>
                </div>
                {article.extraction_truncated && <p className="cue-disclaimer">The extraction reached its text limit. Additional article text may be missing.</p>}
                {sourceChecks.length > 0 && (
                  <div className="source-checks">
                    {sourceChecks.map((chk) => (
                      <div key={chk.label} className={`check-chip ${chk.passed ? 'is-ok' : 'is-warn'}`} title={chk.detail}>
                        <span aria-hidden="true">{chk.passed ? '✓' : '•'}</span>
                        <span>{chk.label}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Headline vs Full Body comparison (URL mode) */}
            {headlinePrediction && (
              <div className="compare-box">
                <div className="box-header">
                  <h4>Headline vs. Extracted Article</h4>
                  {headlinePrediction.label !== prediction.label && (
                    <span className="divergence-pill">Divergent signals</span>
                  )}
                </div>
                <div className="compare-grid">
                  <div className="compare-cell">
                    <span className="cell-kicker">Headline only</span>
                    <div className="cell-val">
                      <span className={`mini-verdict v-${headlinePrediction.label.toLowerCase()}`}>
                        {headlinePrediction.label}
                      </span>
                      <strong>
                        {formatPercent(
                          scoreView === 'calibrated'
                            ? headlinePrediction.calibrated_score
                            : headlinePrediction.model_score,
                        )}
                      </strong>
                    </div>
                  </div>
                  <div className="compare-cell">
                    <span className="cell-kicker">Extracted article ({prediction.chunks_analyzed} sect.)</span>
                    <div className="cell-val">
                      <span className={`mini-verdict v-${prediction.label.toLowerCase()}`}>
                        {prediction.label}
                      </span>
                      <strong>
                        {formatPercent(
                          scoreView === 'calibrated' ? prediction.calibrated_score : prediction.model_score,
                        )}
                      </strong>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Multi-section chunk heatmap */}
            {prediction.chunks?.length > 1 && (
              <div className="chunks-box">
                <div className="box-header">
                  <h4>Section-by-section scan</h4>
                  <span className="mono-small">{prediction.chunks.length} sections analyzed</span>
                </div>
                <div className="heatmap-strip" aria-label="Section classification strip">
                  {prediction.chunks.map((ch) => {
                    const chScores = scoreView === 'calibrated' ? ch.calibrated_scores : ch.scores
                    const fakePct = Math.round(chScores.FAKE * 100)
                    return (
                      <div
                        key={ch.index}
                        className={`heat-cell is-${ch.label.toLowerCase()}`}
                        title={`Section ${ch.index}: ${ch.label} (FAKE ${fakePct}%)`}
                      >
                        <span>S{ch.index}</span>
                        <small>{ch.label}</small>
                      </div>
                    )
                  })}
                </div>
                <details className="chunks-details">
                  <summary>Inspect section text &amp; scores</summary>
                  <div className="chunk-list">
                    {prediction.chunks.map((ch) => {
                      const chScores = scoreView === 'calibrated' ? ch.calibrated_scores : ch.scores
                      return (
                        <div key={ch.index} className="chunk-item">
                          <div className="chunk-top">
                            <span className="mono-small">
                              Section {ch.index}
                            </span>
                            <span className={`mini-verdict v-${ch.label.toLowerCase()}`}>
                              {ch.label} {formatPercent(Math.max(chScores.REAL, chScores.FAKE))}
                            </span>
                          </div>
                          <p>{ch.preview}…</p>
                        </div>
                      )
                    })}
                  </div>
                </details>
              </div>
            )}

            {/* Deterministic Writing-Style Pattern Signals */}
            {prediction.style_signals && (
              <div className="signals-box">
                <div className="box-header">
                  <h4>Text style cues</h4>
                  <span className="cue-disclaimer">Detected wording patterns, not evidence of truth</span>
                </div>
                <div className="cue-chips">
                  <span className="cue-pill is-neutral">{prediction.style_signals.word_count} words</span>
                  {prediction.style_signals.sensational_cues?.map((cue) => (
                    <span key={cue} className="cue-pill is-sensational">
                      ⚑ {cue}
                    </span>
                  ))}
                  {prediction.style_signals.journalistic_cues?.map((cue) => (
                    <span key={cue} className="cue-pill is-journalistic">
                      ✦ {cue}
                    </span>
                  ))}
                  {prediction.style_signals.sensational_cues?.length === 0 &&
                    prediction.style_signals.journalistic_cues?.length === 0 && (
                      <span className="cue-pill is-neutral">Neutral phrasing · no strong lexical cues</span>
                    )}
                </div>
              </div>
            )}

            {/* One-Click Fact Verification Links */}
            <div className="verify-box">
              <div className="box-header">
                <h4>Cross-check the actual facts</h4>
                <span className="cue-disclaimer">Opens external news &amp; fact-checkers</span>
              </div>
              <div className="verify-links">
                {factLinks.map((lnk) => (
                  <a key={lnk.label} href={lnk.href} target="_blank" rel="noopener noreferrer" className="verify-pill">
                    {lnk.label} ↗
                  </a>
                ))}
              </div>
            </div>

            {/* Submitted text preview */}
            <div className="analyzed-preview">
              <button
                type="button"
                className="text-toggle"
                onClick={() => setShowRawText((v) => !v)}
                aria-expanded={showRawText}
              >
                {showRawText ? 'Hide submitted text ▴' : 'View submitted text ▾'}
              </button>
              {showRawText && <p className="analyzed-text-body">{submittedText}</p>}
            </div>

            {/* Footer actions */}
            <div className="result-actions">
              <button type="button" className="btn-subtle" onClick={onEditInTextLab}>
                Edit text
              </button>
              <button
                type="button"
                className="btn-subtle"
                onClick={() =>
                  onRerunMode(prediction.analysis_mode === 'deep' ? 'standard' : 'deep')
                }
              >
                Re-run as {prediction.analysis_mode === 'deep' ? 'Quick scan' : 'Deep scan'}
              </button>
              <button type="button" className="btn-subtle" onClick={copyReport}>
                {copied || 'Copy report'}
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
