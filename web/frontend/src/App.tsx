import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "./auth";
import ChatPanel from "./components/ChatPanel";
import AlertsPage from "./pages/Alerts";
import Dashboard from "./pages/Dashboard";
import Login from "./pages/Login";
import Research from "./pages/Research";
import Setup from "./pages/Setup";

function Shell() {
  const { t, i18n } = useTranslation();
  const { user, logout, changeLanguage } = useAuth();
  const links = [
    { to: "/", label: t("nav.dashboard"), end: true },
    { to: "/alerts", label: t("nav.alerts") },
    { to: "/setup", label: t("nav.setup") },
    { to: "/research", label: t("nav.research") },
  ];
  return (
    <div className="min-h-dvh pb-24">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          <div className="me-auto leading-tight">
            <div className="text-lg font-bold text-brand-800">{t("app.name")}</div>
            <div className="hidden text-xs text-slate-500 sm:block">{user?.name}</div>
          </div>
          <nav className="hidden gap-1 md:flex">
            {links.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.end}
                className={({ isActive }) => `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-100"}`}>
                {l.label}
              </NavLink>
            ))}
          </nav>
          <button className="btn-ghost px-3" onClick={() => changeLanguage(i18n.language === "ar" ? "en" : "ar")}>
            {t("nav.language")}
          </button>
          <button className="btn-ghost px-3" onClick={logout}>{t("nav.logout")}</button>
        </div>
        {/* mobile navigation */}
        <nav className="flex gap-1 overflow-x-auto px-3 pb-2 md:hidden">
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end}
              className={({ isActive }) => `shrink-0 rounded-full px-4 py-1.5 text-sm font-medium ${isActive ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-700"}`}>
              {l.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-4">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/setup" element={<Setup />} />
          <Route path="/research" element={<Research />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <ChatPanel />
    </div>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  const { t } = useTranslation();
  if (loading) return <div className="p-8 text-center text-slate-500">{t("common.loading")}</div>;
  if (!user) return <Login />;
  return <Shell />;
}
