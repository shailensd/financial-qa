/*
 * App-wide feedback primitives:
 *  - Toasts:  const toast = useToast(); toast.success('Saved')
 *  - Confirm: const confirm = useConfirm(); if (await confirm({...})) ...
 *  - Modal:   accessible dialog (focus moves in, Escape closes, focus restored)
 */
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import { IconAlert, IconCheck, IconInfo, IconX } from './Icons';

/* ── Modal ──────────────────────────────────────────────────────────── */
export function Modal({ open, title, description, onClose, children, footer, size = 'md' }) {
  const panelRef = useRef(null);
  const lastFocus = useRef(null);
  const onCloseRef = useRef(onClose);
  const uid = useId();
  useEffect(() => { onCloseRef.current = onClose; }, [onClose]);

  // Runs only when the dialog opens/closes (not on every parent render), so focus isn't yanked while typing.
  useEffect(() => {
    if (!open) return undefined;
    lastFocus.current = document.activeElement;
    const panel = panelRef.current;
    const first = panel?.querySelector('[data-autofocus]') || panel?.querySelector(
      'input, select, textarea, button:not([data-close])',
    );
    first?.focus();

    const onKey = (e) => {
      // With stacked dialogs (e.g. a confirm over a saved answer) only the top one responds.
      const dialogs = document.querySelectorAll('[role="dialog"]');
      if (dialogs[dialogs.length - 1] !== panel) return;
      if (e.key === 'Escape') { e.stopPropagation(); onCloseRef.current?.(); }
      if (e.key === 'Tab' && panel) {
        const items = panel.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
        if (!items.length) return;
        const firstEl = items[0];
        const lastEl = items[items.length - 1];
        if (e.shiftKey && document.activeElement === firstEl) { e.preventDefault(); lastEl.focus(); }
        else if (!e.shiftKey && document.activeElement === lastEl) { e.preventDefault(); firstEl.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      lastFocus.current?.focus?.();
    };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div
        ref={panelRef}
        className={`modal modal-${size}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        aria-describedby={description ? `${uid}-desc` : undefined}
      >
        <div className="modal-header">
          <div>
            <h2 id={`${uid}-title`} className="modal-title">{title}</h2>
            {description && <p id={`${uid}-desc`} className="modal-desc">{description}</p>}
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close" data-close>
            <IconX />
          </button>
        </div>
        {children && <div className="modal-body">{children}</div>}
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}
Modal.propTypes = {
  open: PropTypes.bool, title: PropTypes.node.isRequired, description: PropTypes.node,
  onClose: PropTypes.func, children: PropTypes.node, footer: PropTypes.node, size: PropTypes.oneOf(['sm', 'md', 'lg']),
};

/* ── Providers ──────────────────────────────────────────────────────── */
const ToastContext = createContext(null);
const ConfirmContext = createContext(null);

const TOAST_ICON = { success: IconCheck, error: IconAlert, info: IconInfo };

export function FeedbackProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [confirmState, setConfirmState] = useState(null);
  const nextId = useRef(1);

  const dismiss = useCallback((id) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const push = useCallback((kind, message, timeout = kind === 'error' ? 7000 : 4000) => {
    const id = nextId.current++;
    setToasts((t) => [...t.slice(-3), { id, kind, message }]);
    if (timeout) setTimeout(() => dismiss(id), timeout);
    return id;
  }, [dismiss]);

  const toast = useMemo(() => ({
    success: (m) => push('success', m),
    error: (m) => push('error', m),
    info: (m) => push('info', m),
  }), [push]);

  const confirm = useCallback((opts) => new Promise((resolve) => {
    setConfirmState({ ...opts, resolve });
  }), []);
  const settle = (value) => {
    confirmState?.resolve(value);
    setConfirmState(null);
  };

  return (
    <ToastContext.Provider value={toast}>
      <ConfirmContext.Provider value={confirm}>
        {children}

        <Modal
          open={Boolean(confirmState)}
          size="sm"
          title={confirmState?.title || 'Are you sure?'}
          description={confirmState?.message}
          onClose={() => settle(false)}
          footer={(
            <>
              <button type="button" className="btn btn-secondary" onClick={() => settle(false)}>
                {confirmState?.cancelLabel || 'Cancel'}
              </button>
              <button
                type="button"
                className={`btn ${confirmState?.danger ? 'btn-danger' : 'btn-primary'}`}
                onClick={() => settle(true)}
                data-autofocus
              >
                {confirmState?.confirmLabel || 'Confirm'}
              </button>
            </>
          )}
        />

        <div className="toast-region" role="region" aria-label="Notifications">
          {toasts.map((t) => {
            const Icon = TOAST_ICON[t.kind];
            return (
              <div key={t.id} className={`toast toast-${t.kind}`} role={t.kind === 'error' ? 'alert' : 'status'}>
                <Icon size={16} />
                <span className="toast-msg">{t.message}</span>
                <button type="button" className="icon-btn" onClick={() => dismiss(t.id)} aria-label="Dismiss notification">
                  <IconX size={14} />
                </button>
              </div>
            );
          })}
        </div>
      </ConfirmContext.Provider>
    </ToastContext.Provider>
  );
}
FeedbackProvider.propTypes = { children: PropTypes.node };

const noopToast = { success() {}, error() {}, info() {} };
// Outside a provider (isolated component tests) fall back to no-op / native confirm.
// eslint-disable-next-line react-refresh/only-export-components
export const useToast = () => useContext(ToastContext) || noopToast;
// eslint-disable-next-line react-refresh/only-export-components
export const useConfirm = () => useContext(ConfirmContext)
  || ((opts) => Promise.resolve(window.confirm(opts?.message || opts?.title || 'Are you sure?')));
