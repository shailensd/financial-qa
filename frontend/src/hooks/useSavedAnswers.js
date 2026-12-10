import { useCallback, useEffect, useState } from 'react';
import { deleteSavedAnswer, listSavedAnswers, saveAnswer } from '../services/api';

/** Answers the user saved for one company (stored in the database, newest first). */
const useSavedAnswers = (companyId) => {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    if (!companyId) return;
    try {
      setItems(await listSavedAnswers(companyId));
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { load(); }, [load]);

  const save = useCallback(async ({ question, answer, askedAt }) => {
    const saved = await saveAnswer(companyId, { question, answer, asked_at: askedAt });
    setItems((prev) => [saved, ...prev]);
    return saved;
  }, [companyId]);

  const remove = useCallback(async (id) => {
    await deleteSavedAnswer(id);
    setItems((prev) => prev.filter((s) => s.id !== id));
  }, []);

  return { items, loading, error, save, remove, reload: load };
};

export default useSavedAnswers;
