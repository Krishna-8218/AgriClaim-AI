import { ArrowLeftRight, X } from 'lucide-react'
import WarningBanner from './WarningBanner'
import { useLanguage } from '../context/LanguageContext'
import { getLocalizedCropLabel } from '../constants/crops'

function fmtLabel(val) {
  if (!val) return '—'
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function fmtDate(iso, locale) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(locale)
  } catch {
    return iso
  }
}

export default function AssessmentComparisonPanel({ earlier, later, onClear }) {
  const { t, speechLocale } = useLanguage()

  if (!earlier || !later) return null

  const getDamageDisplay = (modelB) => {
    if (!modelB) return t('common.unavailable')
    const code = modelB.predicted_class || modelB.predicted_damage_code
    const key = code ? `mlCodes.damage.${code}` : null
    const translated = key ? t(key) : null
    const label = translated && translated !== key ? translated : modelB.damage_label
    const codeSuffix = code ? ` (${code})` : ''
    return `${label}${codeSuffix} · ${Math.round(Number(modelB.estimated_extent_pct) || 0)}%`
  }

  const getGrowthDisplay = (stage) => {
    if (!stage) return t('common.unavailable')
    const code = stage.predicted_code
    const key = code ? `mlCodes.growthStage.${code}` : null
    const translated = key ? t(key) : null
    const label = translated && translated !== key ? translated : stage.label
    return `${label} (${code})`
  }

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
      metric: t('comparison.rowDate'),
      a: fmtDate(earlier.created_at, speechLocale),
      b: fmtDate(later.created_at, speechLocale),
      change: t('comparison.chronological'),
    },
    {
      metric: t('comparison.rowModelA'),
      a: earlier.model_a_result
        ? `${fmtLabel(earlier.model_a_result.predicted_condition)} (${(earlier.model_a_result.confidence * 100).toFixed(1)}%)`
        : t('common.unavailable'),
      b: later.model_a_result
        ? `${fmtLabel(later.model_a_result.predicted_condition)} (${(later.model_a_result.confidence * 100).toFixed(1)}%)`
        : t('common.unavailable'),
      change:
        earlier.model_a_result?.predicted_condition === later.model_a_result?.predicted_condition
          ? t('comparison.sameClass')
          : t('comparison.predChanged'),
    },
    {
      metric: t('comparison.rowModelB'),
      a: getDamageDisplay(earlier.model_b_result),
      b: getDamageDisplay(later.model_b_result),
      change:
        extDelta !== null
          ? `${Number(extDelta) >= 0 ? '+' : ''}${extDelta} ${t('comparison.pctPts')}`
          : '—',
    },
    {
      metric: t('comparison.rowGrowth'),
      a: getGrowthDisplay(earlier.model_c_result?.growth_stage),
      b: getGrowthDisplay(later.model_c_result?.growth_stage),
      change:
        earlier.model_c_result?.growth_stage?.predicted_code ===
        later.model_c_result?.growth_stage?.predicted_code
          ? t('comparison.sameStage')
          : t('comparison.stageShifted'),
    },
    {
      metric: t('comparison.rowDrought'),
      a: drProbA != null ? `${(drProbA * 100).toFixed(1)}%` : t('common.unavailable'),
      b: drProbB != null ? `${(drProbB * 100).toFixed(1)}%` : t('common.unavailable'),
      change:
        drDelta !== null
          ? `${Number(drDelta) >= 0 ? '+' : ''}${drDelta} ${t('comparison.pctPts')}`
          : '—',
    },
  ]

  return (
    <section className="space-y-4 rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e5e7eb] pb-3 dark:border-[#2a332a]">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#f4e4bc] text-[#2d5016] dark:bg-[#166534] dark:text-white">
            <ArrowLeftRight className="h-4 w-4" />
          </div>
          <div>
            <h3 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
              {t('comparison.titlePrefix')} · {getLocalizedCropLabel(earlier.crop_name, t)}
            </h3>
            <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
              {t('comparison.comparingPrefix')} {earlier.id.slice(0, 8)} ({t('comparison.earlierWord')}){' '}
              {t('comparison.vsWord')} {later.id.slice(0, 8)} ({t('comparison.laterWord')})
            </p>
          </div>
        </div>
        {onClear && (
          <button
            type="button"
            onClick={onClear}
            className="inline-flex items-center gap-1 rounded-xl border border-[#e5e7eb] bg-white px-3 py-1.5 text-xs font-medium text-[#556254] transition hover:bg-[#f9fafb] hover:text-[#1f291e] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]"
          >
            <X className="h-3.5 w-3.5" /> {t('comparison.clearBtn')}
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs sm:text-sm">
          <thead className="border-b border-[#e5e7eb] bg-[#f9fafb] text-[11px] uppercase tracking-wide text-[#556254] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]">
            <tr>
              <th className="px-4 py-2.5 font-semibold">{t('comparison.colMetric')}</th>
              <th className="px-4 py-2.5 font-semibold">
                {t('comparison.colEarlier')} ({earlier.id.slice(0, 8)})
              </th>
              <th className="px-4 py-2.5 font-semibold">
                {t('comparison.colLater')} ({later.id.slice(0, 8)})
              </th>
              <th className="px-4 py-2.5 font-semibold">{t('comparison.colDiff')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2a332a]">
            {rows.map((r) => (
              <tr key={r.metric}>
                <td className="px-4 py-2.5 font-semibold text-[#1f291e] dark:text-white">
                  {r.metric}
                </td>
                <td className="px-4 py-2.5 text-[#556254] dark:text-[#a8b5a6]">{r.a}</td>
                <td className="px-4 py-2.5 text-[#556254] dark:text-[#a8b5a6]">{r.b}</td>
                <td className="px-4 py-2.5 font-semibold text-[#2d5016] dark:text-[#86efac]">
                  {r.change}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <WarningBanner
        variant="warning"
        title={t('comparison.caveatTitle')}
        items={[t('comparison.caveatBody')]}
      />
    </section>
  )
}
