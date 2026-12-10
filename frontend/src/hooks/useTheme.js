import { useCallback, useEffect, useState } from 'react';

const current = () => document.documentElement.getAttribute('data-theme') || 'light';

/** Light/dark theme. index.html applies it before first paint; this keeps it in sync. */
const useTheme = () => {
  const [theme, setTheme] = useState(current);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => {
      m.setAttribute('content', theme === 'dark' ? '#0b0f16' : '#f5f6f8');
    });
  }, [theme]);

  const toggle = useCallback(() => {
    setTheme((t) => {
      const next = t === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('theme', next); } catch { /* ignore */ }
      return next;
    });
  }, []);

  return { theme, toggle };
};

export default useTheme;
