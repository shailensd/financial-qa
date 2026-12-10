import { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { formatChange, formatDateTime, formatPrice } from '../lib/format';
import { IconRefresh } from './Icons';

const SOURCE_NOTE = 'Latest US trade from Finnhub (free plan: typically one exchange, fetched on request, '
  + 'not a streaming consolidated quote). For research only.';

/** Stock price block for the company header: price, day change, range and time of last trade. */
const PriceTag = ({ quote, error, loading, refreshing, onRefresh }) => {
  const [flash, setFlash] = useState('');
  const prev = useRef(null);

  // Briefly flash green/red when a refresh moves the price.
  useEffect(() => {
    const p = quote?.price;
    if (p == null) return undefined;
    const before = prev.current;
    prev.current = p;
    if (before == null || before === p) return undefined;
    setFlash(p > before ? 'flash-up' : 'flash-down');
    const t = setTimeout(() => setFlash(''), 1200);
    return () => clearTimeout(t);
  }, [quote?.price]);

  if (loading && !quote) {
    return (
      <div className="price-tag" aria-busy="true" aria-label="Loading stock price">
        <div className="skeleton" style={{ width: 150, height: 26 }} />
        <div className="skeleton" style={{ width: 210, height: 12, marginTop: 8 }} />
      </div>
    );
  }

  if (!quote) {
    if (!error) return null;
    return (
      <div className="price-tag price-tag-muted" role="status">
        <span className="price-note">
          {error.status === 503 ? 'Add FINNHUB_API_KEY to show the stock price.' : error.message}
        </span>
        {error.status !== 503 && (
          <button type="button" className="icon-btn" onClick={onRefresh} disabled={refreshing} aria-label="Retry loading the stock price">
            <IconRefresh size={14} />
          </button>
        )}
      </div>
    );
  }

  const dir = quote.change > 0 ? 'up' : quote.change < 0 ? 'down' : 'flat';
  const arrow = dir === 'up' ? '▲' : dir === 'down' ? '▼' : '';

  return (
    <div className="price-tag" aria-label={`${quote.symbol} stock price`}>
      <div className="price-row">
        <span className={`price-value num ${flash}`} aria-live="polite">{formatPrice(quote.price)}</span>
        <span className={`price-change num tone-${dir === 'up' ? 'positive' : dir === 'down' ? 'negative' : 'neutral'}`}>
          {arrow && <span aria-hidden="true">{arrow} </span>}
          {formatChange(quote.change)} ({formatChange(quote.change_percent, true)})
        </span>
        <button type="button" className="icon-btn" onClick={onRefresh} disabled={refreshing}
          aria-label="Refresh stock price" title="Refresh price">
          {refreshing ? <span className="spinner" style={{ width: 13, height: 13 }} /> : <IconRefresh size={14} />}
        </button>
      </div>
      <div className="price-meta">
        {quote.low != null && quote.high != null && (
          <span>Day <span className="num">{formatPrice(quote.low)}–{formatPrice(quote.high)}</span></span>
        )}
        {quote.as_of && <span>As of <time dateTime={quote.as_of}>{formatDateTime(quote.as_of)}</time></span>}
        <span className="price-source" title={SOURCE_NOTE}>Finnhub</span>
      </div>
      {error && <span className="price-note" role="status">Couldn&apos;t refresh: {error.message}</span>}
    </div>
  );
};

PriceTag.propTypes = {
  quote: PropTypes.shape({
    symbol: PropTypes.string,
    price: PropTypes.number,
    change: PropTypes.number,
    change_percent: PropTypes.number,
    high: PropTypes.number,
    low: PropTypes.number,
    as_of: PropTypes.string,
  }),
  error: PropTypes.object,
  loading: PropTypes.bool,
  refreshing: PropTypes.bool,
  onRefresh: PropTypes.func.isRequired,
};

export default PriceTag;
