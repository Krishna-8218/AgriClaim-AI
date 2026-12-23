export default function ConfidenceBar({
  label,
  value,
  sublabel = null,
  tone = 'forest',
}) {
  const pct = Math.max(0, Math.min(100, (Number(value) || 0) * 100))

  const barColors = {
    forest: 'bg-[#2d5016] dark:bg-[#166534]',
    sage: 'bg-[#2d5016] dark:bg-[#166534]',
    green: 'bg-[#2d5016] dark:bg-[#166534]',
    secondary: 'bg-[#087ec3] dark:bg-[#38bdf8]',
    emerald: 'bg-[#2d5016] dark:bg-[#166534]',
    terracotta: 'bg-[#8b4513] dark:bg-[#f59e0b]',
    amber: 'bg-[#8a6d3b] dark:bg-[#fde68a]',
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-[#1f291e] dark:text-[#eef2ec]">{label}</span>
        <span className="font-semibold tabular-nums text-[#1f291e] dark:text-white">
          {pct.toFixed(1)}%
          {sublabel ? (
            <span className="ml-1 font-normal text-[#556254] dark:text-[#a8b5a6]">
              ({sublabel})
            </span>
          ) : null}
        </span>
      </div>
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#e5e7eb] dark:bg-[#2a332a]">
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            barColors[tone] || barColors.forest
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}
