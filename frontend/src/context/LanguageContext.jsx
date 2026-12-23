import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import en from '../i18n/en'
import hi from '../i18n/hi'
import mr from '../i18n/mr'
import kn from '../i18n/kn'

export const LANGUAGE_STORAGE_KEY = 'agriclaim-language'
export const SUPPORTED_LANGUAGES = ['en', 'hi', 'mr', 'kn']

export const LANGUAGE_OPTIONS = [
  { code: 'en', short: 'EN', label: 'English', speechLocale: 'en-US' },
  { code: 'hi', short: 'HI', label: 'हिन्दी', speechLocale: 'hi-IN' },
  { code: 'mr', short: 'MR', label: 'मराठी', speechLocale: 'mr-IN' },
  { code: 'kn', short: 'KN', label: 'ಕನ್ನಡ', speechLocale: 'kn-IN' },
]

const BUNDLES = { en, hi, mr, kn }

function detectInitialLanguage() {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      const saved = window.localStorage.getItem(LANGUAGE_STORAGE_KEY)
      if (saved && SUPPORTED_LANGUAGES.includes(saved)) {
        return saved
      }
    }
  } catch {
    // Ignore storage read errors
  }

  try {
    if (typeof navigator !== 'undefined') {
      const langs = Array.isArray(navigator.languages) && navigator.languages.length > 0
        ? navigator.languages
        : [navigator.language || 'en']
      for (const lang of langs) {
        const prefix = String(lang || '').toLowerCase().split(/[-_]/)[0]
        if (SUPPORTED_LANGUAGES.includes(prefix)) {
          return prefix
        }
      }
    }
  } catch {
    // Ignore navigator errors
  }

  return 'en'
}

function getNestedValue(obj, dotPath) {
  if (!obj || !dotPath) return undefined
  const parts = String(dotPath).split('.')
  let cur = obj
  for (const part of parts) {
    if (cur == null || typeof cur !== 'object') return undefined
    cur = cur[part]
  }
  return cur
}

const LanguageContext = createContext(null)

export function LanguageProvider({ children, initialLanguage = null }) {
  const [language, setLanguageState] = useState(() => {
    if (initialLanguage && SUPPORTED_LANGUAGES.includes(initialLanguage)) {
      return initialLanguage
    }
    return detectInitialLanguage()
  })

  useEffect(() => {
    try {
      if (typeof window !== 'undefined' && window.localStorage) {
        window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language)
      }
    } catch {
      // Ignore storage write errors
    }
    if (typeof document !== 'undefined' && document.documentElement) {
      document.documentElement.lang = language
    }
  }, [language])

  const setLanguage = useCallback((nextLang) => {
    const clean = String(nextLang || 'en').toLowerCase().trim()
    setLanguageState(SUPPORTED_LANGUAGES.includes(clean) ? clean : 'en')
  }, [])

  const t = useCallback(
    (key, vars = null) => {
      const activeBundle = BUNDLES[language] || BUNDLES.en
      let val = getNestedValue(activeBundle, key)
      if (val === undefined) {
        val = getNestedValue(BUNDLES.en, key)
      }
      if (typeof val !== 'string') {
        return key
      }
      if (vars && typeof vars === 'object') {
        return val.replace(/\{(\w+)\}/g, (_, k) =>
          vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : `{${k}}`
        )
      }
      return val
    },
    [language]
  )

  const currentOption = useMemo(
    () => LANGUAGE_OPTIONS.find((opt) => opt.code === language) || LANGUAGE_OPTIONS[0],
    [language]
  )

  const value = useMemo(
    () => ({
      language,
      setLanguage,
      t,
      speechLocale: currentOption.speechLocale,
      languageOptions: LANGUAGE_OPTIONS,
    }),
    [language, setLanguage, t, currentOption]
  )

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useLanguage() {
  const ctx = useContext(LanguageContext)
  if (!ctx) {
    // Graceful default if a standalone test mounts a child without LanguageProvider
    return {
      language: 'en',
      setLanguage: () => {},
      t: (key) => {
        const val = getNestedValue(BUNDLES.en, key)
        return typeof val === 'string' ? val : key
      },
      speechLocale: 'en-US',
      languageOptions: LANGUAGE_OPTIONS,
    }
  }
  return ctx
}
