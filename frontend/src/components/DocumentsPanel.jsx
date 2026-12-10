import { useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { DOC_TYPES } from '../constants';
import { formatBytes, formatDate, formatNumber } from '../lib/format';
import { useConfirm, useToast } from './Feedback';
import { IconAlert, IconTrash, IconUpload } from './Icons';

const ACCEPT = '.pdf,.htm,.html,.txt,.md';

function Status({ doc }) {
  if (doc.status === 'ready') return <span className="badge badge-green badge-dot">Ready</span>;
  if (doc.status === 'failed') return <span className="badge badge-red badge-dot">Failed</span>;
  const pct = Math.round((doc.progress || 0) * 100);
  return (
    <div className="status-cell">
      <span className="badge badge-yellow badge-dot">{doc.status === 'queued' ? 'Queued' : `Processing ${pct}%`}</span>
      <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
        aria-label={`Processing ${doc.title}`}>
        <div style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
Status.propTypes = { doc: PropTypes.object.isRequired };

const DocumentsPanel = ({ company, documents, uploads, onUpload, onDelete, error }) => {
  const [docType, setDocType] = useState('S-1');
  const [title, setTitle] = useState('');
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef(null);
  const confirm = useConfirm();
  const toast = useToast();

  const send = (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    onUpload(files, { docType, title: title.trim() || undefined });
    setTitle('');
    if (inputRef.current) inputRef.current.value = '';
  };

  const remove = async (d) => {
    const ok = await confirm({
      title: 'Delete document?',
      message: `“${d.title}” and its ${formatNumber(d.chunk_count)} indexed passages will be removed. This cannot be undone.`,
      confirmLabel: 'Delete document',
      danger: true,
    });
    if (!ok) return;
    try {
      await onDelete(d.id);
      toast.success('Document deleted');
    } catch (err) {
      toast.error(err.message || 'Could not delete the document');
    }
  };

  const empty = !documents.length && !uploads.length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <section className="card" aria-labelledby="doc-upload">
        <div className="card-header">
          <div>
            <h2 className="card-title" id="doc-upload">Upload filings</h2>
            <p className="card-subtitle">
              {company.name}&apos;s prospectuses (S-1/F-1), annual and quarterly reports, investor decks. PDF, HTML or text, up to 100 MB each.
            </p>
          </div>
        </div>
        <div className="card-body">
          <div
            className={`dropzone${dragging ? ' dragging' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); send(e.dataTransfer.files); }}
          >
            <div className="dropzone-icon"><IconUpload size={18} /></div>
            <div>
              <div className="dropzone-title">Drop files here</div>
              <div className="dropzone-sub">
                or <button type="button" className="link-btn" onClick={() => inputRef.current?.click()}>browse your computer</button>
              </div>
            </div>
            <div className="upload-options">
              <div>
                <label htmlFor="doc-type" className="form-label">Document type</label>
                <select id="doc-type" className="form-select" value={docType} onChange={(e) => setDocType(e.target.value)}>
                  {DOC_TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                </select>
              </div>
              <div>
                <label htmlFor="doc-title" className="form-label">Title <span className="form-hint">(optional)</span></label>
                <input id="doc-title" className="form-input" value={title} onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. S-1 filed March 2025" />
              </div>
            </div>
            <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden data-testid="file-input"
              onChange={(e) => send(e.target.files)} />
          </div>
          {error && (
            <div className="alert" role="alert" style={{ marginTop: 12 }}>
              <IconAlert /><span>{error.message}</span>
            </div>
          )}
        </div>
      </section>

      <section className="card" aria-labelledby="doc-library">
        <div className="card-header">
          <div>
            <h2 className="card-title" id="doc-library">Library</h2>
            <p className="card-subtitle">Only documents marked Ready are searched when you ask a question.</p>
          </div>
        </div>
        {empty ? (
          <p className="muted-note" style={{ padding: 20 }}>No documents yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Document</th>
                  <th scope="col">Type</th>
                  <th scope="col" className="num hide-sm">Size</th>
                  <th scope="col" className="num hide-sm">Pages</th>
                  <th scope="col" className="num hide-sm">Passages</th>
                  <th scope="col" className="hide-sm">Added</th>
                  <th scope="col">Status</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {uploads.map((u) => {
                  const pct = Math.round(u.progress * 100);
                  return (
                    <tr key={`up-${u.name}`}>
                      <td><div className="doc-title">{u.name}</div></td>
                      <td>—</td>
                      <td className="num hide-sm">—</td>
                      <td className="num hide-sm">—</td>
                      <td className="num hide-sm">—</td>
                      <td className="hide-sm">—</td>
                      <td>
                        <div className="status-cell">
                          <span className="badge badge-blue badge-dot">Uploading {pct}%</span>
                          <div className="progress"><div style={{ width: `${pct}%` }} /></div>
                        </div>
                      </td>
                      <td />
                    </tr>
                  );
                })}
                {documents.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <div className="doc-title">{d.title}</div>
                      <div className="doc-file" title={d.filename}>{d.filename}</div>
                      {d.status === 'failed' && d.error && <div className="inline-error">{d.error}</div>}
                    </td>
                    <td><span className="type-tag">{d.doc_type}</span></td>
                    <td className="num hide-sm">{formatBytes(d.size_bytes)}</td>
                    <td className="num hide-sm">{d.page_count ? formatNumber(d.page_count) : '—'}</td>
                    <td className="num hide-sm">{d.chunk_count ? formatNumber(d.chunk_count) : '—'}</td>
                    <td className="hide-sm" style={{ whiteSpace: 'nowrap', color: 'var(--text-3)' }}>{formatDate(d.created_at)}</td>
                    <td><Status doc={d} /></td>
                    <td style={{ textAlign: 'right' }}>
                      <button type="button" className="icon-btn danger" title="Delete document"
                        aria-label={`Delete ${d.title}`} onClick={() => remove(d)}>
                        <IconTrash size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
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
