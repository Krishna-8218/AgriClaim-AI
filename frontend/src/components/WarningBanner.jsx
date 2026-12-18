import { AlertTriangle, Info, XCircle } from 'lucide-react'

export default function WarningBanner({
  variant = 'warning',
  title,
  items = [],
  children,
}) {
  const styles = {
    warning: {
      wrapper: 'border-[#B9785E]/40 bg-[#FDF9F5] text-[#344536]',
      icon: <AlertTriangle className="h-5 w-5 shrink-0 text-[#B9785E]" />,
    },
    error: {
      wrapper: 'border-[#B9785E] bg-[#FDF6F3] text-[#344536]',
      icon: <XCircle className="h-5 w-5 shrink-0 text-[#B9785E]" />,
    },
    info: {
      wrapper: 'border-[#E7E4D9] bg-white text-[#344536]',
      icon: <Info className="h-5 w-5 shrink-0 text-[#75896B]" />,
    },
  }

  const s = styles[variant] || styles.warning

  return (
    <div className={`rounded-xl border p-4 shadow-[0_1px_2px_rgba(52,69,54,0.03)] ${s.wrapper}`}>
      <div className="flex items-start gap-3">
        <div className="mt-0.5">{s.icon}</div>
        <div className="min-w-0 flex-1 space-y-1 text-sm">
          {title && <p className="font-semibold text-[#344536]">{title}</p>}
          {items.length > 0 && (
            <ul className="list-disc space-y-1 pl-4 text-xs text-[#65705F] sm:text-sm">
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
