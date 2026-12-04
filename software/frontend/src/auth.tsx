import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, setToken, type Lang, type User } from "./api";
import { setLanguage } from "./i18n";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, name: string, language: Lang) => Promise<void>;
  logout: () => void;
  changeLanguage: (l: Lang) => void;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(!!getToken());

  const loadMe = useCallback(async () => {
    const me = await api<User>("/auth/me");
    setUser(me);
    setLanguage(me.language);
  }, []);

  useEffect(() => {
    if (getToken()) loadMe().catch(() => setToken(null)).finally(() => setLoading(false));
    const onLogout = () => setUser(null);
    window.addEventListener("khazzan:logout", onLogout);
    return () => window.removeEventListener("khazzan:logout", onLogout);
  }, [loadMe]);

  const login = async (email: string, password: string) => {
    const r = await api<{ access_token: string }>("/auth/login", { method: "POST", body: { email, password } });
    setToken(r.access_token);
    await loadMe();
  };
  const register = async (email: string, password: string, name: string, language: Lang) => {
    const r = await api<{ access_token: string }>("/auth/register", {
      method: "POST", body: { email, password, name, language },
    });
    setToken(r.access_token);
    await loadMe();
  };
  const logout = () => { setToken(null); setUser(null); };
  const changeLanguage = (l: Lang) => {
    setLanguage(l);
    if (user) {
      setUser({ ...user, language: l });
      api("/auth/me", { method: "PATCH", body: { language: l } }).catch(() => undefined);
    }
  };

  return <Ctx.Provider value={{ user, loading, login, register, logout, changeLanguage }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}
