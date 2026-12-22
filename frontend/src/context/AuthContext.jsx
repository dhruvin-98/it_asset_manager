import { createContext, useCallback, useContext, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { authApi, getToken, setToken, subscribeToken } from '../api/client.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const token = useSyncExternalStore(subscribeToken, getToken);
  const [session, setSession] = useState(null);
  const [pending, setPending] = useState(false);
  const operation = useRef(0);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    authApi.me({ signal: controller.signal, accessToken: token })
      .then((user) => {
        if (!controller.signal.aborted && getToken() === token) setSession({ token, user });
      })
      .catch(() => {
        if (!controller.signal.aborted && getToken() === token) setSession({ token, user: null });
      });
    return () => controller.abort();
  }, [token]);

  const login = useCallback(async (credentials) => {
    const attempt = ++operation.current;
    setPending(true);
    try {
      const result = await authApi.login(credentials);
      if (attempt !== operation.current) throw new DOMException('Login superseded', 'AbortError');
      setSession({ token: result.access_token, user: result.user });
      setToken(result.access_token);
      return result.user;
    } finally {
      if (attempt === operation.current) setPending(false);
    }
  }, []);

  const register = useCallback((details) => authApi.register(details), []);

  const logout = useCallback(async () => {
    ++operation.current;
    setPending(false);
    const previous = getToken();
    setToken(null);
    setSession(null);
    if (previous) {
      // Local logout completes even if the server cannot acknowledge it.
      await authApi.logout(previous).catch(() => {});
    }
  }, []);

  const user = token && session?.token === token ? session.user : null;
  const isLoading = pending || Boolean(token && session?.token !== token);

  return (
    <AuthContext.Provider value={{
      user, token, login, register, logout, isAuthenticated: Boolean(user && token), isLoading,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
}
