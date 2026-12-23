import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookOpen,
  Camera,
  CheckCircle2,
  CloudRain,
  FileBarChart2,
  Leaf,
  ShieldAlert,
  ShieldCheck,
  Sprout,
} from 'lucide-react'
import Navbar from '../components/Navbar'
import { useLanguage } from '../context/LanguageContext'
import wheatBannerImg from '../assets/wheat-field-banner.jpg'
import heroFarmerImg from '../assets/indian-farmer-hero.jpg'

export default function LandingPage() {
  const { t } = useLanguage()

  const features = [
    {
      title: t('landing.feat1Title'),
      desc: t('landing.feat1Desc'),
      icon: Sprout,
      iconBg: 'bg-[#f4e4bc]/70 text-[#2d5016] dark:bg-[#166534]/40 dark:text-[#86efac]',
    },
    {
      title: t('landing.feat2Title'),
      desc: t('landing.feat2Desc'),
      icon: ShieldAlert,
      iconBg: 'bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]',
    },
    {
      title: t('landing.feat3Title'),
      desc: t('landing.feat3Desc'),
      icon: CloudRain,
      iconBg: 'bg-[#87ceeb]/35 text-[#087ec3] dark:bg-[#087ec3]/25 dark:text-[#87ceeb]',
    },
    {
      title: t('landing.feat4Title'),
      desc: t('landing.feat4Desc'),
      icon: BookOpen,
      iconBg: 'bg-[#f4e4bc]/80 text-[#8b4513] dark:bg-[#166534]/40 dark:text-[#fde68a]',
    },
  ]

  const steps = [
    {
      title: t('landing.step1Title'),
      desc: t('landing.step1Desc'),
      icon: Camera,
    },
    {
      title: t('landing.step2Title'),
      desc: t('landing.step2Desc'),
      icon: FileBarChart2,
    },
    {
      title: t('landing.step3Title'),
      desc: t('landing.step3Desc'),
      icon: ShieldCheck,
    },
  ]

  const trustPoints = [
    t('landing.trust1'),
    t('landing.trust2'),
    t('landing.trust3'),
    t('landing.trust4'),
  ]

  return (
    <div className="min-h-screen bg-[#fafaf7] text-[#1f291e] dark:bg-[#111311] dark:text-[#eef2ec]">
      <Navbar />

      {/* Full-Bleed Farmland Hero Section */}
      <section className="relative overflow-hidden">
        <img
          src={wheatBannerImg}
          alt={t('dashboard.bannerImgAlt')}
          className="absolute inset-0 h-full w-full object-cover object-center"
        />
        <div
          className="absolute inset-0"
          style={{
            background:
              'linear-gradient(rgba(45, 80, 22, 0.48), rgba(20, 38, 12, 0.62))',
          }}
        />

        <div className="relative z-10 mx-auto flex min-h-[540px] max-w-4xl flex-col items-center justify-center px-4 py-20 text-center text-white sm:min-h-[600px] sm:px-6 lg:px-8">
          <h1 className="font-heading text-4xl leading-[1.15] font-bold tracking-tight text-white drop-shadow-sm sm:text-6xl">
            <span className="block">{t('landing.heroLine1')}</span>
            <span className="mt-1 block">{t('landing.heroLine2')}</span>
          </h1>

          <p className="mt-6 max-w-2xl text-base leading-relaxed text-white/95 sm:text-lg">
            {t('landing.heroSubtitle')}
          </p>

          <div className="mt-9 flex flex-wrap items-center justify-center gap-4">
            <Link
              to="/assessment/new"
              className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-7 py-3.5 text-sm font-semibold text-white shadow-lg transition-all duration-300 hover:-translate-y-0.5 hover:bg-[#234010] sm:text-base dark:bg-[#166534] dark:hover:bg-[#14532d]"
            >
              {t('landing.primaryCta')}
              <ArrowRight className="h-4 w-4" />
            </Link>
            <a
              href="#how-it-works"
              className="inline-flex items-center gap-2 rounded-xl border border-white/65 bg-white/10 px-7 py-3.5 text-sm font-semibold text-white backdrop-blur-xs transition-all duration-300 hover:-translate-y-0.5 hover:bg-white/20 sm:text-base"
            >
              {t('landing.secondaryCta')}
            </a>
          </div>
        </div>
      </section>

      {/* Simple Features Grid */}
      <section
        id="features"
        className="border-b border-[#e5e7eb] bg-[#f9fafb] py-16 dark:border-[#2a332a] dark:bg-[#181c18] sm:py-20"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="font-heading text-3xl font-bold tracking-tight text-[#2d5016] dark:text-[#86efac] sm:text-4xl">
              {t('landing.featuresHeading')}
            </h2>
            <p className="mt-3 text-base text-[#556254] dark:text-[#a8b5a6]">
              {t('landing.featuresSubtitle')}
            </p>
          </div>

          <div className="mt-12 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {features.map((feat) => {
              const Icon = feat.icon
              return (
                <div
                  key={feat.title}
                  className="group rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs transition-all duration-300 hover:-translate-y-1 hover:shadow-lg dark:border-[#2a332a] dark:bg-[#111311]"
                >
                  <div
                    className={`flex h-12 w-12 items-center justify-center rounded-xl transition-transform duration-300 group-hover:scale-110 ${feat.iconBg}`}
                  >
                    <Icon className="h-6 w-6" />
                  </div>
                  <h3 className="font-heading mt-5 text-xl font-bold text-[#1f291e] dark:text-white">
                    {feat.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                    {feat.desc}
                  </p>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* How It Works (3 Simple Steps) */}
      <section
        id="how-it-works"
        className="border-b border-[#e5e7eb] bg-[#fafaf7] py-16 dark:border-[#2a332a] dark:bg-[#111311] sm:py-20"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="font-heading text-3xl font-bold tracking-tight text-[#2d5016] dark:text-[#86efac] sm:text-4xl">
              {t('landing.howHeading')}
            </h2>
            <p className="mt-3 text-base text-[#556254] dark:text-[#a8b5a6]">
              {t('landing.howSubtitle')}
            </p>
          </div>

          <div className="mt-12 grid gap-6 md:grid-cols-3">
            {steps.map((step) => {
              const Icon = step.icon
              return (
                <div
                  key={step.title}
                  className="group rounded-2xl border border-[#e5e7eb] bg-white p-7 shadow-xs transition-all duration-300 hover:-translate-y-1 hover:shadow-lg dark:border-[#2a332a] dark:bg-[#181c18]"
                >
                  <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-[#2d5016] text-white transition-transform duration-300 group-hover:scale-110 dark:bg-[#166534]">
                    <Icon className="h-6 w-6" />
                  </div>
                  <h3 className="font-heading mt-5 text-xl font-bold text-[#1f291e] dark:text-white">
                    {step.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                    {step.desc}
                  </p>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* About / Farmer Trust Section */}
      <section
        id="about"
        className="border-b border-[#e5e7eb] bg-white py-16 dark:border-[#2a332a] dark:bg-[#181c18] sm:py-20"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid items-center gap-10 lg:grid-cols-12">
            <div className="space-y-5 lg:col-span-6">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#f4e4bc] px-3.5 py-1 text-xs font-semibold text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]">
                <Leaf className="h-3.5 w-3.5" />
                {t('landing.aboutBadge')}
              </span>
              <h2 className="font-heading text-3xl font-bold tracking-tight text-[#2d5016] dark:text-[#86efac] sm:text-4xl">
                {t('landing.aboutHeading')}
              </h2>
              <p className="text-base leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                {t('landing.aboutDesc')}
              </p>

              <ul className="space-y-3 pt-1">
                {trustPoints.map((pt) => (
                  <li key={pt} className="flex items-start gap-3 text-sm text-[#1f291e] dark:text-[#eef2ec]">
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#2d5016] dark:text-[#86efac]" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>

              <div className="rounded-xl border border-[#e5c983] bg-[#f4e4bc]/55 p-4 text-xs leading-relaxed text-[#8a6d3b] dark:border-[#fde68a]/30 dark:bg-[#111311] dark:text-[#fde68a]">
                <p className="font-semibold">{t('landing.aboutDisclaimerTitle')}</p>
                <p className="mt-1">{t('landing.aboutDisclaimerBody')}</p>
              </div>
            </div>

            <div className="lg:col-span-6">
              <div className="overflow-hidden rounded-2xl border border-[#e5e7eb] shadow-md dark:border-[#2a332a]">
                <img
                  src={heroFarmerImg}
                  alt={t('landing.heroImgAlt') || 'Indian farmer standing in sunlit crop field'}
                  className="h-80 w-full object-cover object-center sm:h-[420px]"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Clean Footer */}
      <footer className="bg-[#f9fafb] py-10 dark:bg-[#111311]">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-6 px-4 sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <div>
            <div className="flex items-center gap-2">
              <Leaf className="h-4 w-4 text-[#2d5016] dark:text-[#86efac]" />
              <p className="font-heading text-base font-bold text-[#2d5016] dark:text-[#86efac]">
                {t('common.brand')}
              </p>
            </div>
            <p className="mt-1.5 max-w-xl text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
              {t('landing.footerDesc')}
            </p>
          </div>
          <div className="flex flex-wrap gap-5 text-xs font-semibold text-[#556254] dark:text-[#a8b5a6]">
            <Link to="/dashboard" className="hover:text-[#2d5016] dark:hover:text-[#86efac]">
              {t('nav.dashboard')}
            </Link>
            <Link to="/assessment/new" className="hover:text-[#2d5016] dark:hover:text-[#86efac]">
              {t('nav.newAssessment')}
            </Link>
            <Link to="/policy-assistant" className="hover:text-[#2d5016] dark:hover:text-[#86efac]">
              {t('nav.policyAssistant')}
            </Link>
            <Link to="/login" className="hover:text-[#2d5016] dark:hover:text-[#86efac]">
              {t('nav.login')}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
