import { useCallback, useEffect, useState } from 'react';
import { createCompany, deleteCompany, listCompanies } from '../services/api';

const SELECTED_KEY = 'selected_company_id';

/** Company list + current selection (persisted in localStorage). */
const useCompanies = () => {
  const [companies, setCompanies] = useState([]);
  const [selectedId, setSelectedId] = useState(() => {
    const stored = Number(localStorage.getItem(SELECTED_KEY));
    return Number.isFinite(stored) && stored > 0 ? stored : null;
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const data = await listCompanies();
      setCompanies(data);
      setError(null);
      setSelectedId((current) => {
        if (current && data.some((c) => c.id === current)) return current;
        return data[0]?.id ?? null;
      });
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { refresh(); }, [refresh]);

  useEffect(() => {
    if (selectedId) localStorage.setItem(SELECTED_KEY, String(selectedId));
    else localStorage.removeItem(SELECTED_KEY);
  }, [selectedId]);

  const add = useCallback(async (body) => {
    const company = await createCompany(body);
    await refresh();
    setSelectedId(company.id);
    return company;
  }, [refresh]);

  const remove = useCallback(async (id) => {
    await deleteCompany(id);
    setSelectedId((current) => (current === id ? null : current));
    await refresh();
  }, [refresh]);

  return {
    companies,
    selected: companies.find((c) => c.id === selectedId) || null,
    select: setSelectedId,
    add,
    remove,
    refresh,
    loading,
    error,
  };
};

export default useCompanies;
