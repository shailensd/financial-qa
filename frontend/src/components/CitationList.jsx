import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';

function ChevronIcon({ open }) {
  return (
    <svg
      width="12" height="12" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"
      className={`chevron${open ? ' open' : ''}`}
    >
      <path d="M6 9l6 6 6-6" />
    </svg>
  );
}

/**
 * CitationList
 *
 * Renders an expandable list of citation cards with chunk text and relevance score.
 * When used `inline` (inside a result card), it renders without the outer panel wrapper.
 */
const CitationList = ({ citations = [], inline = false, highlight = null }) => {
  const [expanded, setExpanded] = useState(new Set());

  // The passage a citation chip points at is open by default and scrolled into view.
  const highlightedId = citations.find((c) => highlight && c.source_id === highlight)?.chunk_id;
  useEffect(() => {
    if (highlightedId != null) {
      document.getElementById(`cite-${highlightedId}`)?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
    }
  }, [highlightedId]);

  const toggle = (id) => {
    setExpanded(prev => {
      const s = new Set(prev);
      s.has(id) ? s.delete(id) : s.add(id);
      return s;
    });
  };

  const expandAll  = () => setExpanded(new Set(citations.map(c => c.chunk_id)));
  const collapseAll = () => setExpanded(new Set());
  const allOpen    = expanded.size === citations.length && citations.length > 0;

  if (!citations || citations.length === 0) return null;

  const inner = (
    <>
      {/* Header */}
      <div className="citation-panel-header">
        <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: 6 }}>
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" />
            <polyline points="14 2 14 8 20 8" />
          </svg>
          Source Citations
          <span className="badge badge-blue">{citations.length}</span>
        </span>
        <button
          onClick={allOpen ? collapseAll : expandAll}
          className="expand-btn"
          style={{ fontSize: 11 }}
        >
          {allOpen ? 'Collapse all' : 'Expand all'}
        </button>
      </div>

      {/* Citation list */}
      <div>
        {citations.map((citation, index) => {
          const isOpen = expanded.has(citation.chunk_id) !== (citation.chunk_id === highlightedId);
          return (
            <div key={citation.chunk_id} id={`cite-${citation.chunk_id}`}
              className={`citation-item${highlight && citation.source_id === highlight ? ' highlighted' : ''}`}>
              <button
                className="citation-toggle"
                onClick={() => toggle(citation.chunk_id)}
                aria-expanded={isOpen}
              >
                <span className="citation-num">{citation.source_id || index + 1}</span>
                <div className="citation-meta">
                  <div className="citation-id">
                    {citation.document_title || `chunk #${citation.chunk_id}`}
                    {citation.page_number ? ` · p.${citation.page_number}` : ''}
                  </div>
                  {citation.section_label && (
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{citation.section_label}</div>
                  )}
                </div>
                <span style={{ marginLeft: 'auto' }} />
                <ChevronIcon open={isOpen} />
              </button>

              {isOpen && (
                <div className="citation-body">
                  {citation.chunk_text}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>
  );

  if (inline) {
    return <div>{inner}</div>;
  }

  return (
    <div className="citation-panel">
      {inner}
    </div>
  );
};

CitationList.propTypes = {
  citations: PropTypes.arrayOf(
    PropTypes.shape({
      chunk_id:        PropTypes.number.isRequired,
      chunk_text:      PropTypes.string.isRequired,
      relevance_score: PropTypes.number,
      source_id:       PropTypes.string,
      document_title:  PropTypes.string,
      page_number:     PropTypes.number,
      section_label:   PropTypes.string,
    })
  ),
  inline: PropTypes.bool,
  highlight: PropTypes.string,
};

export default CitationList;
