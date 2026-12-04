import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ApiError, type Lang } from "../api";
import { useAuth } from "../auth";

export default function Login() {
  const { t, i18n } = useTranslation();
  const { login, register, changeLanguage } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(email, password);
      else await register(email, password, name, i18n.language as Lang);
    } catch (err) {
      const s = err instanceof ApiError ? err.status : 0;
      setError(s === 401 ? t("auth.loginFailed") : s === 409 ? t("auth.emailTaken") : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-dvh items-center justify-center bg-gradient-to-b from-brand-50 to-slate-100 px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <img src="/favicon.svg" alt="" className="mx-auto mb-2 h-14 w-14" />
          <h1 className="text-3xl font-bold text-brand-800">{t("app.name")}</h1>
          <p className="text-slate-500">{t("app.tagline")}</p>
        </div>
        <form onSubmit={submit} className="card space-y-3 p-6">
          <h2 className="text-lg font-semibold">{mode === "login" ? t("auth.login") : t("auth.register")}</h2>
          {mode === "register" && (
            <div>
              <label className="label" htmlFor="name">{t("auth.name")}</label>
              <input id="name" className="input" value={name} onChange={(e) => setName(e.target.value)} required />
            </div>
          )}
          <div>
            <label className="label" htmlFor="email">{t("auth.email")}</label>
            <input id="email" type="email" dir="ltr" className="input" value={email} autoComplete="email"
              onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="password">{t("auth.password")}</label>
            <input id="password" type="password" dir="ltr" className="input" value={password}
              minLength={mode === "register" ? 8 : undefined}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              onChange={(e) => setPassword(e.target.value)} required />
            {mode === "register" && <p className="mt-1 text-xs text-slate-500">{t("auth.passwordHint")}</p>}
          </div>
          {error && <p className="rounded-lg bg-red-50 p-2 text-sm text-red-700">{error}</p>}
          <button className="btn-primary w-full" disabled={busy}>
            {mode === "login" ? t("auth.login") : t("auth.register")}
          </button>
          <p className="text-center text-sm text-slate-600">
            {mode === "login" ? t("auth.noAccount") : t("auth.haveAccount")}{" "}
            <button type="button" className="font-semibold text-brand-700"
              onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? t("auth.register") : t("auth.login")}
            </button>
          </p>
        </form>
        <p className="mt-4 text-center text-xs text-slate-500" dir="ltr">{t("auth.demoHint")}</p>
        <div className="mt-2 text-center">
          <button className="text-sm text-brand-700" onClick={() => changeLanguage(i18n.language === "ar" ? "en" : "ar")}>
            {t("nav.language")}
          </button>
        </div>
      </div>
    </div>
  );
}
