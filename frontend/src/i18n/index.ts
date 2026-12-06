import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import enRaw from "./en.json";
import taRaw from "./ta.json";

type NestedValue = string | { value: string; review?: string } | { [key: string]: NestedValue };

/** Flatten `{ value, review: "needed" }` Tamil leaves into plain strings for i18next. */
export function extractTranslations(node: Record<string, NestedValue>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, val] of Object.entries(node)) {
    if (typeof val === "string") {
      out[key] = val;
    } else if (val && typeof val === "object" && "value" in val && typeof val.value === "string") {
      out[key] = val.value;
    } else if (val && typeof val === "object") {
      out[key] = extractTranslations(val as Record<string, NestedValue>);
    }
  }
  return out;
}

const LANG_STORAGE_KEY = "arogyapath_lang";
const savedLang =
  typeof window !== "undefined" ? window.localStorage.getItem(LANG_STORAGE_KEY) : null;
const initialLang = savedLang === "en" || savedLang === "ta" ? savedLang : "ta";

i18n.use(initReactI18next).init({
  resources: {
    ta: { translation: extractTranslations(taRaw as Record<string, NestedValue>) },
    en: { translation: enRaw },
  },
  lng: initialLang,
  fallbackLng: "en",
  interpolation: {
    escapeValue: false,
  },
});

export function setAppLanguage(lang: "ta" | "en"): void {
  void i18n.changeLanguage(lang);
  if (typeof window !== "undefined") {
    window.localStorage.setItem(LANG_STORAGE_KEY, lang);
    document.documentElement.lang = lang;
  }
}

export default i18n;
