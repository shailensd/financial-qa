import { useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { DOC_TYPES } from '../constants';

const ACCEPT = '.pdf,.htm,.html,.txt,.md';

function formatBytes(n) {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)} MB`;
  if (n >= 1e3) return `${Math.round(n / 1e3)} KB`;
  return `${n} B`;
}

function StatusBadge({ doc }) {
  if (doc.status === 'ready') return <span className="badge badge-green">Ready</span>;
  if (doc.status === 'failed') return <span className="badge badge-red">Failed</span>;
  return <span className="badge badge-yellow">{doc.status === 'queued' ? 'Queued' : `Processing ${Math.round(doc.progress * 100)}%`}</span>;
}
StatusBadge.propTypes = { doc: PropTypes.object.isRequired };

const DocumentsPanel = ({ company, documents, uploads, onUpload, onDelete, error }) => {
  const [docType, setDocType] = useState('S-1');
  const [title, setTitle] = useState('');
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef(null);

  const send = (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    onUpload(files, { docType, title: title.trim() || undefined });
    setTitle('');
    if (inputRef.current) inputRef.current.value = '';
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">Documents</div>
          <div className="panel-subtitle">
            Upload {company.name}&apos;s filings: IPO prospectuses (S-1/F-1), annual reports, 10-Ks… PDF, HTML or text, up to 100 MB.
          </div>
        </div>
      </div>

      <div
        className={`dropzone${dragging ? ' dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); send(e.dataTransfer.files); }}
      >
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, width: '100%', maxWidth: 560 }}>
          <div>
            <label htmlFor="doc-type" className="form-label">Document type</label>
            <select id="doc-type" className="form-select" value={docType} onChange={(e) => setDocType(e.target.value)}>
              {DOC_TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="doc-title" className="form-label">Title (optional)</label>
            <input id="doc-title" className="form-input" value={title} onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. S-1 filed March 2025" />
          </div>
        </div>
        <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 12 }}>
          Drag files here or{' '}
          <button type="button" className="link-btn" onClick={() => inputRef.current?.click()}>browse</button>
        </p>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden data-testid="file-input"
          onChange={(e) => send(e.target.files)} />
      </div>

      {error && <div className="error-banner" style={{ marginTop: 12 }}>{error.message}</div>}

      <ul className="doc-list">
        {uploads.map((u) => (
          <li key={`up-${u.name}`} className="doc-row">
            <div className="doc-main">
              <div className="doc-title">{u.name}</div>
              <div className="progress"><div style={{ width: `${Math.round(u.progress * 100)}%` }} /></div>
            </div>
            <span className="badge badge-blue">Uploading {Math.round(u.progress * 100)}%</span>
          </li>
        ))}
        {documents.map((d) => (
          <li key={d.id} className="doc-row">
            <div className="doc-main">
              <div className="doc-title">{d.title}</div>
              <div className="doc-meta">
                {d.doc_type} · {d.filename} · {formatBytes(d.size_bytes)}
                {d.page_count ? ` · ${d.page_count} pages` : ''}
                {d.chunk_count ? ` · ${d.chunk_count} passages` : ''}
              </div>
              {(d.status === 'queued' || d.status === 'processing') && (
                <div className="progress"><div style={{ width: `${Math.round(d.progress * 100)}%` }} /></div>
              )}
              {d.status === 'failed' && <div className="inline-error">{d.error}</div>}
            </div>
            <StatusBadge doc={d} />
            <button type="button" className="icon-btn" title="Delete document" aria-label={`Delete ${d.title}`}
              onClick={() => window.confirm(`Delete "${d.title}"? This cannot be undone.`) && onDelete(d.id)}>
              ✕
            </button>
          </li>
        ))}
        {!documents.length && !uploads.length && (
          <li className="muted-note" style={{ padding: 16 }}>No documents yet.</li>
        )}
      </ul>
    </div>
  );
};

DocumentsPanel.propTypes = {
  company: PropTypes.object.isRequired,
  documents: PropTypes.array.isRequired,
  uploads: PropTypes.array.isRequired,
  onUpload: PropTypes.func.isRequired,
  onDelete: PropTypes.func.isRequired,
  error: PropTypes.object,
};

export default DocumentsPanel;
