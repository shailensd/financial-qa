import { useState } from 'react';
import PropTypes from 'prop-types';

/**
 * CompanySidebar: list of companies the user is researching, plus an inline "add" form.
 */
const CompanySidebar = ({ companies, selectedId, onSelect, onAdd, onDelete, loading }) => {
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [ticker, setTicker] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (!name.trim()) return setError('Company name is required.');
    setSaving(true);
    setError('');
    try {
      await onAdd({ name: name.trim(), ticker: ticker.trim() || null });
      setName('');
      setTicker('');
      setAdding(false);
    } catch (err) {
      setError(err.message || 'Could not create company');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="sidebar-section">
      <div className="sidebar-section-label" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span>Companies</span>
        <button type="button" className="expand-btn" onClick={() => setAdding((v) => !v)} aria-label="Add company">
          {adding ? 'Cancel' : '+ Add'}
        </button>
      </div>

      {adding && (
        <form onSubmit={submit} className="company-form">
          <label htmlFor="co-name" className="form-label">Name</label>
          <input id="co-name" className="form-input" value={name} onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Acme Robotics" autoFocus />
          <label htmlFor="co-ticker" className="form-label" style={{ marginTop: 8 }}>
            Ticker <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional, improves news)</span>
          </label>
          <input id="co-ticker" className="form-input" value={ticker} onChange={(e) => setTicker(e.target.value)}
            placeholder="e.g. ACME" />
          {error && <div className="inline-error">{error}</div>}
          <button type="submit" className="submit-btn" style={{ marginTop: 10, width: '100%' }} disabled={saving}>
            {saving ? 'Creating…' : 'Create company'}
          </button>
        </form>
      )}

      {loading && <div className="muted-note">Loading…</div>}
      {!loading && companies.length === 0 && !adding && (
        <div className="muted-note">No companies yet. Add one, then upload its filings.</div>
      )}

      <ul className="company-list">
        {companies.map((c) => (
          <li key={c.id}>
            <button
              type="button"
              className={`company-item${c.id === selectedId ? ' active' : ''}`}
              onClick={() => onSelect(c.id)}
            >
              <span className="company-avatar">{(c.ticker || c.name).slice(0, 2).toUpperCase()}</span>
              <span style={{ minWidth: 0, flex: 1, textAlign: 'left' }}>
                <span className="company-name">{c.name}</span>
                <span className="company-meta">
                  {c.ticker ? `${c.ticker} · ` : ''}{c.ready_document_count}/{c.document_count} docs ready
                </span>
              </span>
            </button>
            {c.id === selectedId && (
              <button
                type="button"
                className="link-danger"
                onClick={() => {
                  if (window.confirm(`Delete ${c.name} and all its documents, news and history? This cannot be undone.`)) {
                    onDelete(c.id);
                  }
                }}
              >
                Delete company
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
};

CompanySidebar.propTypes = {
  companies: PropTypes.array.isRequired,
  selectedId: PropTypes.number,
  onSelect: PropTypes.func.isRequired,
  onAdd: PropTypes.func.isRequired,
  onDelete: PropTypes.func.isRequired,
  loading: PropTypes.bool,
};

export default CompanySidebar;
