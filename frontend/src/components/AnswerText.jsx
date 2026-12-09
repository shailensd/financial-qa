import PropTypes from 'prop-types';

/**
 * Renders the agent's answer: paragraphs, "- " bullets, **bold**, _italic_,
 * and inline source markers like [S1] / [N1] / [C2] as small chips.
 * Plain React elements only (no HTML injection).
 */
const TOKEN_RE = /(\*\*[^*]+\*\*|_[^_]+_|\[(?:[SNC]\d+)(?:\s*,\s*[SNC]\d+)*\])/g;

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
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="answer-text">
      {blocks.map((block, bi) => {
        const lines = block.split('\n');
        if (lines.every((l) => /^\s*[-*•]\s+/.test(l))) {
          return (
            <ul key={bi}>
              {lines.map((l, li) => <li key={li}>{renderInline(l.replace(/^\s*[-*•]\s+/, ''), onCite, `${bi}-${li}`)}</li>)}
            </ul>
          );
        }
        return (
          <p key={bi}>
            {lines.map((l, li) => (
              <span key={li}>{li > 0 && <br />}{renderInline(l, onCite, `${bi}-${li}`)}</span>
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
