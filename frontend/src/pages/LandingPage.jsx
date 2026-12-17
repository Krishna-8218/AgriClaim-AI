import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Camera,
  CheckCircle2,
  CloudRain,
  FileText,
  Microscope,
  ShieldCheck,
  Sprout,
} from 'lucide-react'
import Navbar from '../components/Navbar'
import heroFarmerImg from '../assets/indian-farmer-hero.jpg'

export default function LandingPage() {
  const highlights = [
    {
      title: 'Disease & Pest Detection',
      subtitle: 'Model A · 15 Crops',
      icon: Sprout,
    },
    {
      title: 'Crop Damage Assessment',
      subtitle: 'Model B · Type & Extent',
      icon: BarChart3,
    },
    {
      title: 'Crop Condition Analysis',
      subtitle: 'Model C · Stage & Drought',
      icon: CloudRain,
    },
    {
      title: 'Insurance Policy Assistant',
      subtitle: 'Gemini RAG · Source Cited',
      icon: ShieldCheck,
    },
  ]

  const capabilities = [
    {
      badge: 'Model A · Crop Pathology',
      title: 'Disease and Pest Detection',
      desc: 'Screens field and leaf photographs across 15 supported crops and 53 audited disease, insect-pest, and healthy conditions with farmer-crop verification.',
      icon: Microscope,
      points: [
        'Supports Maize, Rice, Tomato, Potato, Wheat-related leaf symptoms, and more',
        'Separates microbial diseases from insect-pest damage categories',
        'Flags crop disagreement and low-confidence images transparently',
      ],
    },
    {
      badge: 'Model B · Loss Estimation',
      title: 'Crop Damage Assessment',
      desc: 'Identifies physical stress categories (good condition, weeds, drought, nutrient deficiency, pest, or disease) alongside a 10% decile visual extent estimate.',
      icon: BarChart3,
      points: [
        'Ordinal 0%–100% visual damage severity scale',
        'Explicit manual-review warnings for rare Wind (WN) & Flood (FD) perils',
        'Trained strictly on verified farmer-grouped field annotations',
      ],
    },
    {
      badge: 'Model C · Agronomic Telemetry',
      title: 'Crop Condition Analysis',
      desc: 'Evaluates crop phenology (Sowing, Vegetative, Flowering, Maturity), binary drought risk with conditional drought extent, and four field disturbance signals.',
      icon: CloudRain,
      points: [
        '4-stage growth tracking for season timing context',
        'Conditional drought severity active when drought is indicated',
        'Transparent Kenya maize domain notices on non-maize crops',
      ],
    },
    {
      badge: 'Gemini + pgvector RAG',
      title: 'Insurance Policy Assistant',
      desc: 'Answers farmer questions strictly using uploaded insurance policy documents, explaining coverage terms, required forms, and exclusions in plain language.',
      icon: BookOpen,
      points: [
        'Cites exact document names, sections, and page numbers',
        'Refuses cleanly when policy documents do not establish an answer',
        'Never promises claim approval or calculates guaranteed payouts',
      ],
    },
  ]

  const steps = [
    {
      num: '01',
      title: 'Upload a Field Photograph',
      desc: 'Select or drag a clear crop photo from your phone or computer and optionally choose the crop type.',
      icon: Camera,
    },
    {
      num: '02',
      title: 'Review Three Specialist Reports',
      desc: 'Inspect disease, damage extent, growth stage, and drought readings—each with its own confidence score and warnings.',
      icon: FileText,
    },
    {
      num: '03',
      title: 'Consult Policies & Experts',
      desc: 'Download a structured PDF report and ask our cited Policy Assistant what steps apply before speaking with an expert.',
      icon: ShieldCheck,
    },
  ]

  return (
    <div className="min-h-screen bg-[#FAF8F1] text-[#344536]">
      <Navbar />

      {/* Editorial Hero Section */}
      <section className="mx-auto max-w-7xl px-4 pt-8 pb-12 sm:px-6 sm:pt-12 lg:px-8">
        <div className="overflow-hidden rounded-3xl border border-[#E7E4D9] bg-white shadow-[0_6px_30px_rgba(52,69,54,0.05)]">
          <div className="grid items-center lg:grid-cols-12">
            <div className="space-y-6 p-7 sm:p-10 lg:col-span-6 lg:p-12">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#E9E8DC] px-3.5 py-1 text-xs font-semibold text-[#344536]">
                <Sprout className="h-3.5 w-3.5 text-[#75896B]" />
                For Farmers &amp; Field Advisors
              </span>

              <h1 className="font-heading text-3xl leading-tight font-semibold tracking-tight text-[#344536] sm:text-5xl sm:leading-[1.12]">
                AI-Powered Crop Condition Assessment
              </h1>

              <p className="max-w-xl text-base leading-relaxed text-[#65705F]">
                Understand your crop&apos;s health, detect potential diseases or physical
                damage, track drought stress, and explore insurance policy terms in clear
                language — all in one trustworthy place.
              </p>

              <div className="flex flex-wrap items-center gap-3.5 pt-1">
                <Link
                  to="/assessment/new"
                  className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-6 py-3 text-sm font-medium text-white shadow-xs transition hover:bg-[#66785D]"
                >
                  Start Assessment
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <a
                  href="#features"
                  className="inline-flex items-center gap-2 rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-6 py-3 text-sm font-medium text-[#344536] transition hover:bg-[#E9E8DC]/60"
                >
                  Explore Features
                </a>
              </div>

              <p className="border-t border-[#E7E4D9] pt-4 text-xs leading-relaxed text-[#65705F]">
                Preliminary AI decision-support only. AgriClaim AI assists preparation for
                agronomic or insurance consultations and never makes automated claim decisions.
              </p>
            </div>

            <div className="relative h-72 sm:h-96 lg:col-span-6 lg:h-[480px]">
              <img
                src={heroFarmerImg}
                alt="Indian farmer standing calmly in a sunlit green crop field"
                className="h-full w-full object-cover object-center lg:rounded-l-[48px]"
              />
            </div>
          </div>

          {/* 4-Pillar Feature Strip matching reference bottom hero bar */}
          <div className="grid divide-y divide-[#E7E4D9] border-t border-[#E7E4D9] bg-[#FAF8F1]/60 sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4 lg:divide-x">
            {highlights.map((item) => {
              const Icon = item.icon
              return (
                <div key={item.title} className="flex items-center gap-3.5 px-6 py-4.5">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#344536]">
                    <Icon className="h-5 w-5 text-[#75896B]" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-[#344536]">{item.title}</p>
                    <p className="text-xs text-[#65705F]">{item.subtitle}</p>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* Feature Sections */}
      <section id="features" className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#75896B]">
            Platform Capabilities
          </p>
          <h2 className="font-heading mt-1.5 text-2xl font-semibold tracking-tight text-[#344536] sm:text-3xl">
            Honest Visual Insights &amp; Cited Policy Guidance
          </h2>
          <p className="mt-2.5 text-sm leading-relaxed text-[#65705F] sm:text-base">
            Three independent EfficientNet vision models work alongside our document-grounded
            Gemini RAG assistant. Each score and domain limit is surfaced clearly without
            exaggeration.
          </p>
        </div>

        <div className="mt-9 grid gap-6 md:grid-cols-2">
          {capabilities.map((cap) => {
            const Icon = cap.icon
            return (
              <div
                key={cap.title}
                className="flex flex-col justify-between rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)] transition hover:border-[#A9B69A]"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-full bg-[#E9E8DC] px-3 py-1 text-xs font-medium text-[#344536]">
                      {cap.badge}
                    </span>
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#FAF8F1] text-[#75896B]">
                      <Icon className="h-5 w-5" />
                    </div>
                  </div>
                  <h3 className="font-heading mt-4 text-xl font-semibold text-[#344536]">
                    {cap.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#65705F]">{cap.desc}</p>
                </div>

                <ul className="mt-5 space-y-2 border-t border-[#E7E4D9] pt-4 text-xs text-[#65705F] sm:text-sm">
                  {cap.points.map((pt) => (
                    <li key={pt} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#75896B]" />
                      <span>{pt}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )
          })}
        </div>
      </section>

      {/* How It Works */}
      <section
        id="how-it-works"
        className="border-t border-[#E7E4D9] bg-[#E9E8DC]/45 py-16"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-wider text-[#75896B]">
              Simple Workflow
            </p>
            <h2 className="font-heading mt-1.5 text-2xl font-semibold tracking-tight text-[#344536] sm:text-3xl">
              Built for Farmers in Three Clear Steps
            </h2>
          </div>

          <div className="mt-9 grid gap-6 md:grid-cols-3">
            {steps.map((s) => {
              const Icon = s.icon
              return (
                <div
                  key={s.num}
                  className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)]"
                >
                  <div className="mb-4 flex items-center justify-between">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="font-heading text-lg font-semibold text-[#A9B69A]">
                      {s.num}
                    </span>
                  </div>
                  <h3 className="font-heading text-lg font-semibold text-[#344536]">
                    {s.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#65705F]">{s.desc}</p>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* Editorial Footer */}
      <footer className="border-t border-[#E7E4D9] bg-[#FAF8F1] py-10">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-6 px-4 sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <div>
            <p className="font-heading text-base font-semibold text-[#344536]">
              AgriClaim AI
            </p>
            <p className="mt-1 max-w-xl text-xs leading-relaxed text-[#65705F]">
              Preliminary AI crop-condition insights and policy document explanations.
              Not a verified agricultural diagnosis or insurance payout guarantee.
            </p>
          </div>
          <div className="flex flex-wrap gap-5 text-xs font-medium text-[#65705F]">
            <Link to="/dashboard" className="hover:text-[#344536]">
              Dashboard
            </Link>
            <Link to="/assessment/new" className="hover:text-[#344536]">
              New Assessment
            </Link>
            <Link to="/policy-assistant" className="hover:text-[#344536]">
              Policy Assistant
            </Link>
            <Link to="/login" className="hover:text-[#344536]">
              Login
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
