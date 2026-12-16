import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ApiError, type Lang } from "../api";
import { useAuth } from "../auth";
import { useTheme } from "../theme";
import Icon from "../components/Icon";

export default function Login() {
  const { t, i18n } = useTranslation();
  const { login, register, changeLanguage } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [visible,setVisible]=useState(false);
  const theme = useTheme();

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
    <div className="auth-screen">
      <div className="auth-form-wrap">
        <a href="/" className="auth-brand" aria-label="Khazzan"><img src="/favicon.svg" alt=""/><strong>خزّان</strong><span>KHAZZAN</span></a>
        <form onSubmit={submit} className="card auth-card">
          {import.meta.env.PROD && !import.meta.env.VITE_API_BASE_URL && <p className="notice warn">{i18n.language === "ar" ? "الخادم غير مهيأ لهذا النشر. يلزم إعداد عنوان API آمن قبل تسجيل الدخول." : "API not configured. Configure a secure API origin before signing in."}</p>}
          <h2 className="auth-title">{mode === "login" ? t("auth.login") : t("auth.register")}</h2>
          {mode === "register" && (
            <div>
              <label className="label" htmlFor="name">{t("auth.name")}</label>
              <input id="name" autoComplete="name" className="input" value={name} onChange={(e) => setName(e.target.value)} required />
            </div>
          )}
          <div>
            <label className="label" htmlFor="email">{t("auth.email")}</label>
            <input id="email" type="email" dir="ltr" className="input" value={email} autoComplete="email"
              onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="password">{t("auth.password")}</label>
            <div className="password-field"><input id="password" type={visible?"text":"password"} dir="ltr" className="input" value={password}
              minLength={mode === "register" ? 8 : undefined}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              onChange={(e) => setPassword(e.target.value)} required /><button type="button" className="password-toggle" aria-pressed={visible} aria-label={i18n.language==="ar"?(visible?"إخفاء كلمة المرور":"إظهار كلمة المرور"):(visible?"Hide password":"Show password")} onClick={()=>setVisible(!visible)}><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>{visible&&<path d="m3 3 18 18"/>}</svg></button></div>
            {mode === "register" && <p className="field-hint">{t("auth.passwordHint")}</p>}
          </div>
          {error && <p role="alert" className="notice danger">{error}</p>}
          <button className="btn-primary w-full" disabled={busy}>
            {mode === "login" ? t("auth.login") : t("auth.register")}
          </button>
          <p className="auth-switch">
            {mode === "login" ? t("auth.noAccount") : t("auth.haveAccount")}{" "}
            <button type="button" className="text-link"
              onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? t("auth.register") : t("auth.login")}
            </button>
          </p>
        </form>
        {import.meta.env.DEV && <a className="design-preview-link" href="/design-preview">{i18n.language === "ar" ? "معاينة التصميم دون بيانات أو تسجيل" : "Preview design without data or sign-in"}</a>}
        <div className="auth-prefs">
          <button className="chip-button" onClick={() => changeLanguage(i18n.language === "ar" ? "en" : "ar")}>
            {t("nav.language")}
          </button>
          <button className="chip-button" onClick={theme.toggle} aria-label={i18n.language === "ar" ? "تبديل المظهر" : "Toggle theme"}>
            <Icon name={theme.theme === "dark" ? "sun" : "moon"} size={15} />{theme.theme === "dark" ? (i18n.language === "ar" ? "فاتح" : "Light") : (i18n.language === "ar" ? "داكن" : "Dark")}
          </button>
        </div>
      </div>
    </div>
  );
}
