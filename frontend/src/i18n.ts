import i18n, { type BackendModule, type ResourceKey } from "i18next";
import { initReactI18next } from 'react-i18next'
import LanguageDetector from "i18next-browser-languagedetector";

// English is the fallback for every language, so it is always part of the main file.
import enTranslation from "./locales/en.json";

// Every other language is a file of its own that is loaded when it is used.
const locales = import.meta.glob<ResourceKey>(["./locales/*.json", "!./locales/en.json"], { import: "default" });

const localeLoader: BackendModule = {
  type: "backend",
  init() {},
  read(language, _namespace, callback) {
    const load = locales[`./locales/${language}.json`];
    // On an error, i18next shows the English texts.
    if (!load) return callback(new Error(`No translations for "${language}"`), false);
    load().then((texts) => callback(null, texts), (error: Error) => callback(error, false));
  },
};

// Files that import this one wait until the language is loaded, so the app never starts with English texts or keys.
await i18n
  .use(localeLoader)
  .use(LanguageDetector) // detect language automatically
  .use(initReactI18next)
  .init({
    resources: { en: { translation: enTranslation } },
    partialBundledLanguages: true, // use the loader for languages that are not in resources
    load: "languageOnly", // "de-DE" uses de.json
    fallbackLng: "en",
    interpolation: {
      escapeValue: false,
    },
    detection: {
      order: ["localStorage", "navigator"],
      caches: ["localStorage"],
    },
  });

export default i18n;
