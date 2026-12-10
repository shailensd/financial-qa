import { useState } from 'react';
import PropTypes from 'prop-types';
import { formatDateTime, formatRelative, groundingBadge } from '../lib/format';
import AnswerCard from './AnswerCard';
import { Modal, useConfirm, useToast } from './Feedback';
import { IconBookmark } from './Icons';

/** Side rail: answers saved for this company. Click one to read it in full. */
const SavedAnswers = ({ items, loading, error, onRemove }) => {
  const [openId, setOpenId] = useState(null);
  const confirm = useConfirm();
  const toast = useToast();
  const open = items.find((s) => s.id === openId) || null;

  const remove = async (saved) => {
    const ok = await confirm({
      title: 'Remove saved answer?',
      message: `“${saved.question}” will be removed from Saved answers. This cannot be undone.`,
      confirmLabel: 'Remove',
      danger: true,
    });
    if (!ok) return;
    try {
      await onRemove(saved.id);
      setOpenId(null);
      toast.success('Removed from saved answers');
    } catch (err) {
      toast.error(err.message || 'Could not remove the saved answer');
    }
  };

  return (
    <section className="card rail-card" aria-labelledby="saved-title">
      <div className="rail-title">
        <IconBookmark size={14} />
        <span id="saved-title">Saved answers</span>
        {items.length > 0 && <span className="tab-count">{items.length}</span>}
      </div>

      {error && <div className="inline-error" role="alert">Could not load saved answers.</div>}
      {loading && !items.length && !error && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div className="skeleton" style={{ height: 36 }} />
          <div className="skeleton" style={{ height: 36 }} />
        </div>
      )}
      {!loading && !error && items.length === 0 && (
        <p className="rail-note">
          Nothing saved yet. Use <strong>Save</strong> under an answer to keep it here, with its sources, for later.
        </p>
      )}

      {items.length > 0 && (
        <ul className="recent-list">
          {items.map((s) => {
            const a = s.answer || {};
            return (
              <li key={s.id}>
                <button type="button" className="recent-item" onClick={() => setOpenId(s.id)}>
                  <span className="recent-q" title={s.question}>{s.question}</span>
                  <span className="recent-when">
                    <span>Saved {formatRelative(s.created_at)}</span>
                    {a.refusal_flag ? <span className="badge badge-yellow">Declined</span>
                      : a.confidence_score > 0 && (
                        <span className={groundingBadge(a.confidence_score)} title="How well the answer was grounded">
                          {(a.confidence_score * 100).toFixed(0)}%
                        </span>
                      )}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      <Modal
        open={Boolean(open)}
        onClose={() => setOpenId(null)}
        size="lg"
        title="Saved answer"
        description={open ? `Saved ${formatDateTime(open.created_at)}. Sources are kept as they were when you saved it.` : undefined}
      >
        {open && (
          <AnswerCard
            question={open.question}
            askedAt={open.asked_at || undefined}
            result={open.answer}
            saved
            onToggleSave={() => remove(open)}
          />
        )}
      </Modal>
    </section>
  );
};

SavedAnswers.propTypes = {
  items: PropTypes.array.isRequired,
  loading: PropTypes.bool,
  error: PropTypes.object,
  onRemove: PropTypes.func.isRequired,
};

export default SavedAnswers;
