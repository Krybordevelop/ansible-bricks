import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useLocation } from 'react-router-dom';
import {
  authApi,
  clearAccessToken,
  getAccessToken,
  registerSessionHandlers,
} from '../lib/api-client';
import type { LoginRequest, UserResponse } from '../types/api';

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated';

export interface AuthContextValue {
  user: UserResponse | null;
  status: AuthStatus;
  login: (payload: LoginRequest) => Promise<UserResponse>;
  logout: () => Promise<void>;
  updateCurrentUser: (updated: UserResponse) => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

interface AuthProviderProps {
  children: ReactNode;
  initialUser?: UserResponse | null;
}

export function AuthProvider({ children, initialUser }: AuthProviderProps) {
  const location = useLocation();
  const isInitialLoginRoute = location.pathname === '/login';

  const [user, setUser] = useState<UserResponse | null>(() =>
    initialUser !== undefined ? initialUser : null
  );
  const [status, setStatus] = useState<AuthStatus>(() => {
    if (initialUser !== undefined) {
      return initialUser ? 'authenticated' : 'unauthenticated';
    }
    if (isInitialLoginRoute && getAccessToken() === null) {
      return 'unauthenticated';
    }
    return 'loading';
  });

  const hydratedRef = useRef(initialUser !== undefined || isInitialLoginRoute);

  useEffect(() => {
    return registerSessionHandlers({
      onRefreshed: (session) => {
        setUser(session.user);
        setStatus('authenticated');
      },
      onExpired: () => {
        setUser(null);
        setStatus('unauthenticated');
      },
    });
  }, []);

  useEffect(() => {
    if (hydratedRef.current || status !== 'loading') {
      return;
    }

    let active = true;
    void authApi
      .refresh()
      .then((session) => {
        hydratedRef.current = true;
        if (!active) {
          return;
        }
        setUser(session.user);
        setStatus('authenticated');
      })
      .catch(() => {
        hydratedRef.current = true;
        if (!active) {
          return;
        }
        clearAccessToken();
        setUser(null);
        setStatus('unauthenticated');
      });

    return () => {
      active = false;
    };
  }, [status]);

  const login = useCallback(async (payload: LoginRequest): Promise<UserResponse> => {
    const session = await authApi.login(payload);
    hydratedRef.current = true;
    setUser(session.user);
    setStatus('authenticated');
    return session.user;
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    try {
      await authApi.logout();
    } finally {
      hydratedRef.current = true;
      clearAccessToken();
      setUser(null);
      setStatus('unauthenticated');
    }
  }, []);

  const updateCurrentUser = useCallback((updated: UserResponse) => {
    setUser((prev) => (prev && prev.id === updated.id ? updated : prev));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      login,
      logout,
      updateCurrentUser,
    }),
    [user, status, login, logout, updateCurrentUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
