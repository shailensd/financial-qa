import { useEffect, useState } from 'react';
import { getModels } from '../services/api';

/**
 * Which LLMs the backend can use. Users don't pick models: the backend routes each
 * step (planning, calculations, answer…) to the best available one. This is only used
 * to warn when no model is configured at all.
 */
const useModels = () => {
  const [models, setModels] = useState(null);
  const [routing, setRouting] = useState({});
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getModels()
      .then((data) => {
        if (cancelled) return;
        setModels(data.models || []);
        setRouting(data.routing || {});
      })
      .catch((err) => !cancelled && setError(err));
    return () => { cancelled = true; };
  }, []);

  return {
    loaded: models !== null,
    available: (models || []).filter((m) => m.available),
    routing,
    error,
  };
};

export default useModels;
