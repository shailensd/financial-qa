import PropTypes from 'prop-types';

/**
 * Renders the agent's answer: paragraphs, "- " bullets, **bold**, _italic_,
 * and inline source markers like [S1] / [N1] / [C2] as small chips.
 * Plain React elements only (no HTML injection).
 */
const BULLET_RE = /^\s*[-*•]\s+/;
const HEADING_RE = /^(\*\*[^*]+\*\*:?|#{1,4}\s+.+)$/;
const TOKEN_RE =/(\*\*[^*]+\*\*|_[^_]+_|\[(?:[SNC]\d+)(?:\s*,\s*[SNC]\d+)*\])/g;

function renderInline(text, onCite, keyPrefix) {
  return text.split(TOKEN_RE).filter(Boolean).map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={key}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('_') && part.endsWith('_') && part.length > 2) return <em key={key}>{part.slice(1, -1)}</em>;
    if (/^\[[SNC]\d+/.test(part)) {
      return part.slice(1, -1).split(/\s*,\s*/).map((sid) => (
        <button
          key={`${key}-${sid}`}
          type="button"
          className={`cite-chip cite-${sid[0]}`}
          onClick={() => onCite?.(sid)}
          title={sid.startsWith('S') ? 'Show source passage' : sid.startsWith('N') ? 'From news sentiment' : 'Calculation'}
        >
          {sid}
        </button>
      ));
    }
    return <span key={key}>{part}</span>;
  });
}

const AnswerText = ({ text, onCite }) => {
  if (!text) return <em style={{ color: 'var(--text-muted)' }}>No response</em>;
  // Group consecutive lines into bullet lists, headings (a line that is only **bold**) and paragraphs.
  const groups = [];
  text.split('\n').forEach((raw, i) => {
    const line = raw.trimEnd();
    const last = groups[groups.length - 1];
    if (!line.trim()) { groups.push({ type: 'break' }); return; }
    if (BULLET_RE.test(line)) {
      const item = { text: line.replace(BULLET_RE, ''), i };
      if (last?.type === 'ul') last.items.push(item); else groups.push({ type: 'ul', items: [item], i });
      return;
    }
    if (HEADING_RE.test(line.trim())) { groups.push({ type: 'h', text: line.trim(), i }); return; }
    if (last?.type === 'p') last.lines.push({ text: line, i }); else groups.push({ type: 'p', lines: [{ text: line, i }], i });
  });

  return (
    <div className="answer-text">
      {groups.filter((g) => g.type !== 'break').map((g) => {
        if (g.type === 'ul') {
          return <ul key={g.i}>{g.items.map((it) => <li key={it.i}>{renderInline(it.text, onCite, `l${it.i}`)}</li>)}</ul>;
        }
        if (g.type === 'h') return <p key={g.i} className="answer-h">{renderInline(g.text.replace(/^#{1,4}\s+/, ''), onCite, `h${g.i}`)}</p>;
        return (
          <p key={g.i}>
            {g.lines.map((l, li) => (
              <span key={l.i}>{li > 0 && <br />}{renderInline(l.text, onCite, `p${l.i}`)}</span>
            ))}
          </p>
        );
      })}
    </div>
  );
};

AnswerText.propTypes = {
  text: PropTypes.string,
  onCite: PropTypes.func,
};

export default AnswerText;
