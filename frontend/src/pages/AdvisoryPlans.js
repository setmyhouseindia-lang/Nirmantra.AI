import { useState } from "react";
import { useNavigate } from "react-router-dom";
import PublicNav from "@/components/PublicNav";
import Footer, { startLogin } from "@/components/Footer";
import { bookConsultation } from "@/components/ConsultCTA";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Check, ShieldCheck, Sparkles, ArrowRight, Star, Minus, Clock, Briefcase, Plus } from "lucide-react";
import { toast } from "sonner";

const inr = (n) => `₹${n.toLocaleString("en-IN")}`;

const COMPARE_COLS = ["AI Starter", "Expert Consult", "Smart", "Project Advisory", "Construction Success", "Owner's Rep"];
const COMPARE_ROWS = [
  { label: "Validity", v: ["Unlimited (Beta)", "One session", "30 Days", "90 Days", "12 Months", "As required"] },
  { label: "AI Health Report", v: [true, false, true, true, true, true] },
  { label: "AI Chat", v: [true, false, true, "Unlimited", "Unlimited", "Unlimited"] },
  { label: "Estimate Studio", v: ["Basic", false, true, true, true, true] },
  { label: "Cost Tree", v: [false, false, true, true, true, true] },
  { label: "BOQ Review", v: [false, false, true, true, true, true] },
  { label: "Expert Consultation", v: [false, "1 session", "1", true, "Unlimited", "Unlimited"] },
  { label: "Dedicated Advisor", v: [false, false, false, true, true, "Senior"] },
  { label: "Site Visits", v: [false, false, false, "2", "2 / month", true] },
  { label: "Online Meetings", v: [false, "1", "1", "4", "Unlimited", "Unlimited"] },
  { label: "Monthly Reports", v: [false, false, false, true, "Executive", "Executive"] },
  { label: "WhatsApp Support", v: [false, false, false, true, true, true] },
  { label: "Priority Support", v: [false, false, false, false, true, true] },
  { label: "Response Time", v: ["Email", "—", "Email", "24 hours", "Priority", "Priority"] },
  { label: "Price", v: ["Free", "₹199+", "₹4,999+", "₹14,999+", "₹69,999+", "Custom"], price: true },
];

const DPM_DELIVERABLES = [
  "6 Site Visits Per Month (max 2 hours each)", "Weekly Progress Report", "Photo Documentation",
  "Quality Checklist", "Material Verification", "Execution Observation", "Progress Monitoring",
  "Monthly Executive Report", "Owner Coordination", "Emergency Consultation",
  "Priority WhatsApp", "Priority Calling", "Response Time — Within 4 Hours",
];

const ADDONS = [
  { name: "Extra Site Visit", price: 2500 },
  { name: "Structural Drawing Review", price: 3500 },
  { name: "BOQ Verification", price: 4500 },
  { name: "Material Inspection", price: 3000 },
  { name: "Construction Quality Audit", price: 5000 },
  { name: "Waterproofing Audit", price: 2500 },
  { name: "Electrical Audit", price: 3500 },
  { name: "Interior Design Review", price: 4000 },
];

const TRUST = ["Zero Project Commission", "Independent Advice", "No Hidden Charges", "AI + Human Experts", "Property Owner First"];

