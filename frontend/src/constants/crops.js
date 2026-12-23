export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024 // 10 MB

export const SUPPORTED_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp', '.bmp']

export const SUPPORTED_MIME_TYPES = [
  'image/jpeg',
  'image/jpg',
  'image/png',
  'image/webp',
  'image/bmp',
]

// Matches the 15 audited crops in Model A (taxonomy_registry.json)
// Keep `value` in English when sending requests to the backend API; use `labelKey` for UI display.
export const SUPPORTED_CROPS = [
  { value: 'maize', label: 'Maize (Corn)', labelKey: 'crops.maize' },
  { value: 'rice', label: 'Rice (Paddy)', labelKey: 'crops.rice' },
  { value: 'tomato', label: 'Tomato', labelKey: 'crops.tomato' },
  { value: 'potato', label: 'Potato', labelKey: 'crops.potato' },
  { value: 'soybean', label: 'Soybean', labelKey: 'crops.soybean' },
  { value: 'bell_pepper', label: 'Bell Pepper', labelKey: 'crops.bell_pepper' },
  { value: 'apple', label: 'Apple', labelKey: 'crops.apple' },
  { value: 'blueberry', label: 'Blueberry', labelKey: 'crops.blueberry' },
  { value: 'cherry', label: 'Cherry', labelKey: 'crops.cherry' },
  { value: 'grape', label: 'Grape', labelKey: 'crops.grape' },
  { value: 'orange', label: 'Orange', labelKey: 'crops.orange' },
  { value: 'peach', label: 'Peach', labelKey: 'crops.peach' },
  { value: 'raspberry', label: 'Raspberry', labelKey: 'crops.raspberry' },
  { value: 'squash', label: 'Squash', labelKey: 'crops.squash' },
  { value: 'strawberry', label: 'Strawberry', labelKey: 'crops.strawberry' },
]

export function getLocalizedCropLabel(cropValue, t) {
  if (!cropValue) return t ? t('common.unknown') : 'Unknown'
  const normalized = String(cropValue).toLowerCase()
  const key = `crops.${normalized}`
  if (typeof t === 'function') {
    const translated = t(key)
    if (translated && translated !== key) return translated
  }
  const match = SUPPORTED_CROPS.find((c) => c.value === normalized)
  if (match) return match.label
  return String(cropValue)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

// Clearly labelled static demo claims shown ONLY in Farmer Dashboard (not persisted in DB)
export const DEMO_FARMER_PROFILE = {
  fullName: 'Daniel Mwangi',
  farmerId: 'FRM-KE-2048 (Demo)',
  county: 'Kirinyaga County (Demo)',
  primaryCrop: 'Maize & Green Gram',
  policyNumber: 'AC-POL-2026-0814',
  farmAreaHectares: '2.4 ha',
}

export const DEMO_CLAIMS = [
  {
    claimId: 'CLM-2026-1042',
    submittedDate: '2026-12-10',
    crop: 'Maize',
    reportedIssue: 'Drought stress & leaf yellowing',
    assessedExtent: '40% (Demo)',
    status: 'Approved',
  },
  {
    claimId: 'CLM-2026-1089',
    submittedDate: '2026-12-13',
    crop: 'Maize',
    reportedIssue: 'Fall armyworm leaf damage',
    assessedExtent: '20% (Demo)',
    status: 'Pending',
  },
  {
    claimId: 'CLM-2026-1104',
    submittedDate: '2026-12-15',
    crop: 'Tomato',
    reportedIssue: 'Early blight spots',
    assessedExtent: '30% (Demo)',
    status: 'Pending',
  },
  {
    claimId: 'CLM-2026-0987',
    submittedDate: '2026-11-28',
    crop: 'Rice',
    reportedIssue: 'Brown spot lesions',
    assessedExtent: '20% (Demo)',
    status: 'Approved',
  },
  {
    claimId: 'CLM-2026-0912',
    submittedDate: '2026-11-15',
    crop: 'Soybean',
    reportedIssue: 'Healthy control check',
    assessedExtent: '0% (Demo)',
    status: 'Approved',
  },
  {
    claimId: 'CLM-2026-0854',
    submittedDate: '2026-11-02',
    crop: 'Maize',
    reportedIssue: 'Weed competition',
    assessedExtent: '10% (Demo)',
    status: 'Under Officer Review',
  },
]
