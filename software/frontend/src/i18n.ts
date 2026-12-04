import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import ar from "./locales/ar.json";
import en from "./locales/en.json";
import type { Lang } from "./api";

const LANG_KEY = "khazzan.lang";

function saved(): Lang {
  try {
    const v = localStorage.getItem(LANG_KEY);
    return v === "en" ? "en" : "ar";
  } catch { return "ar"; }
}

function applyDir(l: Lang) {
  document.documentElement.lang = l;
  document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
}

i18n.use(initReactI18next).init({
  resources: { ar: { translation: ar }, en: { translation: en } },
  lng: saved(),
  fallbackLng: "ar",
  interpolation: { escapeValue: false },
});
applyDir(i18n.language as Lang);

export function setLanguage(l: Lang) {
  try { localStorage.setItem(LANG_KEY, l); } catch { /* ignore */ }
  applyDir(l);
  i18n.changeLanguage(l);
}

export default i18n;
