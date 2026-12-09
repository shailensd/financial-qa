import { useEffect, useState } from 'react';
import { getModels } from '../services/api';

/** Models the backend has configured; only `available` ones can be selected. */
const useModels = () => {
  const [models, setModels] = useState([]);
  const [defaultModel, setDefaultModel] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getModels()
      .then((data) => {
        if (cancelled) return;
        setModels(data.models || []);
        setDefaultModel(data.default || null);
      })
      .catch((err) => !cancelled && setError(err));
    return () => { cancelled = true; };
  }, []);

  return { models, available: models.filter((m) => m.available), defaultModel, error };
};

export default useModels;
