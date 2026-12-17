/**
 * Clean SVG segmented semi-circular arc gauge inspired by precision agri-dashboards.
 * Displays real percentage values (0-100%) without inventing blended metrics.
 */
export default function SegmentedArcGauge({
  value = 0,
  label = 'Metric',
  sublabel = null,
  palette = 'health', // 'health' (red->green) | 'severity' (green->amber->red)
}) {
  const clamped = Math.max(0, Math.min(100, Number(value) || 0))
  const totalSegments = 20
  const filledSegments = Math.round((clamped / 100) * totalSegments)

  const getSegmentColor = (idx, isFilled) => {
    if (!isFilled) return '#E6EAE7'
    const ratio = idx / (totalSegments - 1)
    if (palette === 'severity') {
      if (ratio < 0.35) return '#2F9E62'
      if (ratio < 0.68) return '#EA9A2B'
      return '#DC4A38'
    }
    if (ratio < 0.35) return '#EB7A35'
    if (ratio < 0.68) return '#E8BE38'
    return '#2F9E62'
  }

  const cx = 110
  const cy = 104
  const radius = 82
  const startAngle = Math.PI
  const endAngle = 0
  const step = (startAngle - endAngle) / totalSegments

  const segments = []
  for (let i = 0; i < totalSegments; i++) {
    const a1 = startAngle - i * step - 0.018
    const a2 = startAngle - (i + 1) * step + 0.018
    const x1 = cx + radius * Math.cos(a1)
    const y1 = cy - radius * Math.sin(a1)
    const x2 = cx + radius * Math.cos(a2)
    const y2 = cy - radius * Math.sin(a2)
    const isFilled = i < filledSegments

    segments.push(
      <path
        key={i}
        d={`M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${radius} ${radius} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`}
        fill="none"
        stroke={getSegmentColor(i, isFilled)}
        strokeWidth="16"
        strokeLinecap="butt"
      />
    )
  }

  return (
    <div className="flex flex-col items-center">
      <svg
        viewBox="0 0 220 120"
        className="w-full max-w-[230px] overflow-visible"
        role="img"
        aria-label={`${label}: ${clamped.toFixed(0)}%`}
      >
        {segments}
        <text
          x={cx}
          y={cy - 18}
          textAnchor="middle"
          className="fill-slate-900 text-[28px] font-bold"
          style={{ fontSize: '28px', fontWeight: 700 }}
        >
          {Math.round(clamped)}%
        </text>
        <text
          x={cx}
          y={cy + 2}
          textAnchor="middle"
          className="fill-slate-500 text-[11px] font-medium"
          style={{ fontSize: '11px', fontWeight: 500 }}
        >
          {label}
        </text>
      </svg>
      {sublabel && (
        <p className="-mt-1 text-center text-[11px] font-medium text-slate-500">
          {sublabel}
        </p>
      )}
    </div>
  )
}
