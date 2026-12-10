import { createContext } from 'react';

/** `enabled` is true when the backend requires Clerk sign-in (see AuthGate). */
export const AuthContext = createContext({ enabled: false });
