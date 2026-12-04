"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { API_URL, ApiError, api, refreshSession, setCsrfToken } from "@/lib/api";
import type { Session, User } from "@/lib/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, password: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (user: User) => void;
}

const AuthContext = createContext<AuthState | null>(null);

async function loadSession(): Promise<Session | null> {
  try {
    return await api<Session>("/auth/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401 && (await refreshSession())) {
      return api<Session>("/auth/me").catch(() => null);
    }
    return null;
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    loadSession().then((session) => {
      if (cancelled) return;
      setCsrfToken(session?.csrf_token ?? null);
      setUser(session?.user ?? null);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const applySession = useCallback((session: Session) => {
    setCsrfToken(session.csrf_token);
    setUser(session.user);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      applySession(await api<Session>("/auth/login", "POST", { email, password }));
    },
    [applySession],
  );

  const signup = useCallback(
    async (email: string, password: string, name: string) => {
      applySession(await api<Session>("/auth/signup", "POST", { email, password, name }));
    },
    [applySession],
  );

  const logout = useCallback(async () => {
    try {
      await api<void>("/auth/logout", "POST");
    } finally {
      setCsrfToken(null);
      setUser(null);
    }
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, signup, logout, setUser }),
    [user, loading, login, signup, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

export { API_URL };
