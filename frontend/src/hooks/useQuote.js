import { useCallback, useEffect, useRef, useState } from 'react';
import { getQuote } from '../services/api';

const AUTO_REFRESH_MS = 60_000;

/**
 * Latest stock price for a company with a ticker. Fetched on load, on demand,
 * and every minute while the page is visible (the backend caches for ~30 s).
 */
const useQuote = (companyId, enabled) => {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(Boolean(enabled));
  const [refreshing, setRefreshing] = useState(false);
  const busy = useRef(false);

  const fetchQuote = useCallback(async (manual = false) => {
    if (!enabled || busy.current) return;
    busy.current = true;
    if (manual) setRefreshing(true);
    try {
      setData(await getQuote(companyId));
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      busy.current = false;
      setLoading(false);
      setRefreshing(false);
    }
  }, [companyId, enabled]);

  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { fetchQuote(); }, [fetchQuote]);

  useEffect(() => {
    if (!enabled) return undefined;
    const t = setInterval(() => { if (!document.hidden) fetchQuote(); }, AUTO_REFRESH_MS);
    return () => clearInterval(t);
  }, [enabled, fetchQuote]);

  return { data, error, loading, refreshing, refresh: () => fetchQuote(true) };
};

export default useQuote;
