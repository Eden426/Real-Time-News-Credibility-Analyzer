export function formatPercent(value) {
  const scaled = Math.max(0, Math.min(100, (Number(value) || 0) * 100))
  const digits = scaled >= 99.95 ? 3 : 1
  return `${scaled.toFixed(digits)}%`
}

export default function SignalGauge({ realScore, fakeScore, label, confidenceBand, scoreView }) {
  // Position from 0 (100% REAL, left) to 1 (100% FAKE, right)
  const fakeRatio = Math.max(0, Math.min(1, Number(fakeScore) || 0))
  const angleDeg = -90 + fakeRatio * 180
  const isUncertain = confidenceBand === 'uncertain' || Math.abs(realScore - fakeScore) < 0.18
  const accent = isUncertain ? '#b87616' : label === 'FAKE' ? '#c2482c' : '#1f7a53'
  const dominantScore = Math.max(realScore, fakeScore)

  return (
    <div className="gauge-wrap" role="img" aria-label={`Signal gauge: ${label} at ${formatPercent(dominantScore)} (temperature-adjusted model score)`}>
      <svg viewBox="0 0 260 146" className="gauge-svg" aria-hidden="true">
        <defs>
          <linearGradient id="signal-spectrum" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#1f7a53" />
            <stop offset="42%" stopColor="#6aa887" />
            <stop offset="50%" stopColor="#d59d3a" />
            <stop offset="58%" stopColor="#d87f5a" />
            <stop offset="100%" stopColor="#c2482c" />
          </linearGradient>
        </defs>

        {/* Background arc track */}
        <path
          d="M 24 126 A 106 106 0 0 1 236 126"
          fill="none"
          stroke="#e5ebe3"
          strokeWidth="16"
          strokeLinecap="round"
        />

        {/* Spectrum arc */}
        <path
          d="M 24 126 A 106 106 0 0 1 236 126"
          fill="none"
          stroke="url(#signal-spectrum)"
          strokeWidth="16"
          strokeLinecap="round"
          opacity="0.92"
        />

        {/* Tick marks */}
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const rad = Math.PI * (1 - t)
          const x1 = 130 + Math.cos(rad) * 86
          const y1 = 126 - Math.sin(rad) * 86
          const x2 = 130 + Math.cos(rad) * 94
          const y2 = 126 - Math.sin(rad) * 94
          return (
            <line
              key={t}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke="#6a7b73"
              strokeWidth={t === 0.5 ? '2' : '1.25'}
              opacity={t === 0.5 ? '0.8' : '0.45'}
            />
          )
        })}

        {/* Animated needle */}
        <g
          className="gauge-needle"
          style={{
            transform: `rotate(${angleDeg}deg)`,
            transformOrigin: '130px 126px',
          }}
        >
          <polygon points="126.5,126 130,36 133.5,126" fill="#14231d" />
          <circle cx="130" cy="126" r="8.5" fill="#14231d" />
          <circle cx="130" cy="126" r="3.5" fill={accent} />
        </g>

        {/* Axis labels */}
        <text x="22" y="143" fontSize="10" fontWeight="700" fill="#1f7a53" letterSpacing="0.06em">
          REAL
        </text>
        <text x="130" y="143" fontSize="9.5" fontWeight="600" fill="#6a7b73" textAnchor="middle" letterSpacing="0.06em">
          SPLIT
        </text>
        <text x="238" y="143" fontSize="10" fontWeight="700" fill="#c2482c" textAnchor="end" letterSpacing="0.06em">
          FAKE
        </text>
      </svg>

      <div className="gauge-readout">
        <span className="gauge-score" style={{ color: accent }}>
          {formatPercent(dominantScore)}
        </span>
        <span className="gauge-caption">
          Writing-pattern score
        </span>
      </div>
    </div>
  )
}
