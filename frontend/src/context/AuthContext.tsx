import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api, setUnauthorizedHandler } from '../lib/api';
import { TOKEN_STORAGE_KEY } from '../lib/constants';
import type { ProfileResponse, ProfileUpdateRequest, SignupRequest } from '../types/api';

interface AuthContextValue {
  token: string | null;
  profile: ProfileResponse | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (payload: SignupRequest) => Promise<void>;
  logout: () => void;
  refreshProfile: () => Promise<void>;
  updateProfile: (payload: ProfileUpdateRequest) => Promise<ProfileResponse>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // Trade-off documented in docs/ARCHITECTURE.md: bearer JWT stored in localStorage for SPA persistence.
  // Mitigated via strict text rendering (zero dangerouslySetInnerHTML) and Content-Security-Policy readiness.
  const [token, setToken] = useState<string | null>(() => {
    try {
      return localStorage.getItem(TOKEN_STORAGE_KEY);
    } catch {
      return null;
    }
  });
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(token));

  const logout = useCallback(() => {
    setToken(null);
    setProfile(null);
    try {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const refreshProfile = useCallback(async () => {
    if (!token) {
      setProfile(null);
      setLoading(false);
      return;
    }
    try {
      const p = await api.getProfile(token);
      setProfile(p);
    } catch {
      // 401 handler already logs out
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void refreshProfile();
  }, [refreshProfile]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login(email, password);
    localStorage.setItem(TOKEN_STORAGE_KEY, res.token);
    setToken(res.token);
    setProfile(res.profile);
  }, []);

  const signup = useCallback(async (payload: SignupRequest) => {
    const res = await api.signup(payload);
    localStorage.setItem(TOKEN_STORAGE_KEY, res.token);
    setToken(res.token);
    setProfile(res.profile);
  }, []);

  const updateProfile = useCallback(
    async (payload: ProfileUpdateRequest) => {
      if (!token) throw new Error('Not authenticated.');
      const updated = await api.updateProfile(token, payload);
      setProfile(updated);
      return updated;
    },
    [token],
  );

  return (
    <AuthContext.Provider
      value={{ token, profile, loading, login, signup, logout, refreshProfile, updateProfile }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
