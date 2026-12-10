import { useState } from 'react';
import PropTypes from 'prop-types';
import { Modal, useToast } from './Feedback';
import { IconPlus, IconSearch, IconShield } from './Icons';

function AddCompanyModal({ open, onClose, onAdd }) {
  const [name, setName] = useState('');
  const [ticker, setTicker] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const toast = useToast();

  const close = () => {
    setName(''); setTicker(''); setError('');
    onClose();
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!name.trim()) return setError('Company name is required.');
    setSaving(true);
    setError('');
    try {
      await onAdd({ name: name.trim(), ticker: ticker.trim().toUpperCase() || null });
      toast.success(`${name.trim()} added`);
      close();
    } catch (err) {
      setError(err.message || 'Could not create the company.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={close}
      title="New company"
      description="Add a company to research. You'll upload its filings next."
    >
      <form onSubmit={submit} id="add-company-form" noValidate>
        <div className="field">
          <label htmlFor="co-name" className="form-label">Name</label>
          <input id="co-name" className="form-input" value={name} onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Acme Robotics, Inc." autoComplete="off" data-autofocus aria-invalid={Boolean(error)} />
        </div>
        <div className="field">
          <label htmlFor="co-ticker" className="form-label">
            Ticker <span className="form-hint">(optional: improves news coverage)</span>
          </label>
          <input id="co-ticker" className="form-input mono" value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="e.g. ACME" autoComplete="off" maxLength={12} />
        </div>
        {error && <div className="inline-error" role="alert">{error}</div>}
        <div className="modal-footer" style={{ padding: '20px 0 14px' }}>
          <button type="button" className="btn btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? <><span className="spinner" /> Creating…</> : 'Create company'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
AddCompanyModal.propTypes = { open: PropTypes.bool, onClose: PropTypes.func.isRequired, onAdd: PropTypes.func.isRequired };

/** Sidebar: the companies being researched, with search and "New company". */
const CompanySidebar = ({ companies, selectedId, onSelect, onAdd, loading }) => {
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState('');

  const q = filter.trim().toLowerCase();
  const shown = q
    ? companies.filter((c) => c.name.toLowerCase().includes(q) || (c.ticker || '').toLowerCase().includes(q))
    : companies;

  return (
    <>
      <div className="sidebar-head">
        <div className="sidebar-title-row">
          <span className="eyebrow">Companies</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setAdding(true)}>
            <IconPlus size={13} /> New company
          </button>
        </div>
        {companies.length > 4 && (
          <div className="search-field">
            <IconSearch size={14} />
            <label htmlFor="co-filter" className="sr-only">Filter companies</label>
            <input id="co-filter" className="form-input" placeholder="Filter by name or ticker" value={filter}
              onChange={(e) => setFilter(e.target.value)} />
          </div>
        )}
      </div>

      <nav className="company-list" aria-label="Company list">
        {loading && !companies.length && [0, 1, 2].map((i) => (
          <div key={i} className="skeleton" style={{ height: 44, margin: '2px 2px 6px' }} />
        ))}
        {!loading && companies.length === 0 && (
          <div className="sidebar-empty">No companies yet. Add one to get started.</div>
        )}
        {!loading && companies.length > 0 && shown.length === 0 && (
          <div className="sidebar-empty">No companies match “{filter}”.</div>
        )}
        {shown.map((c) => (
          <button
            key={c.id}
            type="button"
            className={`company-item${c.id === selectedId ? ' active' : ''}`}
            aria-current={c.id === selectedId ? 'page' : undefined}
            onClick={() => onSelect(c.id)}
          >
            <span className="company-avatar" aria-hidden="true">{(c.ticker || c.name).slice(0, 2).toUpperCase()}</span>
            <span className="company-text">
              <span className="company-name">{c.name}</span>
              <span className="company-meta">
                {c.ticker && <span className="ticker">{c.ticker}</span>}
                <span>{c.ready_document_count}/{c.document_count} docs ready</span>
              </span>
            </span>
          </button>
        ))}
      </nav>

      <div className="sidebar-foot">
        <IconShield size={14} />
        <span>For research only. Not investment advice.</span>
      </div>

      <AddCompanyModal open={adding} onClose={() => setAdding(false)} onAdd={onAdd} />
    </>
  );
};

CompanySidebar.propTypes = {
  companies: PropTypes.array.isRequired,
  selectedId: PropTypes.number,
  onSelect: PropTypes.func.isRequired,
  onAdd: PropTypes.func.isRequired,
  loading: PropTypes.bool,
};

export default CompanySidebar;
