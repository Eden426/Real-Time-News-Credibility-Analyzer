import { useEffect, useRef, useState } from 'react'
import BrowseNews from './components/BrowseNews.jsx'
import VerificationGuide from './components/VerificationGuide.jsx'
import ResultPanel from './components/ResultPanel.jsx'
import { formatPercent } from './components/SignalGauge.jsx'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')

const TABS = [
  { id: 'url', label: 'Article Link', hint: 'Fetch & scan any news URL' },
  { id: 'browse', label: 'Browse News', hint: 'Live headlines desk' },
  { id: 'text', label: 'Paste Text', hint: 'Headline or full excerpt' },
]

const SAMPLE_LAB = [
  {
    id: 'journalism',
    tag: 'Wire Journalism',
    text: 'US Senate passes annual defense spending bill after lengthy debate over procurement oversight and regional base funding.',
  },
  {
    id: 'clickbait',
    tag: 'Sensational Clickbait',
    text: 'SHOCKING: Scientists confirm drinking coffee makes you immortal and doctors hate this secret miracle trick!',
  },
  {
    id: 'blindspot',
    tag: 'Blind-Spot Test',
    text: 'World Health Organization bans drinking water on Mondays according to an internal agency announcement.',
  },
  {
    id: 'longform',
    tag: 'Long Multi-Section',
    text:
      'City transit planners released a comprehensive five-year modernization proposal on Tuesday following public workshops across six neighborhoods. ' +
      'The report outlines signal upgrades, dedicated bus corridors, and accessible station platforms intended to shorten peak commute times by up to twelve minutes. ' +
      'Municipal finance officers stated that capital funding would come from a combination of regional infrastructure grants and phased municipal bonds rather than fare increases. ' +
      'Community groups welcomed the extended evening service hours while requesting clearer construction timelines and small-business mitigation funds along main commercial avenues. ' +
      'Engineers expect preliminary environmental reviews to conclude before next spring, with final council voting scheduled for the autumn legislative session.',
  },
]

const URL_REGEX = /^https?:\/\/\S+$/i

