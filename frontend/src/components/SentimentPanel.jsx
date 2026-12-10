import { useState } from 'react';
import PropTypes from 'prop-types';
import { capitalize, formatDate, formatRelative, formatScore, sentimentTone } from '../lib/format';
import AnswerText from './AnswerText';
import { IconAlert, IconExternal, IconNews, IconRefresh } from './Icons';

const BADGE = { positive: 'badge badge-green', negative: 'badge badge-red', neutral: 'badge badge-gray' };
const COLOR = { positive: 'var(--pos)', negative: 'var(--neg)', neutral: 'var(--neutral-line)' };

/** Horizontal −1…+1 meter with a marker at the score. */
function ScoreMeter({ score }) {
  const pct = ((Math.max(-1, Math.min(1, score)) + 1) / 2) * 100;
  return (
    <div className="meter" role="img" aria-label={`Sentiment score ${formatScore(score)} on a scale from −1 to +1`}>
      <div className="meter-track" />
      <div className="meter-marker" style={{ left: `${pct}%` }} />
      <div className="meter-labels"><span>−1 Negative</span><span>0</span><span>Positive +1</span></div>
    </div>
  );
}
ScoreMeter.propTypes = { score: PropTypes.number.isRequired };

/** Daily average sentiment as bars around a zero line. */
function Trend({ daily }) {
  if (!daily?.length) return <p className="muted-note" style={{ marginTop: 10 }}>Not enough dated articles for a trend.</p>;
  if (daily.length < 2) {
    const d = daily[0];
    return (
      <>
        <div className={`sent-score tone-${sentimentTone(d.score)}`}>{formatScore(d.score)}</div>
        <div className="sent-label tone-neutral">{formatDate(d.date)} · {d.count} article{d.count === 1 ? '' : 's'}</div>
        <p className="kpi-sub" style={{ marginTop: 10 }}>
          All dated coverage is from one day. A daily trend appears once articles span several days.
        </p>
      </>
    );
  }
  const W = 300;
  const H = 96;
  const mid = H / 2;
  const slot = W / daily.length;
  const bw = Math.max(2, Math.min(18, slot * 0.6));
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="trend-chart" role="img"
        aria-label={`Daily average sentiment from ${formatDate(daily[0].date)} to ${formatDate(daily[daily.length - 1].date)}`}>
        <line x1="0" x2={W} y1={mid} y2={mid} stroke="var(--border-strong)" strokeDasharray="3 3" />
        {daily.map((d, i) => {
          const h = Math.max(1.5, Math.abs(d.score) * (mid - 4));
          const tone = sentimentTone(d.score);
          return (
            <rect key={d.date} x={i * slot + (slot - bw) / 2} width={bw} rx="1.5"
              y={d.score >= 0 ? mid - h : mid} height={h}
              fill={tone === 'neutral' ? 'var(--text-3)' : COLOR[tone]}>
              <title>{`${formatDate(d.date)}: ${formatScore(d.score)} (${d.count} article${d.count === 1 ? '' : 's'})`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="trend-axis"><span>{formatDate(daily[0].date, { month: 'short', day: 'numeric' })}</span><span>{formatDate(daily[daily.length - 1].date, { month: 'short', day: 'numeric' })}</span></div>
    </>
  );
}
Trend.propTypes = { daily: PropTypes.array };

const FILTERS = ['all', 'positive', 'neutral', 'negative'];

const SentimentPanel = ({ company, data, loading, refreshing, error, onRefresh }) => {
  const [filter, setFilter] = useState('all');
  const hasData = data && data.article_count > 0;
  const tone = sentimentTone(data?.label);
  const articles = (data?.articles || []).filter((a) => filter === 'all' || a.sentiment_label === filter);

  const refreshBtn = (
    <button type="button" className={`btn ${hasData ? 'btn-secondary' : 'btn-primary'}`} onClick={onRefresh} disabled={refreshing}>
      {refreshing ? <><span className="spinner" /> Fetching news…</> : <><IconRefresh size={14} /> {hasData ? 'Refresh news' : 'Fetch news'}</>}
    </button>
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="page-header" style={{ alignItems: 'center' }}>
        <div>
          <h2 className="card-title">News &amp; sentiment</h2>
          <p className="card-subtitle">
            Recent coverage of {company.name}{company.ticker ? ` (${company.ticker})` : ''}, scored for its likely impact on the company.
            {data?.refreshed_at && ` Updated ${formatRelative(data.refreshed_at)}.`}
          </p>
        </div>
        {refreshBtn}
      </div>

      {error && <div className="alert" role="alert"><IconAlert /><span>{error.message}</span></div>}

      {loading && !data && (
        <div className="sent-grid">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 150 }} />)}</div>
      )}

      {data && !hasData && !refreshing && (
        <div className="empty-state">
          <div className="empty-icon"><IconNews size={22} /></div>
          <h2>No news yet</h2>
          <p>Fetch recent coverage to see sentiment. The research assistant also uses it for questions about outlook and investment cases.</p>
        </div>
      )}

      {hasData && (
        <>
          <div className="sent-grid">
            <section className="card sent-card" aria-label="Overall sentiment">
              <div className="eyebrow">Overall sentiment</div>
              <div className={`sent-score tone-${tone}`}>{formatScore(data.score)}</div>
              <div className={`sent-label tone-${tone}`}>{capitalize(data.label)}</div>
              {data.score != null && <ScoreMeter score={data.score} />}
              <p className="kpi-sub" style={{ marginTop: 10 }}>Recency-weighted: recent articles count more (7-day half-life).</p>
            </section>

            <section className="card sent-card" aria-label="Article mix">
              <div className="eyebrow">Article mix</div>
              <div className="sent-score">{data.article_count}</div>
              <div className="sent-label tone-neutral">articles scored</div>
              <div className="mix-bar" role="img"
                aria-label={`${data.positive} positive, ${data.neutral} neutral, ${data.negative} negative`}>
                {['positive', 'neutral', 'negative'].map((k) => data[k] > 0 && (
                  <div key={k} style={{ flex: data[k], background: k === 'neutral' ? 'var(--text-3)' : COLOR[k] }} />
                ))}
              </div>
              <div className="legend">
                {['positive', 'neutral', 'negative'].map((k) => (
                  <span key={k} className="legend-item">
                    <span className="legend-swatch" style={{ background: k === 'neutral' ? 'var(--text-3)' : COLOR[k] }} />
                    <span className="num">{data[k]}</span> {k}
                  </span>
                ))}
              </div>
            </section>

            <section className="card sent-card" aria-label="Daily trend">
              <div className="eyebrow">Daily trend</div>
              <Trend daily={data.daily} />
            </section>
          </div>

          {data.summary && (
            <section className="card themes-card" aria-labelledby="themes-title">
              <div className="card-header"><h3 className="card-title" id="themes-title">Key themes</h3></div>
              <div className="card-body"><AnswerText text={data.summary} /></div>
            </section>
          )}

          <section className="card" aria-labelledby="articles-title">
            <div className="filter-row">
              <h3 className="card-title" id="articles-title">Articles</h3>
              <div className="seg" role="group" aria-label="Filter articles by sentiment">
                {FILTERS.map((f) => (
                  <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                    {capitalize(f)}
                    <span className="count">{f === 'all' ? data.articles.length : data.articles.filter((a) => a.sentiment_label === f).length}</span>
                  </button>
                ))}
              </div>
            </div>
            <ul className="news-list">
              {articles.map((a) => (
                <li key={a.id} className="news-row">
                  <time className="news-date" dateTime={a.published_at || undefined}>{formatDate(a.published_at) || '—'}</time>
                  <div style={{ minWidth: 0 }}>
                    <a href={a.url} target="_blank" rel="noopener noreferrer" className="news-title">{a.title}</a>
                    <div className="news-meta">
                      {a.source || 'Unknown source'} <IconExternal size={11} style={{ verticalAlign: -1 }} />
                    </div>
                    {a.sentiment_rationale && a.sentiment_rationale !== 'keyword lexicon' && (
                      <p className="news-why">{a.sentiment_rationale}</p>
                    )}
                  </div>
                  <span className={BADGE[a.sentiment_label] || 'badge badge-gray'}>{capitalize(a.sentiment_label) || 'Unscored'}</span>
                </li>
              ))}
              {!articles.length && <li className="muted-note" style={{ padding: 16 }}>No {filter} articles.</li>}
            </ul>
          </section>

          <p className="muted-note">Sentiment is an automated reading of headlines, not investment advice.</p>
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
