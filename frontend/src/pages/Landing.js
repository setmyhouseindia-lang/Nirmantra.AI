import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import PublicNav from "@/components/PublicNav";
import Footer, { startLogin } from "@/components/Footer";
import LandingChat from "@/components/LandingChat";
import OurPromise from "@/components/OurPromise";
import { bookConsultation } from "@/components/ConsultCTA";
import { useAuth } from "@/context/AuthContext";
import { STORIES } from "@/pages/Blog";
import { Button } from "@/components/ui/button";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import {
  ArrowRight, ShieldCheck, Cpu, UserCheck, FileLock2, Home as HomeIcon,
  FilePlus2, UploadCloud, Sparkles, CalendarCheck, CheckCircle2, TrendingDown,
  Scale, AlertTriangle, LineChart, Quote, Star, IndianRupee, X
} from "lucide-react";

const trustBadges = [
  { icon: Cpu, label: "AI-Powered Construction Intelligence" },
  { icon: UserCheck, label: "Independent Expert Advisors" },
  { icon: FileLock2, label: "Secure Document Analysis" },
  { icon: HomeIcon, label: "Built for Independent Homeowners" },
];

const steps = [
  { n: "01", icon: FilePlus2, title: "Create Your Project", desc: "Add your plot size, budget, city and construction type in under a minute." },
  { n: "02", icon: UploadCloud, title: "Upload Drawings, BOQ & Quotations", desc: "Securely upload floor plans, BOQs, quotations, soil reports and site images." },
  { n: "03", icon: Sparkles, title: "AI Generates Health Report", desc: "Get an instant Construction Health Report with score, cost, risks and savings." },
  { n: "04", icon: CalendarCheck, title: "Book an Expert Advisor", desc: "Talk to an independent advisor — online or on-site — before big decisions." },
];

const usps = [
  { icon: Cpu, title: "AI-Powered Construction Health Check", desc: "Every project scored across cost, risk and completeness." },
  { icon: UserCheck, title: "Independent Expert Advice", desc: "Guidance that works for you — never a contractor selling you work." },
  { icon: TrendingDown, title: "Identify Cost Saving Opportunities", desc: "Pinpoint where lakhs leak and how to plug them early." },
  { icon: Scale, title: "Compare Quotations Objectively", desc: "Understand what's fair, inflated or missing in every quote." },
  { icon: ShieldCheck, title: "Protect Yourself From Costly Mistakes", desc: "Catch structural, contractual and budget red flags upfront." },
  { icon: UserCheck, title: "Expert Guidance Throughout Construction", desc: "Support at every milestone, from foundation to finishing." },
  { icon: FileLock2, title: "Secure Digital Project Records", desc: "All your documents and reports, safely in one place." },
];

const testimonials = [
  { name: "Rajesh & Priya Kumar", role: "Homeowners, Bengaluru", quote: "Nirmantra.ai flagged an over-quoted BOQ before we signed. We saved close to ₹6 lakh on structural work alone.", initials: "RK" },
  { name: "Arun Menon", role: "First-time builder, Kochi", quote: "As someone with zero construction background, the health report gave me the confidence to ask the right questions.", initials: "AM" },
  { name: "Sneha Reddy", role: "Homeowner, Hyderabad", quote: "The independent advisor call was worth it. Honest advice with no agenda — exactly what I needed.", initials: "SR" },
];

const faqs = [
  ["Is Nirmantra.ai a contractor or builder?", "No. Nirmantra.ai is an independent AI-powered advisory platform. We never take construction work, so our guidance is always in your interest — helping you protect your budget and avoid costly mistakes."],
  ["What documents can I upload?", "You can upload floor plans, BOQs (Bill of Quantities), contractor quotations, soil reports and site images in PDF, image, Excel or CSV formats. Our AI analyses the content to generate your Construction Health Report."],
  ["How accurate is the estimated construction cost?", "Estimates use India-specific 2026 market rates based on your plot size, floors, city and uploaded documents. They're a strong planning benchmark — the more documents you add, the sharper the estimate."],
  ["Is my data secure?", "Yes. Your documents are stored securely and are only accessible to you. We use encrypted storage and never share your project data."],
  ["Do I have to book a consultation?", "Not at all. The AI Construction Health Report is fully self-serve. Expert consultations are optional — book one only when you want a human advisor to review your project."],
  ["Who is Nirmantra.ai for?", "Independent homeowners building homes typically worth ₹30 lakh to ₹9 crore, who want clarity and protection before making expensive construction decisions."],
];

