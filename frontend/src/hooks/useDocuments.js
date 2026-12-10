import { useCallback, useEffect, useRef, useState } from 'react';
import { deleteDocument, listDocuments, uploadDocument } from '../services/api';

const POLL_MS = 2000;
const isActive = (d) => d.status === 'queued' || d.status === 'processing';

/**
 * Documents for one company. Polls while any document is still being processed
 * and calls `onChange` when a document finishes (so counts elsewhere can refresh).
 */
const useDocuments = (companyId, onChange) => {
  const [documents, setDocuments] = useState([]);
  const [uploads, setUploads] = useState([]); // [{name, progress}]
  const [error, setError] = useState(null);
  const [loaded, setLoaded] = useState(false); // first fetch finished (until then, counts are unknown)
  const onChangeRef = useRef(onChange);
  useEffect(() => { onChangeRef.current = onChange; }, [onChange]);

  const refresh = useCallback(async () => {
    if (!companyId) return;
    try {
      const docs = await listDocuments(companyId);
      setDocuments((prev) => {
        const finished = prev.some((p) => isActive(p) && docs.find((d) => d.id === p.id && !isActive(d)));
        if (finished) onChangeRef.current?.();
        return docs;
      });
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoaded(true);
    }
  }, [companyId]);

  // Initial fetch (the workspace is keyed by company, so state starts fresh per company).
  useEffect(() => { refresh(); }, [refresh]);

  const anyActive = documents.some(isActive);
  useEffect(() => {
    if (!anyActive) return undefined;
    const t = setInterval(refresh, POLL_MS);
    return () => clearInterval(t);
  }, [anyActive, refresh]);

  const upload = useCallback(async (files, options) => {
    setError(null);
    for (const file of files) {
      setUploads((u) => [...u, { name: file.name, progress: 0 }]);
      try {
        await uploadDocument(companyId, file, { ...options, title: files.length === 1 ? options?.title : undefined },
          (p) => setUploads((u) => u.map((x) => (x.name === file.name ? { ...x, progress: p } : x))));
      } catch (err) {
        setError({ message: `${file.name}: ${err.message}` });
      } finally {
        setUploads((u) => u.filter((x) => x.name !== file.name));
      }
    }
    await refresh();
    onChangeRef.current?.();
  }, [companyId, refresh]);

  const remove = useCallback(async (id) => {
    await deleteDocument(id);
    await refresh();
    onChangeRef.current?.();
  }, [refresh]);

  return { documents, uploads, upload, remove, refresh, error, loaded };
};

export default useDocuments;
