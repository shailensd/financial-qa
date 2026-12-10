import { useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import PropTypes from 'prop-types';
import {
  ClerkFailed, ClerkLoaded, ClerkLoading, ClerkProvider, Show, SignIn, UserButton, useAuth,
} from '@clerk/react';
import { getAuthConfig, setAuthTokenGetter } from '../services/api';
import { AuthContext } from '../lib/authContext';
import { IconAlert, IconCheck, IconLogo } from './Icons';
import './AuthGate.css';

/* ── Theme → Clerk appearance ────────────────────────────────────── */

const subscribeTheme = (onChange) => {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  return () => observer.disconnect();
};
const themeSnapshot = () => document.documentElement.getAttribute('data-theme') || 'light';

/** Clerk's sign-in and account UI, styled with the app's own design tokens (and following its theme). */
function useClerkAppearance() {
  const theme = useSyncExternalStore(subscribeTheme, themeSnapshot);
  return useMemo(() => {
    const css = getComputedStyle(document.documentElement);
    const token = (name) => css.getPropertyValue(name).trim();
    const variables = Object.fromEntries(Object.entries({
      colorPrimary: token('--accent'),
      colorBackground: token('--surface'),
      colorForeground: token('--text'),
      colorMutedForeground: token('--text-3'),
      colorNeutral: token('--text'),
      colorInput: token('--surface'),
      colorInputForeground: token('--text'),
      colorBorder: token('--border-strong'),
      colorDanger: token('--neg'),
      colorSuccess: token('--pos'),
      colorWarning: token('--warn'),
      borderRadius: token('--radius'),
      fontFamily: token('--font-sans'),
    }).filter(([, v]) => v));
    return { variables, elements: { cardBox: { boxShadow: 'var(--shadow-lg)' } }, theme };
  }, [theme]);
}

/* ── Screens ─────────────────────────────────────────────────────── */

function Splash() {
  return (
    <div className="auth-splash" role="status" aria-label="Loading">
      <IconLogo size={36} />
      <span className="spinner" aria-hidden="true" />
    </div>
  );
}

function AuthProblem({ title, children, onRetry }) {
  return (
    <div className="auth-splash">
      <div className="auth-alert" role="alert">
        <IconAlert />
        <div>
          <strong>{title}</strong> {children}
          {onRetry && (
            <div style={{ marginTop: 10 }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>Try again</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
AuthProblem.propTypes = { title: PropTypes.string.isRequired, children: PropTypes.node, onRetry: PropTypes.func };

function SignInScreen() {
  return (
    <div className="auth-page">
      <section className="auth-intro">
        <div className="auth-brand">
          <IconLogo size={32} />
          <span>FinDoc Intelligence</span>
        </div>
        <h1>Research a company from its own documents</h1>
        <p>Sign in to your private workspace. Your companies, filings and saved answers are visible only to you.</p>
        <ul className="auth-points">
          <li><IconCheck size={16} /> Cited answers from the filings you upload</li>
          <li><IconCheck size={16} /> Every figure checked against its source</li>
          <li><IconCheck size={16} /> News sentiment and the latest stock price</li>
        </ul>
      </section>
      <section className="auth-form" aria-label="Sign in">
        <SignIn routing="hash" withSignUp />
      </section>
    </div>
  );
}

/* ── Signed in ───────────────────────────────────────────────────── */

function SignedIn({ children }) {
  const { getToken, userId } = useAuth();
  // Set during render, not in an effect: the app's own effects (which fetch data) run before ours would.
  setAuthTokenGetter(getToken);
  useEffect(() => () => setAuthTokenGetter(null), []);
  const value = useMemo(() => ({ enabled: true }), []);
  // Keyed by user, so switching accounts starts from a clean slate.
  return <AuthContext.Provider value={value}><div key={userId} className="auth-root">{children}</div></AuthContext.Provider>;
}
SignedIn.propTypes = { children: PropTypes.node };

/** The signed-in user's avatar menu (manage account, sign out). Renders nothing when sign-in is off. */
export function AccountMenu() {
  const { enabled } = useContext(AuthContext);
  if (!enabled) return null;
  return (
    <span className="account-menu">
      <UserButton appearance={{ elements: { avatarBox: { width: 28, height: 28 } } }} />
    </span>
  );
}

function ClerkGate({ publishableKey, children }) {
  const appearance = useClerkAppearance();
  return (
    <ClerkProvider publishableKey={publishableKey} afterSignOutUrl="/" appearance={appearance}>
      <ClerkLoading><Splash /></ClerkLoading>
      <ClerkFailed>
        <AuthProblem title="Sign-in couldn't load." onRetry={() => window.location.reload()}>
          Check your connection, or whether a browser extension is blocking it.
        </AuthProblem>
      </ClerkFailed>
      <ClerkLoaded>
        <Show when="signed-out"><SignInScreen /></Show>
        <Show when="signed-in"><SignedIn>{children}</SignedIn></Show>
      </ClerkLoaded>
    </ClerkProvider>
  );
}
ClerkGate.propTypes = { publishableKey: PropTypes.string.isRequired, children: PropTypes.node };

/**
 * Asks the backend whether sign-in is required. If it is, users sign in with Clerk
 * before the app renders, and every API call carries their session token.
 * If not (no CLERK_PUBLISHABLE_KEY), the app runs as before, without sign-in.
 */
export default function AuthGate({ children }) {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    setError(null);
    getAuthConfig().then(setConfig, setError);
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(load, [load]);

  if (error) {
    return (
      <AuthProblem title="Can't reach the research service." onRetry={load}>
        {error.message}. Check that the backend is running.
      </AuthProblem>
    );
  }
  if (!config) return <Splash />;
  if (config.provider !== 'clerk') return children;
  return <ClerkGate publishableKey={config.publishable_key}>{children}</ClerkGate>;
}
AuthGate.propTypes = { children: PropTypes.node };