export default function Landing() {
  const [showPromo, setShowPromo] = useState(true);
  const navigate = useNavigate();
  const { user } = useAuth();
  return (
    <div className="min-h-screen bg-white">
      {showPromo && (
        <div className="relative overflow-hidden bg-gradient-to-r from-slate-900 via-[#0B7E89] to-slate-900" data-testid="promo-banner">
          <div className="max-w-7xl mx-auto px-6 py-2.5 flex items-center justify-center gap-3">
            <span className="hidden sm:inline-flex items-center rounded-full bg-[#EBA05B] text-slate-900 px-2.5 py-0.5 text-[10px] font-extrabold uppercase tracking-wider">Limited Offer</span>
            <p className="text-white text-xs sm:text-sm text-center">
              <Sparkles className="inline h-3.5 w-3.5 mb-0.5 text-[#EBA05B]" strokeWidth={2} />{" "}
              <span className="font-bold">Sign up today &amp; save 5%–15%</span> on your total project cost with expert advisory.
            </p>
            <button onClick={startLogin} data-testid="promo-cta"
              className="hidden md:inline-flex items-center gap-1 rounded-full bg-white text-slate-900 hover:bg-[#EBA05B] font-semibold text-xs px-3 py-1 transition-colors">
              Sign up &amp; Save <ArrowRight className="h-3 w-3" strokeWidth={2.5} />
            </button>
            <button onClick={() => setShowPromo(false)} data-testid="promo-dismiss" aria-label="Dismiss"
              className="absolute right-3 sm:right-5 top-1/2 -translate-y-1/2 text-white/60 hover:text-white transition-colors">
              <X className="h-4 w-4" strokeWidth={2} />
            </button>
          </div>
        </div>
      )}
      <PublicNav />

      {/* HERO */}
      <section className="hero-wash relative overflow-hidden">
        <div className="max-w-7xl mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-12 pt-16 pb-20 lg:pt-24 lg:pb-28 items-center">
          <div className="lg:col-span-6 animate-fade-up">
            <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white/70 px-4 py-1.5 mb-6 shadow-sm">
              <ShieldCheck className="h-4 w-4 text-[#0E9AA7]" strokeWidth={2} />
              <span className="text-xs font-semibold tracking-wide text-slate-600">Protect Every Rupee of Your Dream Home</span>
            </div>
            <h1 className="font-display text-4xl sm:text-5xl lg:text-[3.75rem] leading-[1.04] tracking-tighter font-extrabold text-slate-900">
              Build Your Dream Home<br /><span className="text-[#0E9AA7]">with Confidence.</span>
            </h1>
            <p className="mt-4 text-sm font-semibold tracking-wide text-slate-500 uppercase">
              India's AI-Powered Construction Advisor for Independent Homeowners
            </p>
            <p className="mt-6 text-base sm:text-lg leading-relaxed text-slate-600 max-w-xl">
              Before you invest ₹30 lakh to ₹9 crore in your dream home, let Nirmantra.ai review your project and help you avoid
              costly mistakes, unnecessary expenses and construction delays.
            </p>
            <div className="mt-8 flex flex-col sm:flex-row gap-3">
              <Button onClick={startLogin} data-testid="hero-primary-cta"
                className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-12 px-7 text-base shadow-sm transition-colors">
                Get My Construction Health Report <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
              </Button>
              <Button onClick={() => bookConsultation(navigate, user)} variant="outline" data-testid="hero-secondary-cta"
                className="rounded-xl h-12 px-7 text-base border-slate-300 hover:border-[#0E9AA7] hover:text-[#0E9AA7] transition-colors">
                Book Expert Consultation
              </Button>
            </div>
            <div className="mt-8 grid grid-cols-2 gap-3 max-w-lg">
              {trustBadges.map((b) => (
                <div key={b.label} className="flex items-center gap-2.5">
                  <b.icon className="h-4 w-4 text-[#0E9AA7] shrink-0" strokeWidth={1.75} />
                  <span className="text-xs sm:text-sm text-slate-600">{b.label}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-6 animate-fade-up" style={{ animationDelay: "0.12s" }}>
            <div className="relative">
              <div className="rounded-3xl overflow-hidden card-premium">
                <img src="https://images.unsplash.com/photo-1613490493576-7fde63acd811?crop=entropy&cs=srgb&fm=jpg&ixid=M3w4NTYxNzV8MHwxfHNlYXJjaHwyfHxtb2Rlcm4lMjBob21lJTIwY29uc3RydWN0aW9uJTIwYXJjaGl0ZWN0dXJlfGVufDB8fHx8MTc4NTczODIyNXww&ixlib=rb-4.1.0&q=85"
                  alt="Modern home" className="w-full h-[360px] lg:h-[460px] object-cover" />
              </div>
              <div className="absolute -bottom-6 -left-4 sm:left-6 card-premium rounded-2xl p-5 w-[230px]">
                <p className="text-[11px] uppercase tracking-wider text-slate-400">Health Score</p>
                <div className="flex items-end gap-1 mt-1">
                  <span className="font-display text-4xl font-extrabold text-slate-900">82</span>
                  <span className="text-slate-300 font-display font-bold mb-1">/100</span>
                </div>
                <div className="mt-2 h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
                  <div className="h-full bg-[#0E9AA7] rounded-full" style={{ width: "82%" }} />
                </div>
              </div>
              <div className="absolute -top-4 -right-2 sm:right-6 card-premium rounded-2xl p-4">
                <p className="text-[11px] uppercase tracking-wider text-slate-400">Potential Savings</p>
                <p className="font-display text-2xl font-extrabold text-[#0E9AA7] flex items-center"><IndianRupee className="h-4 w-4" />4.2L</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* AI CHAT ADVISOR */}
      <LandingChat />

      {/* OUR PROMISE — trust differentiator */}
      <OurPromise />

      {/* ADVISORY PLANS — optional premium services */}
      <section className="max-w-7xl mx-auto px-6 pb-4" data-testid="view-plans-band">
        <div className="rounded-3xl border border-slate-200 bg-slate-50 px-8 py-8 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div>
            <p className="font-display text-xl font-extrabold text-slate-900">Need expert human guidance?</p>
            <p className="text-sm text-slate-600 mt-1">Optional Construction Advisory Plans — from a free AI starter to a dedicated advisor. Always independent, zero commission.</p>
          </div>
          <Button onClick={() => navigate("/plans")} data-testid="view-plans-btn"
            className="bg-slate-900 hover:bg-[#0E9AA7] text-white rounded-xl h-12 px-7 shrink-0 transition-colors">
            View Plans <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
          </Button>
        </div>
      </section>

      {/* VERIFIED PARTNERS BAND */}
      <section className="max-w-7xl mx-auto px-6 pt-14 lg:pt-16">
        <Link to="/partners" data-testid="partners-band" className="group block rounded-2xl bg-slate-900 overflow-hidden hover:shadow-lg transition-shadow">
          <div className="px-8 py-6 flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-4">
              <div className="h-12 w-12 rounded-xl bg-[#0E9AA7] flex items-center justify-center shrink-0">
                <ShieldCheck className="h-6 w-6 text-white" strokeWidth={1.75} />
              </div>
              <div>
                <p className="font-display text-xl font-extrabold text-white">Verified Construction Partners</p>
                <p className="text-sm text-white/70">Background-checked contractors, architects & suppliers across India.</p>
              </div>
            </div>
            <span className="inline-flex items-center gap-2 rounded-xl bg-white text-slate-900 group-hover:bg-[#EBA05B] font-semibold text-sm px-5 py-2.5 transition-colors">
              Explore partners <ArrowRight className="h-4 w-4 group-hover:translate-x-0.5 transition-transform" strokeWidth={2} />
            </span>
          </div>
        </Link>
      </section>

      {/* STORIES / BLOG PREVIEW */}
      <section className="max-w-7xl mx-auto px-6 pt-16 lg:pt-20">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div className="max-w-2xl">
            <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Savings stories</p>
            <h2 className="mt-3 font-display text-3xl sm:text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">
              Delhi-NCR homeowners saving lakhs.
            </h2>
          </div>
          <Link to="/blog" data-testid="stories-viewall" className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0E9AA7] hover:gap-2.5 transition-all">
            Read all stories <ArrowRight className="h-4 w-4" strokeWidth={2} />
          </Link>
        </div>
        <div className="mt-10 grid grid-cols-1 md:grid-cols-3 gap-6">
          {STORIES.slice(0, 3).map((s) => (
            <Link key={s.id} to="/blog" data-testid={`story-card-${s.id}`}
              className="group card-premium rounded-2xl overflow-hidden hover:-translate-y-1.5 transition-transform duration-300">
              <div className="relative h-48 overflow-hidden">
                <img src={s.image} alt={s.title} className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500" />
                <span className="absolute top-3 left-3 inline-flex items-center gap-1 rounded-full bg-white/95 text-slate-900 px-2.5 py-1 text-xs font-bold shadow-sm">
                  <TrendingDown className="h-3.5 w-3.5 text-[#0E9AA7]" strokeWidth={2} /> Saved {s.saving}
                </span>
              </div>
              <div className="p-6">
                <p className="text-xs text-slate-400">{s.city} · {s.area}</p>
                <h3 className="mt-2 font-display text-lg font-bold text-slate-900 leading-snug line-clamp-2">{s.title}</h3>
                <p className="mt-3 text-sm text-slate-600 leading-relaxed line-clamp-2">{s.summary}</p>
                <span className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-[#0E9AA7] group-hover:gap-2 transition-all">Read story <ArrowRight className="h-4 w-4" strokeWidth={2} /></span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section id="how" className="max-w-7xl mx-auto px-6 py-20 lg:py-28">
        <div className="max-w-2xl">
          <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">How it works</p>
          <h2 className="mt-3 font-display text-3xl sm:text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">
            From plans to peace of mind in four steps.
          </h2>
        </div>
        <div className="mt-14 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          {steps.map((s) => (
            <div key={s.n} data-testid={`step-${s.n}`}
              className="card-premium rounded-2xl p-7 hover:-translate-y-1.5 transition-transform duration-300">
              <div className="flex items-center justify-between">
                <div className="h-12 w-12 rounded-xl bg-[#0E9AA7]/10 flex items-center justify-center">
                  <s.icon className="h-6 w-6 text-[#0E9AA7]" strokeWidth={1.5} />
                </div>
                <span className="font-display text-4xl font-extrabold text-slate-100">{s.n}</span>
              </div>
              <h3 className="mt-6 font-display text-lg font-bold text-slate-900">{s.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{s.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* WHY BUILDGUARD */}
      <section id="why" className="relative">
        <div className="absolute inset-0 soft-grid opacity-70" />
        <div className="relative max-w-7xl mx-auto px-6 py-20 lg:py-28">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-12">
            <div className="lg:col-span-4">
              <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Why Nirmantra.ai</p>
              <h2 className="mt-3 font-display text-3xl sm:text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">
                Advice that's always on your side.
              </h2>
              <p className="mt-5 text-slate-600 leading-relaxed">
                We combine AI-powered project analysis with independent human expertise — so you make expensive decisions with clarity, not guesswork.
              </p>
              <Button onClick={startLogin} data-testid="why-cta"
                className="mt-8 bg-slate-900 hover:bg-[#0E9AA7] text-white rounded-xl h-12 px-7 transition-colors">
                Start free <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
              </Button>
            </div>
            <div className="lg:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-4">
              {usps.map((u) => (
                <div key={u.title} className="card-premium rounded-2xl p-6 flex gap-4">
                  <div className="h-10 w-10 shrink-0 rounded-lg bg-[#0E9AA7]/10 flex items-center justify-center">
                    <u.icon className="h-5 w-5 text-[#0E9AA7]" strokeWidth={1.6} />
                  </div>
                  <div>
                    <h3 className="font-semibold text-slate-900">{u.title}</h3>
                    <p className="mt-1 text-sm leading-relaxed text-slate-600">{u.desc}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* TESTIMONIALS */}
      <section id="testimonials" className="max-w-7xl mx-auto px-6 py-20 lg:py-28">
        <div className="max-w-2xl">
          <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Homeowners trust us</p>
          <h2 className="mt-3 font-display text-3xl sm:text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">
            Real confidence, real savings.
          </h2>
        </div>
        <div className="mt-14 grid grid-cols-1 md:grid-cols-3 gap-6">
          {testimonials.map((t) => (
            <div key={t.name} className="card-premium rounded-2xl p-7 flex flex-col">
              <Quote className="h-7 w-7 text-[#0E9AA7]/30" strokeWidth={1.5} />
              <div className="flex gap-0.5 mt-4">
                {[...Array(5)].map((_, i) => <Star key={i} className="h-4 w-4 fill-[#0E9AA7] text-[#0E9AA7]" />)}
              </div>
              <p className="mt-4 text-slate-700 leading-relaxed flex-1">"{t.quote}"</p>
              <div className="mt-6 flex items-center gap-3">
                <div className="h-10 w-10 rounded-full bg-slate-900 text-white flex items-center justify-center font-semibold text-sm">{t.initials}</div>
                <div>
                  <p className="font-semibold text-slate-900 text-sm">{t.name}</p>
                  <p className="text-xs text-slate-500">{t.role}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section id="cta" className="max-w-7xl mx-auto px-6 pb-20 lg:pb-28">
        <div className="relative rounded-3xl overflow-hidden">
          <img src="https://images.unsplash.com/photo-1721815693498-cc28507c0ba2?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwxfHxwcmVtaXVtJTIwbW9kZXJuJTIwaG91c2UlMjBleHRlcmlvcnxlbnwwfHx8fDE3ODU3MzgyMjR8MA&ixlib=rb-4.1.0&q=85"
            alt="Premium home" className="w-full h-[380px] object-cover" />
          <div className="absolute inset-0 bg-gradient-to-r from-slate-900/85 via-slate-900/70 to-slate-900/30" />
          <div className="absolute inset-0 flex flex-col justify-center px-8 lg:px-16 max-w-2xl">
            <h2 className="font-display text-3xl lg:text-4xl tracking-tight font-extrabold text-white">
              Your dream home deserves a second opinion.
            </h2>
            <p className="mt-4 text-white/85 leading-relaxed">
              Get your AI Construction Health Report free, and book an independent expert whenever you need one.
            </p>
            <div className="mt-7 flex flex-col sm:flex-row gap-3">
              <Button onClick={startLogin} data-testid="cta-primary"
                className="bg-[#0E9AA7] hover:bg-white hover:text-slate-900 text-white rounded-xl h-12 px-7 transition-colors">
                Get My Construction Health Report
              </Button>
              <Button onClick={startLogin} data-testid="cta-secondary" variant="outline"
                className="rounded-xl h-12 px-7 bg-transparent text-white border-white/40 hover:bg-white hover:text-slate-900 transition-colors">
                Book Expert Consultation
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" className="max-w-3xl mx-auto px-6 pb-24">
        <div className="text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">FAQ</p>
          <h2 className="mt-3 font-display text-3xl sm:text-4xl tracking-tighter font-extrabold text-slate-900">
            Questions, answered.
          </h2>
        </div>
        <Accordion type="single" collapsible className="mt-10">
          {faqs.map(([q, a], i) => (
            <AccordionItem key={i} value={`faq-${i}`} data-testid={`faq-${i}`} className="border-slate-200">
              <AccordionTrigger className="text-left font-semibold text-slate-900 hover:no-underline hover:text-[#0E9AA7]">{q}</AccordionTrigger>
              <AccordionContent className="text-slate-600 leading-relaxed">{a}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      <Footer />
    </div>
  );
}
