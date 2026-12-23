import { useLanguage } from '../context/LanguageContext'

export default function LanguageSwitcher({ variant = 'light' }) {
  const { language, setLanguage, languageOptions, t } = useLanguage()

  const containerClasses =
    variant === 'sidebar'
      ? 'inline-flex items-center rounded-full border border-white/25 bg-white/10 p-0.5'
      : 'inline-flex items-center rounded-full border border-[#e5e7eb] bg-[#f9fafb] p-0.5 dark:border-[#2a332a] dark:bg-[#181c18]'

  const getButtonClasses = (active) => {
    if (variant === 'sidebar') {
      return active
        ? 'rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-[#2d5016] shadow-xs transition'
        : 'rounded-full px-2.5 py-1 text-[11px] font-medium text-white/90 transition hover:bg-white/15 hover:text-white'
    }
    return active
      ? 'rounded-full bg-[#2d5016] px-2.5 py-1 text-[11px] font-semibold text-white transition dark:bg-[#166534]'
      : 'rounded-full px-2.5 py-1 text-[11px] font-medium text-[#556254] transition hover:text-[#1f291e] dark:text-[#a8b5a6] dark:hover:text-white'
  }

  return (
    <div
      className={containerClasses}
      role="group"
      aria-label={t('common.languageLabel')}
    >
      {languageOptions.map((opt) => {
        const active = language === opt.code
        return (
          <button
            key={opt.code}
            type="button"
            onClick={() => setLanguage(opt.code)}
            aria-pressed={active}
            title={opt.nativeName}
            data-testid={`lang-btn-${opt.code}`}
            className={getButtonClasses(active)}
          >
            {opt.shortLabel}
          </button>
        )
      })}
    </div>
  )
}
