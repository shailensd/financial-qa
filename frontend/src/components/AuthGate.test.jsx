import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import AuthGate, { AccountMenu } from './AuthGate';
import * as api from '../services/api';

vi.mock('../services/api', () => ({ getAuthConfig: vi.fn(), setAuthTokenGetter: vi.fn() }));

// A stand-in for Clerk: `clerk.signedIn` decides which <Show> branch renders.
const clerk = vi.hoisted(() => ({ signedIn: false, userId: 'user_1', getToken: () => Promise.resolve('tok') }));
vi.mock('@clerk/react', () => ({
  ClerkProvider: ({ children, publishableKey }) => <div data-testid="clerk" data-key={publishableKey}>{children}</div>,
  ClerkLoading: () => null,
  ClerkFailed: () => null,
  ClerkLoaded: ({ children }) => children,
  Show: ({ when, children }) => ((when === 'signed-in') === clerk.signedIn ? children : null),
  SignIn: () => <div>Clerk sign-in form</div>,
  UserButton: () => <button type="button">Account</button>,
  useAuth: () => ({ getToken: clerk.getToken, userId: clerk.signedIn ? clerk.userId : null }),
}));

const Workspace = () => <div>Workspace <AccountMenu /></div>;

beforeEach(() => {
  vi.clearAllMocks();
  clerk.signedIn = false;
});

describe('AuthGate', () => {
  it('renders the app directly when the backend has sign-in off', async () => {
    vi.mocked(api.getAuthConfig).mockResolvedValue({ provider: null, publishable_key: null });
    render(<AuthGate><Workspace /></AuthGate>);
    expect(await screen.findByText(/Workspace/)).toBeInTheDocument();
    expect(screen.queryByTestId('clerk')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Account' })).not.toBeInTheDocument();
    expect(api.setAuthTokenGetter).not.toHaveBeenCalledWith(expect.any(Function));
  });

  it('shows the sign-in screen, not the app, to signed-out users', async () => {
    vi.mocked(api.getAuthConfig).mockResolvedValue({ provider: 'clerk', publishable_key: 'pk_test_abc' });
    render(<AuthGate><Workspace /></AuthGate>);
    expect(await screen.findByText('Clerk sign-in form')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /Research a company/ })).toBeInTheDocument();
    expect(screen.getByTestId('clerk')).toHaveAttribute('data-key', 'pk_test_abc');
    expect(screen.queryByText(/Workspace/)).not.toBeInTheDocument();
  });

  it('shows the app with an account menu, and sends the session token, once signed in', async () => {
    clerk.signedIn = true;
    vi.mocked(api.getAuthConfig).mockResolvedValue({ provider: 'clerk', publishable_key: 'pk_test_abc' });
    const { unmount } = render(<AuthGate><Workspace /></AuthGate>);
    expect(await screen.findByText(/Workspace/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Account' })).toBeInTheDocument();
    expect(screen.queryByText('Clerk sign-in form')).not.toBeInTheDocument();
    expect(api.setAuthTokenGetter).toHaveBeenCalledWith(clerk.getToken);
    unmount();
    expect(api.setAuthTokenGetter).toHaveBeenLastCalledWith(null);
  });

  it('explains when the backend is unreachable, and retries', async () => {
    vi.mocked(api.getAuthConfig)
      .mockRejectedValueOnce({ message: 'Network error - unable to reach the server' })
      .mockResolvedValueOnce({ provider: null });
    render(<AuthGate><Workspace /></AuthGate>);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Can't reach the research service/);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/Workspace/)).toBeInTheDocument();
  });
});