export default function App() {
  const [activeTab, setActiveTab] = useState('url')
  const [urlInput, setUrlInput] = useState('')
  const [textInput, setTextInput] = useState('')
  const [mode, setMode] = useState('deep')

  const [health, setHealth] = useState({ status: 'checking', version: '' })
  const [state, setState] = useState('idle')
  const [payload, setPayload] = useState(null)
  const [error, setError] = useState('')
  const [validation, setValidation] = useState('')
  const [submittedText, setSubmittedText] = useState('')
  const [lastRequest, setLastRequest] = useState(null)
  const [activeScanId, setActiveScanId] = useState(null)
  const [history, setHistory] = useState([])

  const requestRef = useRef(null)
  const tabRefs = useRef({})
  const resultAnchorRef = useRef(null)
  const textAreaRef = useRef(null)
  const urlFieldRef = useRef(null)

  useEffect(() => {
    let active = true
    let controller
    let checking = false
    async function checkHealth() {
      if (checking) return
      checking = true
      controller = new AbortController()
      const timer = setTimeout(() => controller.abort(), 5000)
      try {
        const resp = await fetch(`${API_BASE}/api/health`, { signal: controller.signal })
        if (!resp.ok) throw new Error('not ready')
        const data = await resp.json()
        if (active) setHealth({ status: 'ready', version: data.model_version || 'bert-fake-news-v1' })
      } catch {
        if (active) setHealth({ status: 'offline', version: '' })
      } finally {
        clearTimeout(timer)
        checking = false
      }
    }
    checkHealth()
    const interval = setInterval(checkHealth, 15000)
    return () => {
      active = false
      clearInterval(interval)
      controller?.abort()
      requestRef.current?.abort()
    }
  }, [])

  function pushHistory(entry) {
    setHistory((prev) => [entry, ...prev.filter((item) => item.id !== entry.id)].slice(0, 8))
  }

  function scrollToResultOnNarrow() {
    if (window.innerWidth <= 1040) {
      resultAnchorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  async function runTextAnalysis(rawText, { selectedMode = mode, scanId = null, sourceKind = 'text', displayTitle = '' } = {}) {
    const value = rawText.trim()
    setValidation('')
    if (!value) {
      setValidation('Enter a news headline or article excerpt before scanning.')
      textAreaRef.current?.focus()
      return
    }
    if (value.length > 10000) {
      setValidation('Your text exceeds 10,000 characters. Trim it slightly and try again.')
      textAreaRef.current?.focus()
      return
    }
    if (URL_REGEX.test(value)) {
      setUrlInput(value)
      setActiveTab('url')
      runUrlAnalysis(value, { selectedMode })
      return
    }

    requestRef.current?.abort()
    const controller = new AbortController()
    requestRef.current = controller

    setState('loading')
    setError('')
    setPayload(null)
    setSubmittedText(value)
    setActiveScanId(scanId)
    const request = { kind: 'text', value, mode: selectedMode, displayTitle, sourceKind, scanId }
    setLastRequest(request)
    scrollToResultOnNarrow()

    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 35000)

    try {
      const response = await fetch(`${API_BASE}/api/predict`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: value, mode: selectedMode }),
        signal: controller.signal,
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(
          typeof body?.detail === 'string'
            ? body.detail
            : response.status === 429
              ? 'Another scan is in progress. Try again in a moment.'
              : 'The analysis API is unavailable. Check that the backend server is running.',
        )
      }
      const data = await response.json()
      if (requestRef.current !== controller) return

      const wrapped = { prediction: data, article: null, headline_prediction: null, source_checks: [] }
      setPayload(wrapped)
      setState('success')
      setHealth((h) => ({ ...h, status: 'ready' }))
      pushHistory({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        sourceKind,
        title: displayTitle || value.slice(0, 96),
        submittedText: value,
        payload: wrapped,
        request,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      })
    } catch (err) {
      if (requestRef.current !== controller || (controller.signal.aborted && !timedOut)) return
      setError(
        timedOut
          ? 'The analysis timed out. Try Quick scan or retry.'
          : err.message === 'Failed to fetch'
            ? 'Could not reach the Signal Check backend. Start uvicorn on port 8000 and retry.'
            : err.message,
      )
      setState('error')
    } finally {
      clearTimeout(timer)
      if (requestRef.current === controller) setActiveScanId(null)
    }
  }

  async function runUrlAnalysis(rawUrl, { selectedMode = mode, scanId = null, sourceKind = 'url' } = {}) {
    const cleaned = rawUrl.trim()
    setValidation('')
    if (!cleaned) {
      setValidation('Paste a public news article link (for example, https://www.bbc.com/news/...).')
      urlFieldRef.current?.focus()
      return
    }

    requestRef.current?.abort()
    const controller = new AbortController()
    requestRef.current = controller

    setState('loading')
    setError('')
    setPayload(null)
    setSubmittedText(cleaned)
    setActiveScanId(scanId)
    const request = { kind: 'url', value: cleaned, mode: selectedMode, sourceKind, scanId }
    setLastRequest(request)
    scrollToResultOnNarrow()

    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 35000)

    try {
      const response = await fetch(`${API_BASE}/api/analyze-url`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: cleaned, mode: selectedMode }),
        signal: controller.signal,
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(
          typeof body?.detail === 'string'
            ? body.detail
            : 'Could not fetch and analyze that article URL. Try pasting the article text directly.',
        )
      }
      const data = await response.json()
      if (requestRef.current !== controller) return

      setPayload(data)
      setSubmittedText(data.analyzed_text || data.article?.title || cleaned)
      setState('success')
      setHealth((h) => ({ ...h, status: 'ready' }))
      pushHistory({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        sourceKind,
        title: data.article?.title || cleaned,
        domain: data.article?.domain || '',
        submittedText: data.analyzed_text || cleaned,
        payload: data,
        request,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      })
    } catch (err) {
      if (requestRef.current !== controller || (controller.signal.aborted && !timedOut)) return
      setError(
        timedOut
          ? 'Fetching and scoring the article timed out. The site may be slow — try pasting the text directly.'
          : err.message === 'Failed to fetch'
            ? 'Could not reach the Signal Check backend. Start uvicorn on port 8000 and retry.'
            : err.message,
      )
      setState('error')
    } finally {
      clearTimeout(timer)
      if (requestRef.current === controller) setActiveScanId(null)
    }
  }

  function handleTabKeyDown(event, index) {
    let next = index
    if (event.key === 'ArrowRight') next = (index + 1) % TABS.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + TABS.length) % TABS.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = TABS.length - 1
    else return

    event.preventDefault()
    const nextTab = TABS[next]
    setActiveTab(nextTab.id)
    setValidation('')
    tabRefs.current[nextTab.id]?.focus()
  }

  async function pasteFromClipboard() {
    try {
      const clip = await navigator.clipboard.readText()
      if (clip) {
        setUrlInput(clip.trim())
        setValidation('')
      }
    } catch {
      urlFieldRef.current?.focus()
    }
  }

  function handleRetry() {
    if (!lastRequest) return
    if (lastRequest.kind === 'url') {
      runUrlAnalysis(lastRequest.value, { ...lastRequest, selectedMode: lastRequest.mode })
    } else {
      runTextAnalysis(lastRequest.value, {
        ...lastRequest,
        selectedMode: lastRequest.mode,
      })
    }
  }

  function handleRerunMode(nextMode) {
    setMode(nextMode)
    if (!lastRequest) return
    if (lastRequest.kind === 'url') {
      runUrlAnalysis(lastRequest.value, { ...lastRequest, selectedMode: nextMode })
    } else {
      runTextAnalysis(lastRequest.value, {
        ...lastRequest,
        selectedMode: nextMode,
      })
    }
  }

  function handleEditInTextLab() {
    if (submittedText && !URL_REGEX.test(submittedText)) {
      setTextInput(submittedText)
    }
    setActiveTab('text')
    setValidation('')
    setTimeout(() => textAreaRef.current?.focus(), 60)
  }

  const textLooksLikeUrl = URL_REGEX.test(textInput.trim())
  const wordCount = textInput.trim() ? textInput.trim().split(/\s+/).length : 0

  return (
    <div className="app-shell">
      {/* Editorial Masthead */}
      <header className="masthead">
        <div className="masthead-rings" aria-hidden="true">
          <i />
          <i />
          <i />
          <i />
        </div>
        <div className="container masthead-inner">
          <div className="masthead-top">
            <a
              className="brand"
              href="#top"
              onClick={(e) => {
                e.preventDefault()
                requestRef.current?.abort()
                requestRef.current = null
                setActiveScanId(null)
                setLastRequest(null)
                setState('idle')
                setPayload(null)
                setError('')
                setValidation('')
              }}
            >
              <span className="brand-mark" aria-hidden="true">
                S
              </span>
              <span className="brand-text">
                <strong>Signal Check</strong>
                <small>A little clarity in a noisy world</small>
              </span>
            </a>

            <nav className="header-nav" aria-label="Main navigation"><a href="#workspace">Analyze</a><a href="#diag-heading">How to verify <span aria-hidden="true">&#8599;</span></a></nav>
            <div className={`health-pill is-${health.status}`} role="status">
              <span className="pulse-dot" aria-hidden="true" />
              {health.status === 'ready'
                ? `Ready to analyze`
                : health.status === 'checking'
                  ? 'Connecting...'
                  : 'Analysis unavailable'}
            </div>
          </div>

          <div className="masthead-hero">
            <div className="hero-copy">
              <p className="edition-kicker">YOUR NEWS. A CLEARER PERSPECTIVE.</p>
              <h1>
                Read between<br /> <em>the headlines.</em>
              </h1>
              <p className="hero-lead">A clearer perspective starts with a closer look. Explore the patterns behind a story before you pass it on.</p>
            </div>

            <div className="hero-note"><span className="note-icon" aria-hidden="true">&#10023;</span><p>A second look.<br /><strong>A better perspective.</strong></p><span className="note-caption">News analysis, with context.</span></div>
          </div>
        </div>
      </header>

      {/* Main Studio Workspace */}
      <main id="workspace" className="container studio-main">
        <div className="workspace-heading"><div><p className="eyebrow">THE ANALYSIS DESK</p><h2>What’s making headlines?</h2></div><span>English language · News analysis</span></div>
        <div className="studio-grid">
          {/* Left Column: Input Studio */}
          <section className="panel input-panel" aria-label="Story input studio">
            <div className="input-heading"><span className="step-number">01</span><div><h2>Start with a story</h2><p>Choose how you want to explore the news.</p></div></div>
            <div className="studio-tabs" role="tablist" aria-label="Input method">
              {TABS.map((tab, idx) => (
                <button
                  key={tab.id}
                  ref={(el) => {
                    tabRefs.current[tab.id] = el
                  }}
                  type="button"
                  role="tab"
                  id={`tab-${tab.id}`}
                  aria-controls={`panel-${tab.id}`}
                  aria-selected={activeTab === tab.id}
                  tabIndex={activeTab === tab.id ? 0 : -1}
                  className="studio-tab"
                  onClick={() => {
                    setActiveTab(tab.id)
                    setValidation('')
                  }}
                  onKeyDown={(e) => handleTabKeyDown(e, idx)}
                >
                  <span className="tab-title"><span className="tab-icon" aria-hidden="true">{tab.id === 'url' ? '↗' : tab.id === 'browse' ? '▦' : '≡'}</span>{tab.label}</span>
                  <span className="tab-hint">{tab.hint}</span>
                </button>
              ))}
            </div>

            {/* Mode Selector (shared by URL, Browse, and Text) */}
            <fieldset className="mode-fieldset">
              <legend>Choose your scan</legend>
              <div className="mode-cards">
                <label className="mode-card">
                  <input
                    type="radio"
                    name="scan-mode"
                    value="deep"
                    checked={mode === 'deep'}
                    onChange={() => setMode('deep')}
                  />
                  <div>
                    <strong>Deep scan</strong>
                    <span>A closer look across up to 6 sections</span>
                  </div>
                </label>

                <label className="mode-card">
                  <input
                    type="radio"
                    name="scan-mode"
                    value="standard"
                    checked={mode === 'standard'}
                    onChange={() => setMode('standard')}
                  />
                  <div>
                    <strong>Quick scan</strong>
                    <span>A quick look at the opening of your text</span>
                  </div>
                </label>
              </div>
            </fieldset>

            {/* Panel 1: Article URL */}
            <div id="panel-url" role="tabpanel" aria-labelledby="tab-url" hidden={activeTab !== 'url'} className="tab-panel">
              <div className="tab-panel-inner">
                <form
                  className="studio-form"
                  onSubmit={(e) => {
                    e.preventDefault()
                    runUrlAnalysis(urlInput)
                  }}
                  noValidate
                >
                  <label htmlFor="article-url" className="field-label">
                    News article link
                  </label>
                  <div className="url-input-row">
                    <input
                      ref={urlFieldRef}
                      id="article-url"
                      type="url"
                      value={urlInput}
                      onChange={(e) => {
                        setUrlInput(e.target.value)
                        setValidation('')
                      }}
                      placeholder="https://www.bbc.com/news/articles/..."
                      aria-invalid={!!validation}
                    />
                    <button type="button" className="btn-paste" onClick={pasteFromClipboard}>
                      Paste
                    </button>
                  </div>
                  <p className="field-help">
                    Paste a public article URL. We’ll extract the story and analyze its writing patterns.
                  </p>

                  {validation && activeTab === 'url' && (
                    <p className="inline-alert is-error" role="alert">
                      {validation}
                    </p>
                  )}

                  <div className="form-actions">
                    <button type="submit" className="btn-primary" disabled={state === 'loading'}>
                      {state === 'loading' ? 'Fetching & scanning…' : 'Analyze article'}
                    </button>
                    {urlInput && (
                      <button
                        type="button"
                        className="btn-subtle"
                        onClick={() => {
                          setUrlInput('')
                          setValidation('')
                          urlFieldRef.current?.focus()
                        }}
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </form>

                <div className="quick-callout">
                  <div>
                    <strong>Don’t have a link handy?</strong>
                    <p>Switch to the Live News Desk to browse real articles from BBC, NPR, Guardian &amp; NASA and scan them in one click.</p>
                  </div>
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={() => setActiveTab('browse')}
                  >
                    Open News Desk →
                  </button>
                </div>
              </div>
            </div>

            {/* Panel 2: Browse Live News */}
            <div id="panel-browse" role="tabpanel" aria-labelledby="tab-browse" hidden={activeTab !== 'browse'} className="tab-panel">
              <div className="tab-panel-inner">
                <BrowseNews
                  apiBase={API_BASE}
                  isBusy={state === 'loading'}
                  activeScanId={activeScanId}
                  onScanUrl={(url, storyId) => {
                    setUrlInput(url)
                    runUrlAnalysis(url, { selectedMode: mode, scanId: storyId, sourceKind: 'browse' })
                  }}
                  onScanText={(combined, storyId, title) => {
                    setTextInput(combined)
                    runTextAnalysis(combined, {
                      selectedMode: 'standard',
                      scanId: storyId,
                      sourceKind: 'browse',
                      displayTitle: title,
                    })
                  }}
                />
              </div>
            </div>

            {/* Panel 3: Paste Text */}
            <div id="panel-text" role="tabpanel" aria-labelledby="tab-text" hidden={activeTab !== 'text'} className="tab-panel">
              <div className="tab-panel-inner">
                <form
                  className="studio-form"
                  onSubmit={(e) => {
                    e.preventDefault()
                    runTextAnalysis(textInput)
                  }}
                  noValidate
                >
                  <div className="label-row">
                    <label htmlFor="story-text" className="field-label">
                      Headline or article text
                    </label>
                    <span className={`char-meta ${textInput.length > 10000 ? 'is-over' : ''}`}>
                      {wordCount} words · {textInput.length.toLocaleString()} / 10,000 chars
                    </span>
                  </div>

                  <textarea
                    ref={textAreaRef}
                    id="story-text"
                    value={textInput}
                    onChange={(e) => {
                      setTextInput(e.target.value)
                      setValidation('')
                    }}
                    placeholder="Paste a headline, social claim, or full news article…"
                    aria-invalid={!!validation}
                  />

                  {textLooksLikeUrl && (
                    <div className="url-detect-banner">
                      <span>Detected a website link in the text box.</span>
                      <button
                        type="button"
                        className="btn-card-primary"
                        onClick={() => {
                          const target = textInput.trim()
                          setUrlInput(target)
                          setActiveTab('url')
                          runUrlAnalysis(target)
                        }}
                      >
                        Fetch &amp; scan URL →
                      </button>
                    </div>
                  )}

                  {validation && activeTab === 'text' && (
                    <p className="inline-alert is-error" role="alert">
                      {validation}
                    </p>
                  )}

                  <div className="sample-lab">
                    <span className="sample-lab-title">Test lab presets:</span>
                    <div className="sample-chips">
                      {SAMPLE_LAB.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className="sample-chip"
                          onClick={() => {
                            setTextInput(item.text)
                            setValidation('')
                            textAreaRef.current?.focus()
                          }}
                        >
                          {item.tag}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="form-actions">
                    <button type="submit" className="btn-primary" disabled={state === 'loading'}>
                      {state === 'loading' ? 'Analyzing your story...' : 'Analyze text'}
                    </button>
                    {textInput && (
                      <button
                        type="button"
                        className="btn-subtle"
                        onClick={() => {
                          setTextInput('')
                          setValidation('')
                          textAreaRef.current?.focus()
                        }}
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </form>
              </div>
            </div>
          </section>

          {/* Right Column: Forensic Result Stage */}
          <div ref={resultAnchorRef} className="result-column">
            <ResultPanel
              state={state}
              payload={payload}
              error={error}
              submittedText={submittedText}
              onRetry={handleRetry}
              onEditInTextLab={handleEditInTextLab}
              onRerunMode={handleRerunMode}
            />
          </div>
        </div>

        {/* Session History Strip */}
        {history.length > 0 && (
          <section className="history-strip" aria-labelledby="history-heading">
            <div className="history-head">
              <h2 id="history-heading">Session scan log</h2>
              <button type="button" className="text-toggle" onClick={() => setHistory([])}>
                Clear log
              </button>
            </div>
            <div className="history-cards">
              {history.map((item) => {
                const pred = item.payload.prediction
                return (
                  <button
                    key={item.id}
                    type="button"
                    className="history-card"
                    onClick={() => {
                      requestRef.current?.abort()
                      requestRef.current = null
                      setActiveScanId(null)
                      setLastRequest(item.request)
                      setMode(item.request.mode)
                      setPayload(item.payload)
                      setSubmittedText(item.submittedText)
                      setState('success')
                      setError('')
                      scrollToResultOnNarrow()
                    }}
                  >
                    <div className="history-top">
                      <span className={`mini-verdict v-${pred.label.toLowerCase()}`}>
                        {pred.label} {formatPercent(pred.calibrated_score)}
                      </span>
                      <span className="history-time">
                        {item.sourceKind.toUpperCase()} · {item.timestamp}
                      </span>
                    </div>
                    <p>{item.title}</p>
                    {item.domain && <small>{item.domain}</small>}
                  </button>
                )
              })}
            </div>
          </section>
        )}

        {/* Model Audit & Transparency Panel */}
        <VerificationGuide />
      </main>

      <footer className="site-footer">
        <div className="container footer-inner">
          <p>
            <strong>Signal Check</strong> helps you look closer before you share. Automated predictions are a starting point, not proof.
          </p>
        </div>
      </footer>
    </div>
  )
}
