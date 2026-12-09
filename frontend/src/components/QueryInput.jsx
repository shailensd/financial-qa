import { useState } from 'react';
import PropTypes from 'prop-types';
import { SUGGESTED_QUESTIONS } from '../constants';

const PROVIDER_LABEL = { groq: 'Groq', gemini: 'Google', openai: 'OpenAI', anthropic: 'Anthropic', ollama: 'Local' };

function SendIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <line x1="22" y1="2" x2="11" y2="13" />
      <polygon points="22 2 15 22 11 13 2 9 22 2" />
    </svg>
  );
}

/**
 * QueryInput: question box, model selection (from the backend's configured models), submit.
 */
const QueryInput = ({
  onSubmit, loading = false, sessionId, companyName = '', models = [], defaultModel = null, disabledReason = '',
}) => {
  const [question, setQuestion] = useState('');
  const [userSelection, setUserSelection] = useState(null); // null until the user picks models
  const [validationMsg, setValidationMsg] = useState('');

  const fallback = defaultModel && models.some((m) => m.id === defaultModel) ? [defaultModel] : models.slice(0, 1).map((m) => m.id);
  const kept = (userSelection || []).filter((id) => models.some((m) => m.id === id));
  const selectedModels = userSelection === null ? fallback : kept;

  const toggleModel = (id) => {
    setUserSelection(selectedModels.includes(id) ? selectedModels.filter((m) => m !== id) : [...selectedModels, id]);
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    setValidationMsg('');
    if (disabledReason) return setValidationMsg(disabledReason);
    if (!question.trim()) return setValidationMsg('Please enter a question.');
    if (!selectedModels.length) return setValidationMsg('Please select at least one model.');
    onSubmit({ session_id: sessionId, query_text: question.trim(), models: selectedModels });
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleSubmit(e);
  };

  return (
    <div className="query-card">
      <form onSubmit={handleSubmit}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div>
            <label htmlFor="qin-question" className="form-label">
              Ask about {companyName || 'this company'}
            </label>
            <textarea
              id="qin-question"
              rows={2}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={loading}
              placeholder="e.g. What are the main risks in the S-1? (⌘+Enter to send)"
              className="form-input"
              style={{ resize: 'vertical' }}
            />
            <div className="suggestions">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button key={q} type="button" className="suggestion" onClick={() => setQuestion(q)} disabled={loading}>
                  {q}
                </button>
              ))}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <div>
              <div className="form-label">Models</div>
              {models.length === 0 ? (
                <div className="inline-error">No models available: set an LLM API key on the server.</div>
              ) : (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {models.map((m) => (
                    <label key={m.id} className={`model-pill${selectedModels.includes(m.id) ? ' selected' : ''}`} title={m.model}>
                      <input type="checkbox" checked={selectedModels.includes(m.id)}
                        onChange={() => toggleModel(m.id)} disabled={loading} />
                      <span>{m.id}</span>
                      <span style={{ color: 'var(--text-muted)', fontSize: 10.5 }}>{PROVIDER_LABEL[m.provider] || m.provider}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              {(validationMsg || disabledReason) && (
                <span style={{ fontSize: 11.5, color: validationMsg ? 'var(--red)' : 'var(--text-muted)' }}>
                  {validationMsg || disabledReason}
                </span>
              )}
              <button type="submit" disabled={loading || Boolean(disabledReason)} className="submit-btn" title="Submit (⌘+Enter)">
                {loading ? (
                  <>
                    <span className="btn-spinner" />
                    Researching…
                  </>
                ) : (
                  <>
                    <SendIcon />
                    Ask
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
};

QueryInput.propTypes = {
  onSubmit: PropTypes.func.isRequired,
  loading: PropTypes.bool,
  sessionId: PropTypes.string.isRequired,
  companyName: PropTypes.string,
  models: PropTypes.arrayOf(PropTypes.shape({
    id: PropTypes.string.isRequired,
    provider: PropTypes.string,
    model: PropTypes.string,
  })),
  defaultModel: PropTypes.string,
  disabledReason: PropTypes.string,
};

export default QueryInput;
