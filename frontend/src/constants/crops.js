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
export const SUPPORTED_CROPS = [
  { value: 'maize', label: 'Maize (Corn)' },
  { value: 'rice', label: 'Rice (Paddy)' },
  { value: 'tomato', label: 'Tomato' },
  { value: 'potato', label: 'Potato' },
  { value: 'soybean', label: 'Soybean' },
  { value: 'bell_pepper', label: 'Bell Pepper' },
  { value: 'apple', label: 'Apple' },
  { value: 'blueberry', label: 'Blueberry' },
  { value: 'cherry', label: 'Cherry' },
  { value: 'grape', label: 'Grape' },
  { value: 'orange', label: 'Orange' },
  { value: 'peach', label: 'Peach' },
  { value: 'raspberry', label: 'Raspberry' },
  { value: 'squash', label: 'Squash' },
  { value: 'strawberry', label: 'Strawberry' },
]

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
