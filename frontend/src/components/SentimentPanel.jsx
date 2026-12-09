import PropTypes from 'prop-types';

const LABEL_BADGE = { positive: 'badge badge-green', negative: 'badge badge-red', neutral: 'badge badge-gray' };
const LABEL_COLOR = { positive: 'var(--green)', negative: 'var(--red)', neutral: 'var(--text-secondary)' };

function formatDate(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

/** Horizontal -1..+1 meter with a marker at the score. */
function ScoreMeter({ score }) {
  const pct = ((Math.max(-1, Math.min(1, score)) + 1) / 2) * 100;
  return (
    <div className="meter" role="img" aria-label={`Sentiment score ${score.toFixed(2)} on a scale from -1 to 1`}>
      <div className="meter-track" />
      <div className="meter-marker" style={{ left: `${pct}%` }} />
      <div className="meter-labels"><span>Negative</span><span>Neutral</span><span>Positive</span></div>
    </div>
  );
}
ScoreMeter.propTypes = { score: PropTypes.number.isRequired };

/** Daily average sentiment as bars above/below a zero line. */
function DailyBars({ daily }) {
  if (!daily?.length) return null;
  const w = 100 / daily.length;
  return (
    <div>
      <div className="form-label" style={{ marginBottom: 6 }}>Daily sentiment</div>
      <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="daily-bars" role="img"
        aria-label="Daily average sentiment">
        <line x1="0" y1="20" x2="100" y2="20" stroke="var(--border)" strokeWidth="0.3" />
        {daily.map((d, i) => {
          const h = Math.abs(d.score) * 18;
          return (
            <rect key={d.date} x={i * w + w * 0.15} width={w * 0.7}
              y={d.score >= 0 ? 20 - h : 20} height={Math.max(h, 0.4)}
              fill={d.score >= 0.2 ? 'var(--green)' : d.score <= -0.2 ? 'var(--red)' : 'var(--text-muted)'}>
              <title>{`${d.date}: ${d.score.toFixed(2)} (${d.count} article${d.count === 1 ? '' : 's'})`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="meter-labels"><span>{formatDate(daily[0].date)}</span><span>{formatDate(daily[daily.length - 1].date)}</span></div>
    </div>
  );
}
DailyBars.propTypes = { daily: PropTypes.array };

const SentimentPanel = ({ company, data, loading, refreshing, error, onRefresh }) => {
  const hasData = data && data.article_count > 0;

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">News &amp; sentiment</div>
          <div className="panel-subtitle">
            Recent coverage of {company.name}{company.ticker ? ` (${company.ticker})` : ''}, scored for its likely impact on the company.
            {data?.refreshed_at && ` Updated ${formatDate(data.refreshed_at)}.`}
          </div>
        </div>
        <button type="button" className="submit-btn" onClick={onRefresh} disabled={refreshing}>
          {refreshing ? 'Fetching news…' : hasData ? 'Refresh news' : 'Fetch news'}
        </button>
      </div>

      {error && <div className="error-banner">{error.message}</div>}
      {loading && !data && <div className="muted-note">Loading…</div>}

      {data && !hasData && !refreshing && (
        <div className="muted-note" style={{ padding: '12px 0' }}>
          No news stored yet. Fetch news to see sentiment. The agent also uses it to answer &quot;should I invest?&quot; style questions.
        </div>
      )}

      {hasData && (
        <>
          <div className="sentiment-grid">
            <div className="stat-card">
              <div className="form-label">Overall</div>
              <div className="stat-value" style={{ color: LABEL_COLOR[data.label] }}>
                {data.label ? data.label[0].toUpperCase() + data.label.slice(1) : '—'}
                <span className="stat-sub">{data.score != null ? ` ${data.score > 0 ? '+' : ''}${data.score.toFixed(2)}` : ''}</span>
              </div>
              {data.score != null && <ScoreMeter score={data.score} />}
              <div className="stat-sub" style={{ marginTop: 6 }}>Recent articles count more (7-day half-life).</div>
            </div>
            <div className="stat-card">
              <div className="form-label">Articles</div>
              <div className="stat-value">{data.article_count}</div>
              <div className="split-bar" aria-label="Positive, neutral and negative article counts">
                {['positive', 'neutral', 'negative'].map((k) => data[k] > 0 && (
                  <div key={k} style={{ flex: data[k], background: LABEL_COLOR[k] }} title={`${data[k]} ${k}`} />
                ))}
              </div>
              <div className="stat-sub">
                {data.positive} positive · {data.neutral} neutral · {data.negative} negative
              </div>
            </div>
            <div className="stat-card"><DailyBars daily={data.daily} /></div>
          </div>

          {data.summary && (
            <div className="themes">
              <div className="form-label">Themes</div>
              <div style={{ whiteSpace: 'pre-wrap', fontSize: 13, color: 'var(--text-secondary)' }}>{data.summary}</div>
            </div>
          )}

          <ul className="news-list">
            {data.articles.map((a) => (
              <li key={a.id} className="news-row">
                <span className={LABEL_BADGE[a.sentiment_label] || 'badge badge-gray'}>{a.sentiment_label || 'unscored'}</span>
                <div style={{ minWidth: 0 }}>
                  <a href={a.url} target="_blank" rel="noopener noreferrer" className="news-title">{a.title}</a>
                  <div className="doc-meta">
                    {[a.source, formatDate(a.published_at)].filter(Boolean).join(' · ')}
                    {a.sentiment_rationale && a.sentiment_rationale !== 'keyword lexicon' ? ` · ${a.sentiment_rationale}` : ''}
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <p className="muted-note" style={{ marginTop: 10 }}>
            Sentiment is an automated reading of headlines, not investment advice.
          </p>
        </>
      )}
    </div>
  );
};

SentimentPanel.propTypes = {
  company: PropTypes.object.isRequired,
  data: PropTypes.object,
  loading: PropTypes.bool,
  refreshing: PropTypes.bool,
  error: PropTypes.object,
  onRefresh: PropTypes.func.isRequired,
};

export default SentimentPanel;