const PLANS = [
  {
    name: "AI Starter Plan", price: "Free", priceNote: "Beta — unlimited during beta", validity: "Unlimited (Beta)",
    bestFor: "Planning stage", cta: "Start Free", action: "start",
    features: ["Unlimited Projects", "AI Construction Health Report", "NCIS AI Chat", "Document Storage", "Construction Checklist", "Project Scheduler", "Basic Estimate", "Construction Knowledge Library", "Email Support"],
  },
  {
    name: "Expert Consultation", price: "Starting ₹199", priceNote: "30 min ₹199 · 60 min ₹499", validity: "One session",
    bestFor: "A second opinion", cta: "Book Consultation", action: "consult",
    features: ["One Online Consultation", "Project Review", "Budget Review", "Material Guidance", "Meeting Summary"],
  },
  {
    name: "Smart Construction Plan", price: "₹4,999", priceNote: "Starting price", validity: "30 Days",
    bestFor: "Customers preparing to construct", cta: "Get Started", action: "consult",
    features: ["AI Estimate Studio", "Professional Estimate", "Cost Tree", "BOQ Review", "Budget Optimization", "One Expert Consultation", "Construction Roadmap", "Email Support"],
  },
  {
    name: "Project Advisory Plan", price: "₹14,999", priceNote: "Starting price", validity: "90 Days",
    bestFor: "Projects under construction", cta: "Get Started", action: "consult", popular: true,
    features: ["Dedicated Construction Advisor", "Unlimited AI Advisory", "4 Online Meetings", "2 Site Visits", "Monthly Report", "WhatsApp Support", "Budget Review", "Vendor Guidance", "Material Guidance"],
  },
  {
    name: "Construction Success Plan", price: "₹69,999", priceNote: "Starting price", validity: "12 Months",
    bestFor: "End-to-end peace of mind", cta: "Get Started", action: "consult",
    features: ["Dedicated Advisor", "Unlimited AI Support", "Unlimited Online Meetings", "2 Site Visits Every Month", "Monthly Executive Report", "Budget Monitoring", "Vendor Guidance", "Priority Support", "Project Reviews"],
  },
  {
    name: "Owner's Representative Plan", price: "Custom", priceNote: "Tailored engagement", validity: "As required",
    bestFor: "NRI · Commercial · Luxury Villas · Busy Professionals", cta: "Get Started", action: "contact",
    features: ["Senior Construction Advisor", "Complete Project Governance", "Executive Reporting", "Vendor Coordination", "Risk Review", "Construction Monitoring", "Unlimited Advisory", "Priority Support"],
  },
];

