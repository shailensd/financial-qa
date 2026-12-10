import { useState } from 'react';
import PropTypes from 'prop-types';
import { formatDateTime } from '../lib/format';
import AgentTrace from './AgentTrace';
import AnswerText from './AnswerText';
import CitationList from './CitationList';
import { IconBookmark, IconBookmarkFilled, IconChevron, IconDoc, IconSpark } from './Icons';

function Grounding({ score }) {
  const pct = Math.round(score * 100);
  const color = score >= 0.8 ? 'var(--pos)' : score >= 0.5 ? 'var(--warn)' : 'var(--neg)';
  return (
    <span className="grounding" title="How well every claim and figure is supported by the cited sources">
      <span className="grounding-bar" aria-hidden="true"><span style={{ width: `${pct}%`, background: color }} /></span>
      <span className="num" style={{ color, fontWeight: 600 }}>{pct}% grounded</span>
    </span>
  );
}
Grounding.propTypes = { score: PropTypes.number.isRequired };

/**
 * One answered question: the answer, its sources and how it was produced.
 * With `onToggleSave`, a Save / Saved button keeps it in the company's saved answers.
 */
const AnswerCard = ({ question, askedAt, result, saved = false, onToggleSave }) => {
  const [panel, setPanel] = useState(null); // 'sources' | 'trace' | null
  const [highlight, setHighlight] = useState(null);
  const [busy, setBusy] = useState(false);

  const toggleSave = async () => {
    setBusy(true);
    try { await onToggleSave(); } finally { setBusy(false); }
  };

  const citations = result.citations || [];
  const toggle = (name) => setPanel((p) => (p === name ? null : name));
  const onCite = (sid) => {
    if (!sid.startsWith('S')) return;
    setPanel('sources');
    setHighlight(sid);
  };

  const meta = [];
  if (result.mode === 'research') meta.push(<span key="mode" className="badge badge-blue">Research brief</span>);
  if (result.refusal_flag) meta.push(<span key="ref" className="badge badge-yellow">Declined</span>);
  else if (result.confidence_score != null) meta.push(<Grounding key="g" score={result.confidence_score} />);
  if (result.repair_count > 0) {
    meta.push(<span key="rep" title="The answer was revised after a fact check">Self-corrected ×{result.repair_count}</span>);
  }
  if (citations.length) meta.push(<span key="src">{citations.length} source{citations.length === 1 ? '' : 's'}</span>);
  if (result.latency_ms != null) meta.push(<span key="lat" className="num">{(result.latency_ms / 1000).toFixed(1)}s</span>);
  if (askedAt) meta.push(<time key="t" dateTime={askedAt}>{formatDateTime(askedAt)}</time>);

  return (
    <article className="card answer animate-fade-in" aria-label={question ? `Answer: ${question}` : 'Answer'}>
      {question && (
        <header className="answer-head">
          <h2 className="answer-q">{question}</h2>
          <div className="answer-meta">
            {meta.map((m, i) => [i > 0 && <span key={`s${i}`} className="meta-sep" aria-hidden="true" />, m])}
          </div>
        </header>
      )}

      <div className="answer-body">
        <AnswerText text={result.response_text} onCite={onCite} />
      </div>

      {(citations.length > 0 || result.agent_trace || onToggleSave) && (
        <div className="answer-foot">
          {citations.length > 0 && (
            <button type="button" className="foot-btn" aria-expanded={panel === 'sources'} onClick={() => toggle('sources')}>
              <IconDoc size={14} /> Sources ({citations.length})
              <IconChevron size={13} className={`chevron${panel === 'sources' ? ' open' : ''}`} />
            </button>
          )}
          {result.agent_trace && (
            <button type="button" className="foot-btn" aria-expanded={panel === 'trace'} onClick={() => toggle('trace')}>
              <IconSpark size={14} /> How it was answered
              <IconChevron size={13} className={`chevron${panel === 'trace' ? ' open' : ''}`} />
            </button>
          )}
          {onToggleSave && (
            <button
              type="button"
              className={`foot-btn foot-save${saved ? ' is-saved' : ''}`}
              aria-pressed={saved}
              onClick={toggleSave}
              disabled={busy}
              title={saved ? 'Remove from saved answers' : 'Keep this answer in Saved answers'}
            >
              {busy ? <span className="spinner" style={{ width: 12, height: 12 }} />
                : saved ? <IconBookmarkFilled size={14} /> : <IconBookmark size={14} />}
              {saved ? 'Saved' : 'Save'}
            </button>
          )}
        </div>
      )}

      {panel === 'sources' && (
        <div className="answer-panel">
          <CitationList citations={citations} inline highlight={highlight} />
        </div>
      )}
      {panel === 'trace' && result.agent_trace && (
        <div className="answer-panel">
          <AgentTrace
            agentTrace={{ ...result.agent_trace, repair_count: result.repair_count, models_used: result.models_used }}
            inline
          />
        </div>
      )}
    </article>
  );
};

AnswerCard.propTypes = {
  question: PropTypes.string,
  askedAt: PropTypes.string,
  result: PropTypes.shape({
    response_text: PropTypes.string,
    confidence_score: PropTypes.number,
    refusal_flag: PropTypes.bool,
    repair_count: PropTypes.number,
    latency_ms: PropTypes.number,
    mode: PropTypes.string,
    citations: PropTypes.array,
    agent_trace: PropTypes.object,
    models_used: PropTypes.object,
  }).isRequired,
  saved: PropTypes.bool,
  onToggleSave: PropTypes.func,
};

export default AnswerCard;
