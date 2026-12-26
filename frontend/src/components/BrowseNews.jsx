import { useEffect, useRef, useState } from 'react'

const CATEGORIES = [
  { id: 'top', label: 'Top Stories' },
  { id: 'world', label: 'World' },
  { id: 'tech', label: 'Tech & Science' },
  { id: 'business', label: 'Business' },
  { id: 'health', label: 'Health' },
]

function formatRelativeDate(iso) {
  if (!iso) return ''
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return iso
  const diffMin = Math.round((Date.now() - parsed.getTime()) / 60000)
  if (diffMin < 1) return 'Just now'
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.round(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  return parsed.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export default function BrowseNews({ apiBase, onScanUrl, onScanText, isBusy, activeScanId }) {
  const [category, setCategory] = useState('top')
  const [query, setQuery] = useState('')
  const [submittedQuery, setSubmittedQuery] = useState('')
  const [feed, setFeed] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refreshTick, setRefreshTick] = useState(0)
  const lastRefreshTick = useRef(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 20000)

    async function load() {
      setLoading(true)
      setError('')
      try {
        const params = new URLSearchParams({ category })
        if (submittedQuery) params.set('q', submittedQuery)
        if (refreshTick !== lastRefreshTick.current) params.set('refresh', 'true')
        lastRefreshTick.current = refreshTick
        const resp = await fetch(`${apiBase}/api/news?${params.toString()}`, {
          signal: controller.signal,
        })
        if (!resp.ok) {
          throw new Error('Could not load the news desk feed. Make sure the backend API is running.')
        }
        const data = await resp.json()
        if (active) setFeed(data)
      } catch (err) {
        if (active && (timedOut || err.name !== 'AbortError')) {
          setError(timedOut ? 'The news desk timed out. Refresh to try again.' : err.message || 'Unable to load news feed.')
        }
      } finally {
        clearTimeout(timer)
        if (active) setLoading(false)
      }
    }

    load()
    return () => {
      active = false
      clearTimeout(timer)
      controller.abort()
    }
  }, [apiBase, category, submittedQuery, refreshTick])

  function handleSearch(event) {
    event.preventDefault()
    setSubmittedQuery(query.trim())
  }

  return (
    <div className="browse-desk">
      <div className="browse-toolbar">
        <div className="category-strip" role="group" aria-label="News categories">
          {CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              className={`cat-pill${category === cat.id ? ' is-active' : ''}`}
              aria-pressed={category === cat.id}
              onClick={() => {
                setCategory(cat.id)
              }}
            >
              {cat.label}
            </button>
          ))}
        </div>

        <form className="browse-search" onSubmit={handleSearch}>
          <label htmlFor="news-filter" className="sr-only">
            Filter news stories
          </label>
          <input
            id="news-filter"
            type="search"
            maxLength={120}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              if (!e.target.value.trim()) setSubmittedQuery('')
            }}
            placeholder="Filter headlines or outlets…"
          />
          <button type="submit" className="btn-subtle">
            Filter
          </button>
          <button
            type="button"
            className="btn-subtle"
            onClick={() => setRefreshTick((n) => n + 1)}
            disabled={loading}
            title="Refresh feeds"
          >
            ↻ Refresh
          </button>
        </form>
      </div>

      {!loading && !error && feed && (
        <div className="feed-meta-bar">
          <span className={`feed-mode-badge ${feed.source_mode === 'live' ? 'is-live' : 'is-offline'}`}>
            <span className="dot" aria-hidden="true" />
            {feed.source_mode === 'live'
              ? `${feed.cached ? 'Cached RSS' : 'Live RSS'} · ${feed.sources?.join(', ')}`
              : 'Offline Sample Library (no live internet reach)'}
          </span>
          <span className="feed-count">
            {feed.total} {feed.total === 1 ? 'story' : 'stories'}
          </span>
        </div>
      )}

      {error && (
        <div className="inline-alert is-error" role="alert">
          <strong>News desk unavailable:</strong> {error}
        </div>
      )}

      {loading && (
        <div className="news-grid" aria-busy="true" aria-label="Loading stories">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="news-skeleton">
              <div className="skel-line skel-sm" />
              <div className="skel-line skel-lg" />
              <div className="skel-line skel-md" />
            </div>
          ))}
        </div>
      )}

      {!loading && !error && feed?.items?.length === 0 && (
        <div className="empty-feed">
          <p>No stories matched “{submittedQuery}”. Clear the filter or pick another desk.</p>
          <button
            type="button"
            className="btn-subtle"
            onClick={() => {
              setQuery('')
              setSubmittedQuery('')
            }}
          >
            Clear filter
          </button>
        </div>
      )}

      {!loading && !error && feed?.items?.length > 0 && (
        <div className="news-grid">
          {feed.items.map((story) => {
            const scanningThis = isBusy && activeScanId === story.id
            const combinedText = story.summary ? `${story.title}. ${story.summary}` : story.title
            return (
              <article key={story.id} className="news-card">
                {story.image && (
                  <img
                    src={story.image}
                    alt=""
                    loading="lazy"
                    referrerPolicy="no-referrer"
                    onError={(e) => {
                      e.currentTarget.style.display = 'none'
                    }}
                  />
                )}
                <header>
                  <div className="news-kicker">
                    <span className="news-source">{story.source}</span>
                    {story.published_at && (
                      <time dateTime={story.published_at}>{formatRelativeDate(story.published_at)}</time>
                    )}
                  </div>
                  <h3>
                    {story.url ? (
                      <a href={story.url} target="_blank" rel="noopener noreferrer">
                        {story.title}
                      </a>
                    ) : (
                      story.title
                    )}
                  </h3>
                </header>
                {story.summary && <p className="news-summary">{story.summary}</p>}
                <footer>
                  {story.url ? (
                    <>
                      <button
                        type="button"
                        className="btn-card-primary"
                        disabled={isBusy}
                        onClick={() => onScanUrl(story.url, story.id)}
                      >
                        {scanningThis ? 'Scanning article…' : 'Scan full article'}
                      </button>
                      <button
                        type="button"
                        className="btn-card-secondary"
                        disabled={isBusy}
                        onClick={() => onScanText(combinedText, story.id, story.title)}
                      >
                        Quick scan
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn-card-primary"
                      disabled={isBusy}
                      onClick={() => onScanText(combinedText, story.id, story.title)}
                    >
                      {scanningThis ? 'Scanning…' : 'Check with model'}
                    </button>
                  )}
                </footer>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
