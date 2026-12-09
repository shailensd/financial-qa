import { useCallback, useEffect, useState } from 'react';
import { getSentiment, refreshNews } from '../services/api';

const useSentiment = (companyId) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    try {
      setData(await getSentiment(companyId));
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { load(); }, [load]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setError(null);
    try {
      const result = await refreshNews(companyId);
      setData(result.sentiment);
      return result;
    } catch (err) {
      setError(err);
      return null;
    } finally {
      setRefreshing(false);
    }
  }, [companyId]);

  return { data, loading, refreshing, error, refresh };
};

export default useSentiment;