export default function AdvisoryPlans() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [selected, setSelected] = useState([]);

  const toggle = (name) => setSelected((s) => s.includes(name) ? s.filter((x) => x !== name) : [...s, name]);
  const total = ADDONS.filter((a) => selected.includes(a.name)).reduce((sum, a) => sum + a.price, 0);

  const handle = (action) => {
    if (action === "start") return startLogin();
    if (action === "contact") return navigate("/contact");
    return bookConsultation(navigate, user);
  };

  return (
    <div className="min-h-screen bg-white">
      <PublicNav />

      {/* HERO */}
      <section className="relative overflow-hidden bg-gradient-to-br from-[#0B1B2B] via-[#0e2c4d] to-[#0b6e78] text-white">
        <div className="absolute inset-0 ncis-grid-bg opacity-60" />
        <div className="absolute -top-24 right-10 h-96 w-96 rounded-full bg-[#2563eb]/25 blur-[130px]" />
        <div className="absolute -bottom-28 -left-16 h-96 w-96 rounded-full bg-[#0E9AA7]/25 blur-[130px]" />
        <div className="relative max-w-5xl mx-auto px-6 pt-20 pb-16 text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-4 py-1.5 text-xs font-semibold tracking-wide text-white/80">
            <Sparkles className="h-3.5 w-3.5 text-[#7dd3fc]" /> OPTIONAL PREMIUM SERVICES
          </div>
          <h1 className="mt-6 font-display text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tighter leading-[1.05]">Construction Advisory Plans</h1>
          <p className="mt-5 font-display text-xl sm:text-2xl font-bold text-[#7dd3fc]">AI when you need speed. Experts when you need confidence.</p>
          <p className="mt-5 max-w-3xl mx-auto text-base text-white/70 leading-relaxed">
            NCIS™ provides powerful AI-driven construction intelligence, but some decisions require experienced professionals.
            Our Construction Advisory Plans help homeowners and commercial property owners build smarter — while remaining completely independent.
          </p>
          {/* Trust banner */}
          <div className="mt-8 flex flex-wrap justify-center gap-2.5">
            {TRUST.map((t) => (
              <span key={t} className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3.5 py-1.5 text-sm text-white/85">
                <Check className="h-4 w-4 text-[#7dd3fc]" strokeWidth={2.5} /> {t}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* PLANS GRID */}
      <section className="max-w-7xl mx-auto px-6 py-16 lg:py-20">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 items-stretch" data-testid="plans-grid">
          {PLANS.map((p, i) => (
            <div key={p.name} data-testid={`plan-card-${i}`}
              className={`relative flex flex-col rounded-3xl border bg-white p-7 transition-all duration-300 hover:-translate-y-1.5 ${p.popular ? "border-[#0E9AA7] ring-2 ring-[#0E9AA7] shadow-[0_24px_60px_-30px_rgba(14,154,167,0.6)]" : "border-slate-200 hover:border-[#0E9AA7]/50 hover:shadow-[0_18px_40px_-24px_rgba(11,27,43,0.35)]"}`}>
              {p.popular && (
                <span className="absolute -top-3 left-1/2 -translate-x-1/2 inline-flex items-center gap-1 rounded-full bg-gradient-to-r from-[#2563eb] to-[#0E9AA7] text-white text-xs font-bold px-3 py-1 shadow" data-testid={`plan-popular-${i}`}>
                  <Star className="h-3.5 w-3.5 fill-white" /> Most Popular
                </span>
              )}
              <h3 className="font-display text-xl font-extrabold text-slate-900">{p.name}</h3>
              <div className="mt-3 flex items-end gap-1">
                <span className="font-display text-4xl font-extrabold bg-gradient-to-r from-[#1e3a8a] to-[#0E9AA7] bg-clip-text text-transparent">{p.price}</span>
              </div>
              <p className="mt-1 text-xs text-slate-500">{p.priceNote}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <span className="text-xs font-semibold rounded-full bg-slate-100 text-slate-600 px-3 py-1">Validity: {p.validity}</span>
              </div>
              <p className="mt-3 text-sm text-slate-500"><span className="font-semibold text-slate-700">Best for:</span> {p.bestFor}</p>

              <ul className="mt-5 space-y-2.5 flex-1">
                {p.features.map((f) => (
                  <li key={f} className="flex items-start gap-2.5 text-sm text-slate-700">
                    <span className="mt-0.5 h-5 w-5 shrink-0 rounded-full bg-[#0E9AA7]/10 flex items-center justify-center"><Check className="h-3.5 w-3.5 text-[#0E9AA7]" strokeWidth={3} /></span>
                    {f}
                  </li>
                ))}
              </ul>

              <Button data-testid={`plan-cta-${i}`} onClick={() => handle(p.action)}
                className={`mt-7 w-full rounded-xl h-12 text-sm font-semibold transition-colors ${p.popular ? "bg-[#0E9AA7] hover:bg-[#0B7E89] text-white" : "bg-slate-900 hover:bg-[#0E9AA7] text-white"}`}>
                {p.cta} <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
              </Button>
            </div>
          ))}
        </div>

        {/* Independence reassurance */}
        <div className="mt-14 rounded-3xl border border-slate-200 bg-slate-50 p-8 flex flex-col sm:flex-row items-start gap-5" data-testid="plans-independence">
          <div className="h-12 w-12 rounded-2xl bg-[#0E9AA7]/10 flex items-center justify-center shrink-0"><ShieldCheck className="h-6 w-6 text-[#0E9AA7]" strokeWidth={1.75} /></div>
          <div>
            <h3 className="font-display text-lg font-extrabold text-slate-900">Nirmantra.ai is not a contractor or a broker.</h3>
            <p className="mt-2 text-slate-600 leading-relaxed max-w-3xl">
              We are India's AI-powered construction intelligence platform. These advisory plans are optional premium services for
              owners who want expert human guidance — with zero project commission and completely independent advice. You always
              choose your own contractors and materials.
            </p>
          </div>
        </div>
      </section>

      {/* COMPARISON TABLE */}
      <section className="max-w-7xl mx-auto px-6 pb-16" data-testid="plans-compare">
        <div className="text-center max-w-2xl mx-auto mb-10">
          <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Compare</p>
          <h2 className="mt-3 font-display text-3xl sm:text-4xl font-extrabold tracking-tight text-slate-900">Find the right level of guidance</h2>
        </div>
        <div className="overflow-x-auto rounded-2xl border border-slate-200 shadow-sm">
          <table className="w-full min-w-[900px] text-sm border-collapse">
            <thead>
              <tr>
                <th className="sticky left-0 z-10 bg-slate-900 text-white text-left px-5 py-4 font-semibold">Feature</th>
                {COMPARE_COLS.map((c, i) => (
                  <th key={c} className={`px-4 py-4 text-center font-semibold text-white ${i === 2 ? "bg-[#0E9AA7]" : "bg-slate-800"}`}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {COMPARE_ROWS.map((r, ri) => (
                <tr key={r.label} className={ri % 2 ? "bg-slate-50/70" : "bg-white"} data-testid={`compare-row-${ri}`}>
                  <td className={`sticky left-0 z-10 px-5 py-3.5 font-medium text-slate-800 ${ri % 2 ? "bg-slate-50/70" : "bg-white"} ${r.price ? "font-bold" : ""}`}>{r.label}</td>
                  {r.v.map((val, ci) => (
                    <td key={ci} className={`px-4 py-3.5 text-center ${ci === 2 ? "bg-[#0E9AA7]/5" : ""}`}>
                      {val === true ? <Check className="h-5 w-5 text-[#0E9AA7] mx-auto" strokeWidth={3} />
                        : val === false ? <Minus className="h-4 w-4 text-slate-300 mx-auto" strokeWidth={2.5} />
                        : <span className={`${r.price ? "font-bold text-slate-900" : "text-slate-600"}`}>{val}</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* DPM ADD-ON */}
      <section className="max-w-7xl mx-auto px-6 pb-16" data-testid="dpm-section">
        <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#0B1B2B] via-[#0e2c4d] to-[#0b6e78] text-white p-8 sm:p-12">
          <div className="absolute inset-0 ncis-grid-bg opacity-40" />
          <div className="absolute -top-16 right-10 h-72 w-72 rounded-full bg-[#2563eb]/25 blur-[120px]" />
          <div className="relative">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#EBA05B] text-slate-900 text-xs font-bold px-3 py-1"><Star className="h-3.5 w-3.5 fill-slate-900" /> Most Requested</span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/5 text-xs font-semibold px-3 py-1">ADD-ON ONLY</span>
            </div>
            <div className="mt-5 flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4">
              <div>
                <h2 className="font-display text-3xl sm:text-4xl font-extrabold tracking-tight flex items-center gap-3"><Briefcase className="h-8 w-8 text-[#7dd3fc]" strokeWidth={1.6} /> Dedicated Project Manager (DPM)</h2>
                <p className="mt-3 max-w-3xl text-white/75 leading-relaxed">
                  A Dedicated Project Manager independently monitors your project, performs site reviews, documents progress,
                  identifies execution risks and submits periodic reports.
                </p>
              </div>
              <div className="shrink-0">
                <p className="font-display text-4xl font-extrabold text-[#7dd3fc]">₹12,000</p>
                <p className="text-sm text-white/60">per month</p>
              </div>
            </div>

            <div className="mt-6 rounded-2xl bg-white/5 border border-white/10 px-4 py-3 text-sm text-white/80 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#7dd3fc] shrink-0" /> This is an add-on — it cannot be purchased independently and can only be added to any paid Construction Advisory Plan.
            </div>

            <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-2.5">
              {DPM_DELIVERABLES.map((d) => (
                <div key={d} className="flex items-start gap-2.5 text-sm text-white/85">
                  <Check className="h-4 w-4 text-[#7dd3fc] mt-0.5 shrink-0" strokeWidth={2.5} /> {d}
                </div>
              ))}
            </div>

            <div className="mt-7 flex flex-col sm:flex-row items-start sm:items-center gap-4">
              <Button data-testid="dpm-cta" onClick={() => bookConsultation(navigate, user)}
                className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-12 px-7 font-semibold">
                Add DPM to my Plan <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
              </Button>
              <p className="text-xs text-white/55 max-w-xl">
                The Dedicated Project Manager acts as an independent advisor representing the property owner's interests. The DPM
                does not replace the contractor, architect, structural engineer or site supervisor.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* OPTIONAL ADD-ONS */}
      <section className="max-w-7xl mx-auto px-6 pb-20" data-testid="addons-section">
        <div className="flex items-end justify-between flex-wrap gap-3 mb-8">
          <div>
            <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Optional Add-On Services</p>
            <h2 className="mt-3 font-display text-3xl sm:text-4xl font-extrabold tracking-tight text-slate-900">Add exactly what you need</h2>
            <p className="mt-2 text-slate-500">Select any number of one-time services to add to your plan.</p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5" data-testid="addons-grid">
          {ADDONS.map((a, i) => {
            const on = selected.includes(a.name);
            return (
              <button key={a.name} type="button" data-testid={`addon-${i}`} onClick={() => toggle(a.name)}
                className={`text-left rounded-2xl border p-6 transition-all duration-200 ${on ? "border-[#0E9AA7] ring-2 ring-[#0E9AA7] bg-[#0E9AA7]/5" : "border-slate-200 bg-white hover:border-[#0E9AA7]/50 hover:-translate-y-1"}`}>
                <div className="flex items-start justify-between">
                  <h3 className="font-semibold text-slate-900 pr-2">{a.name}</h3>
                  <span className={`h-6 w-6 shrink-0 rounded-full flex items-center justify-center border ${on ? "bg-[#0E9AA7] border-[#0E9AA7] text-white" : "border-slate-300 text-transparent"}`}>
                    <Check className="h-3.5 w-3.5" strokeWidth={3} />
                  </span>
                </div>
                <p className="mt-3 font-display text-2xl font-extrabold bg-gradient-to-r from-[#1e3a8a] to-[#0E9AA7] bg-clip-text text-transparent">{inr(a.price)}</p>
                <p className="mt-1 text-xs text-slate-400">One-time</p>
              </button>
            );
          })}
        </div>

        {selected.length > 0 && (
          <div className="mt-6 rounded-2xl border border-[#0E9AA7]/30 bg-[#0E9AA7]/5 px-6 py-5 flex flex-col sm:flex-row items-center justify-between gap-4" data-testid="addons-summary">
            <p className="text-sm text-slate-700">
              <b>{selected.length}</b> add-on{selected.length > 1 ? "s" : ""} selected · <span className="font-display text-xl font-extrabold text-slate-900">{inr(total)}</span>
            </p>
            <div className="flex items-center gap-2">
              <Button variant="ghost" onClick={() => setSelected([])} className="rounded-xl text-slate-500">Clear</Button>
              <Button data-testid="addons-cta" onClick={() => { toast.success(`${selected.length} add-on(s) noted — let's set them up`); bookConsultation(navigate, user); }}
                className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-11 px-6">
                Add to my Plan <Plus className="ml-1.5 h-4 w-4" strokeWidth={2.5} />
              </Button>
            </div>
          </div>
        )}
        <p className="mt-4 text-xs text-slate-400">Add-on services complement any paid Construction Advisory Plan and keep your build independent and transparent.</p>
      </section>

      <Footer />
    </div>
  );
}
