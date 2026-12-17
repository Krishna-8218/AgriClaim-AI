export default function ConfidenceBar({
  label,
  value,
  sublabel = null,
  tone = 'sage',
}) {
  const pct = Math.max(0, Math.min(100, (Number(value) || 0) * 100))

  const barColors = {
    sage: 'bg-[#75896B]',
    green: 'bg-[#75896B]',
    secondary: 'bg-[#87977A]',
    emerald: 'bg-[#87977A]',
    terracotta: 'bg-[#B9785E]',
    amber: 'bg-[#B9785E]',
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-[#344536]">{label}</span>
        <span className="font-semibold tabular-nums text-[#344536]">
          {pct.toFixed(1)}%
          {sublabel ? (
            <span className="ml-1 font-normal text-[#65705F]">({sublabel})</span>
          ) : null}
        </span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-[#E9E8DC]">
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            barColors[tone] || barColors.sage
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}
