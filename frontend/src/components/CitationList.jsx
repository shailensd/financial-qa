import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { IconChevron, IconDoc } from './Icons';

/**
 * CitationList: expandable source passages. A citation chip in the answer opens
 * (and scrolls to) its passage via `highlight`. `inline` drops the card wrapper.
 */
const CitationList = ({ citations = [], inline = false, highlight = null }) => {
  const [expanded, setExpanded] = useState(new Set());

  const highlightedId = citations.find((c) => highlight && c.source_id === highlight)?.chunk_id;
  useEffect(() => {
    if (highlightedId != null) {
      document.getElementById(`cite-${highlightedId}`)?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
    }
  }, [highlightedId]);

  const toggle = (id) => {
    setExpanded((prev) => {
      const s = new Set(prev);
      if (s.has(id)) s.delete(id); else s.add(id);
      return s;
    });
  };

  if (!citations || citations.length === 0) return null;

  const allOpen = expanded.size === citations.length;

  const inner = (
    <>
      <div className="citation-panel-header">
        <span className="citation-panel-title">
          <IconDoc size={14} />
          Source Citations
          <span className="badge badge-blue">{citations.length}</span>
        </span>
        <button
          type="button"
          onClick={() => setExpanded(allOpen ? new Set() : new Set(citations.map((c) => c.chunk_id)))}
          className="expand-btn"
        >
          {allOpen ? 'Collapse all' : 'Expand all'}
        </button>
      </div>

      <div>
        {citations.map((citation, index) => {
          const isOpen = expanded.has(citation.chunk_id) !== (citation.chunk_id === highlightedId);
          return (
            <div key={citation.chunk_id} id={`cite-${citation.chunk_id}`}
              className={`citation-item${highlight && citation.source_id === highlight ? ' highlighted' : ''}`}>
              <button type="button" className="citation-toggle" onClick={() => toggle(citation.chunk_id)} aria-expanded={isOpen}>
                <span className="citation-num">{citation.source_id || index + 1}</span>
                <span className="citation-meta">
                  <span className="citation-id" style={{ display: 'block' }}>
                    {citation.document_title || `chunk #${citation.chunk_id}`}
                    {citation.page_number ? ` · p.${citation.page_number}` : ''}
                  </span>
                  {citation.section_label && <span className="citation-section" style={{ display: 'block' }}>{citation.section_label}</span>}
                </span>
                <IconChevron size={14} className={`chevron${isOpen ? ' open' : ''}`} />
              </button>
              {isOpen && <blockquote className="citation-body">{citation.chunk_text}</blockquote>}
            </div>
          );
        })}
      </div>
    </>
  );

  if (inline) return <div>{inner}</div>;
  return <div className="card" style={{ overflow: 'hidden' }}>{inner}</div>;
};

CitationList.propTypes = {
  citations: PropTypes.arrayOf(
    PropTypes.shape({
      chunk_id: PropTypes.number.isRequired,
      chunk_text: PropTypes.string.isRequired,
      relevance_score: PropTypes.number,
      source_id: PropTypes.string,
      document_title: PropTypes.string,
      page_number: PropTypes.number,
      section_label: PropTypes.string,
    }),
  ),
  inline: PropTypes.bool,
  highlight: PropTypes.string,
};

export default CitationList;
