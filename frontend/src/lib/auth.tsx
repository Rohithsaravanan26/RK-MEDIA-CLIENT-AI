"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { apiFetch, clearStoredTokens, getStoredToken, setStoredTokens } from "./api";

interface UserInfo {
  id: string;
  email: string;
  full_name: string;
  role: string;
  workspace_id: string;
}

interface AuthCtx {
  user: UserInfo | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const Context = createContext<AuthCtx>({
  user: null,
  loading: true,
  login: async () => {},
  logout: () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) {
      setLoading(false);
      return;
    }
    apiFetch<UserInfo>("/auth/me")
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  const login = async (email: string, password: string) => {
    const res = await apiFetch<{ access_token: string; refresh_token: string; user: UserInfo }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setStoredTokens(res.access_token, res.refresh_token);
    setUser(res.user);
  };

  const logout = () => {
    clearStoredTokens();
    setUser(null);
    if (typeof window !== "undefined") window.location.href = "/login";
  };

  return <Context.Provider value={{ user, loading, login, logout }}>{children}</Context.Provider>;
}

export const useAuth = () => useContext(Context);
