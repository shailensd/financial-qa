import { useState } from 'react';
import PropTypes from 'prop-types';
import { SUGGESTED_QUESTIONS } from '../constants';
import { IconSend } from './Icons';

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const MOD = isMac ? '⌘' : 'Ctrl';

/** Question composer. The backend picks the model for each step. */
const QueryInput = ({
  onSubmit, loading = false, sessionId, companyName = '', disabledReason = '',
}) => {
  const [question, setQuestion] = useState('');
  const [validationMsg, setValidationMsg] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    setValidationMsg('');
    if (disabledReason) return setValidationMsg(disabledReason);
    if (!question.trim()) return setValidationMsg('Please enter a question.');
    onSubmit({ session_id: sessionId, query_text: question.trim() });
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleSubmit(e);
  };

  const note = validationMsg || disabledReason;

  return (
    <section className="card composer" aria-label="Ask a question">
      <form onSubmit={handleSubmit} noValidate>
        <label htmlFor="qin-question" className="form-label">Ask about {companyName || 'this company'}</label>
        <div className="composer-box">
          <textarea
            id="qin-question"
            className="form-input"
            rows={2}
            value={question}
            onChange={(e) => { setQuestion(e.target.value); if (validationMsg) setValidationMsg(''); }}
            onKeyDown={handleKeyDown}
            disabled={loading}
            placeholder="e.g. How fast is revenue growing, and what are the margins?"
            aria-describedby={note ? 'qin-note' : 'qin-hint'}
            aria-invalid={Boolean(validationMsg)}
          />
          <div className="composer-bar">
            <span className="composer-hint" id="qin-hint">
              <kbd>{MOD}</kbd> <kbd>Enter</kbd> to send
            </span>
            <button type="submit" disabled={loading || Boolean(disabledReason)} className="btn btn-primary" title={`Submit (${MOD}+Enter)`}>
              {loading ? <><span className="spinner" /> Researching…</> : <><IconSend size={13} /> Ask</>}
            </button>
          </div>
        </div>
        {note && (
          <p id="qin-note" className="composer-note" role={validationMsg ? 'alert' : undefined}
            style={{ color: validationMsg ? 'var(--neg)' : 'var(--text-3)' }}>
            {note}
          </p>
        )}
        <div className="suggestions" aria-label="Suggested questions">
          {SUGGESTED_QUESTIONS.map((q) => (
            <button key={q} type="button" className="suggestion" onClick={() => setQuestion(q)} disabled={loading}>
              {q}
            </button>
          ))}
        </div>
      </form>
    </section>
  );
};

QueryInput.propTypes = {
  onSubmit: PropTypes.func.isRequired,
  loading: PropTypes.bool,
  sessionId: PropTypes.string.isRequired,
  companyName: PropTypes.string,
  disabledReason: PropTypes.string,
};

export default QueryInput;
