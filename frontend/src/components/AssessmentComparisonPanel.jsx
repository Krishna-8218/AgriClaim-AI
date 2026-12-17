import { ArrowLeftRight, X } from 'lucide-react'
import WarningBanner from './WarningBanner'

function fmtLabel(val) {
  if (!val) return '—'
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function fmtDate(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}

export default function AssessmentComparisonPanel({ earlier, later, onClear }) {
  if (!earlier || !later) return null

  const drProbA = earlier.model_c_result?.drought?.probability
  const drProbB = later.model_c_result?.drought?.probability
  const drDelta =
    drProbA != null && drProbB != null
      ? ((drProbB - drProbA) * 100).toFixed(1)
      : null

  const extA = earlier.model_b_result?.estimated_extent_pct
  const extB = later.model_b_result?.estimated_extent_pct
  const extDelta =
    extA != null && extB != null ? (extB - extA).toFixed(1) : null

  const rows = [
    {
      metric: 'Assessment Date',
      a: fmtDate(earlier.created_at),
      b: fmtDate(later.created_at),
      change: 'Chronological comparison',
    },
    {
      metric: 'Model A · Disease / Pest',
      a: earlier.model_a_result
        ? `${fmtLabel(earlier.model_a_result.predicted_condition)} (${(earlier.model_a_result.confidence * 100).toFixed(1)}%)`
        : 'Unavailable',
      b: later.model_a_result
        ? `${fmtLabel(later.model_a_result.predicted_condition)} (${(later.model_a_result.confidence * 100).toFixed(1)}%)`
        : 'Unavailable',
      change:
        earlier.model_a_result?.predicted_condition === later.model_a_result?.predicted_condition
          ? 'Same predicted class'
          : 'Prediction changed',
    },
    {
      metric: 'Model B · Damage & Extent',
      a: earlier.model_b_result
        ? `${earlier.model_b_result.damage_label} (${earlier.model_b_result.estimated_extent_pct}%)`
        : 'Unavailable',
      b: later.model_b_result
        ? `${later.model_b_result.damage_label} (${later.model_b_result.estimated_extent_pct}%)`
        : 'Unavailable',
      change:
        extDelta !== null
          ? `${Number(extDelta) >= 0 ? '+' : ''}${extDelta} percentage pts`
          : '—',
    },
    {
      metric: 'Model C · Growth Stage',
      a: earlier.model_c_result?.growth_stage
        ? `${earlier.model_c_result.growth_stage.label} (${earlier.model_c_result.growth_stage.predicted_code})`
        : 'Unavailable',
      b: later.model_c_result?.growth_stage
        ? `${later.model_c_result.growth_stage.label} (${later.model_c_result.growth_stage.predicted_code})`
        : 'Unavailable',
      change:
        earlier.model_c_result?.growth_stage?.predicted_code ===
        later.model_c_result?.growth_stage?.predicted_code
          ? 'Same stage'
          : 'Stage shifted',
    },
    {
      metric: 'Model C · Drought Probability',
      a: drProbA != null ? `${(drProbA * 100).toFixed(1)}%` : 'Unavailable',
      b: drProbB != null ? `${(drProbB * 100).toFixed(1)}%` : 'Unavailable',
      change:
        drDelta !== null
          ? `${Number(drDelta) >= 0 ? '+' : ''}${drDelta} percentage pts`
          : '—',
    },
  ]

  return (
    <section className="space-y-4 rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.04)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E4D9] pb-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#344536]">
            <ArrowLeftRight className="h-4 w-4" />
          </div>
        <div>
          <h3 className="font-heading text-base font-semibold text-[#344536]">
            Same-Crop Comparison · {fmtLabel(earlier.crop_name)}
          </h3>
          <p className="text-xs text-[#65705F]">
            Comparing {earlier.id.slice(0, 8)} (earlier) vs. {later.id.slice(0, 8)} (later)
          </p>
        </div>
        </div>
        {onClear && (
          <button
            type="button"
            onClick={onClear}
            className="inline-flex items-center gap-1 rounded-lg border border-[#E7E4D9] bg-white px-3 py-1.5 text-xs font-medium text-[#65705F] transition hover:bg-[#E9E8DC]/50 hover:text-[#344536]"
          >
            <X className="h-3.5 w-3.5" /> Clear Selection
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs sm:text-sm">
          <thead className="border-b border-[#E7E4D9] bg-[#FAF8F1] text-[11px] uppercase tracking-wide text-[#65705F]">
            <tr>
              <th className="px-4 py-2.5 font-semibold">Metric</th>
              <th className="px-4 py-2.5 font-semibold">Earlier ({earlier.id.slice(0, 8)})</th>
              <th className="px-4 py-2.5 font-semibold">Later ({later.id.slice(0, 8)})</th>
              <th className="px-4 py-2.5 font-semibold">Observed Difference</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E7E4D9]">
            {rows.map((r) => (
              <tr key={r.metric}>
                <td className="px-4 py-2.5 font-semibold text-[#344536]">{r.metric}</td>
                <td className="px-4 py-2.5 text-[#65705F]">{r.a}</td>
                <td className="px-4 py-2.5 text-[#65705F]">{r.b}</td>
                <td className="px-4 py-2.5 font-medium text-[#75896B]">{r.change}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <WarningBanner
        variant="warning"
        title="Important Interpretation Notice"
        items={[
          'Changes in AI predictions between two photographs do not prove actual crop improvement or deterioration. Differences may result from camera framing, lighting, shadows, model uncertainty, or temporary field conditions.',
        ]}
      />
    </section>
  )
}
