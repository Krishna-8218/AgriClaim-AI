import { AlertTriangle, Info, XCircle } from 'lucide-react'

export default function WarningBanner({
  variant = 'warning',
  title,
  items = [],
  children,
}) {
  const styles = {
    warning: {
      wrapper:
        'border-[#e5c983] bg-[#f4e4bc]/45 text-[#1f291e] dark:border-[#fde68a]/35 dark:bg-[#181c18] dark:text-[#eef2ec]',
      icon: (
        <AlertTriangle className="h-5 w-5 shrink-0 text-[#8a6d3b] dark:text-[#fde68a]" />
      ),
    },
    error: {
      wrapper:
        'border-[#8b4513]/45 bg-[#fdf6f3] text-[#1f291e] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-[#eef2ec]',
      icon: (
        <XCircle className="h-5 w-5 shrink-0 text-[#8b4513] dark:text-[#fca5a5]" />
      ),
    },
    info: {
      wrapper:
        'border-[#87ceeb]/60 bg-[#87ceeb]/15 text-[#1f291e] dark:border-[#087ec3]/40 dark:bg-[#181c18] dark:text-[#eef2ec]',
      icon: (
        <Info className="h-5 w-5 shrink-0 text-[#087ec3] dark:text-[#87ceeb]" />
      ),
    },
  }

  const s = styles[variant] || styles.warning

  return (
    <div className={`rounded-xl border p-4 shadow-2xs ${s.wrapper}`}>
      <div className="flex items-start gap-3">
        <div className="mt-0.5">{s.icon}</div>
        <div className="min-w-0 flex-1 space-y-1 text-sm">
          {title && (
            <p className="font-semibold text-[#1f291e] dark:text-white">{title}</p>
          )}
          {items.length > 0 && (
            <ul className="list-disc space-y-1 pl-4 text-xs text-[#556254] dark:text-[#a8b5a6] sm:text-sm">
              {items.map((msg, idx) => (
                <li key={idx} className="leading-relaxed [overflow-wrap:anywhere]">
                  {msg}
                </li>
              ))}
            </ul>
          )}
          {children}
        </div>
      </div>
    </div>
  )
}
