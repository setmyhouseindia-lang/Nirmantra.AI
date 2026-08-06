import { useNavigate } from "react-router-dom";
import PublicNav from "@/components/PublicNav";
import Footer, { startLogin } from "@/components/Footer";
import { bookConsultation } from "@/components/ConsultCTA";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Check, ShieldCheck, Sparkles, ArrowRight, Star } from "lucide-react";

const TRUST = ["Zero Project Commission", "Independent Advice", "No Hidden Charges", "AI + Human Experts", "Property Owner First"];

const PLANS = [
  {
    name: "AI Starter Plan", price: "Free", priceNote: "Beta — unlimited during beta", validity: "Unlimited (Beta)",
    bestFor: "Planning stage", cta: "Start Free", action: "start",
    features: ["Unlimited Projects", "AI Construction Health Report", "NCIS AI Chat", "Document Storage", "Construction Checklist", "Project Scheduler", "Basic Estimate", "Construction Knowledge Library", "Email Support"],
  },
  {
    name: "Expert Consultation", price: "Free", priceNote: "During Beta · later 30 min ₹199 / 60 min ₹499", validity: "One session",
    bestFor: "A second opinion", cta: "Book Consultation", action: "consult",
    features: ["One Online Consultation", "Project Review", "Budget Review", "Material Guidance", "Meeting Summary"],
  },
  {
    name: "Smart Construction Plan", price: "₹4,999", priceNote: "Starting price", validity: "30 Days",
    bestFor: "Customers preparing to construct", cta: "Choose Plan", action: "consult", popular: true,
    features: ["AI Estimate Studio", "Professional Estimate", "Cost Tree", "BOQ Review", "Budget Optimization", "One Expert Consultation", "Construction Roadmap", "Email Support"],
  },
  {
    name: "Project Advisory Plan", price: "₹14,999", priceNote: "Starting price", validity: "90 Days",
    bestFor: "Projects under construction", cta: "Get Started", action: "consult",
    features: ["Dedicated Construction Advisor", "Unlimited AI Advisory", "4 Online Meetings", "2 Site Visits", "Monthly Report", "WhatsApp Support", "Budget Review", "Vendor Guidance", "Material Guidance"],
  },
  {
    name: "Construction Success Plan", price: "₹39,999", priceNote: "Starting price", validity: "12 Months",
    bestFor: "End-to-end peace of mind", cta: "Talk to Advisor", action: "consult",
    features: ["Dedicated Advisor", "Unlimited AI Support", "Unlimited Online Meetings", "4 Site Visits Every Month", "Monthly Executive Report", "Budget Monitoring", "Vendor Guidance", "Priority Support", "Project Reviews"],
  },
  {
    name: "Owner's Representative Plan", price: "Custom", priceNote: "Tailored engagement", validity: "As required",
    bestFor: "NRI · Commercial · Luxury Villas · Busy Professionals", cta: "Contact Sales", action: "contact",
    features: ["Senior Construction Advisor", "Complete Project Governance", "Executive Reporting", "Vendor Coordination", "Risk Review", "Construction Monitoring", "Unlimited Advisory", "Priority Support"],
  },
];

export default function AdvisoryPlans() {
  const navigate = useNavigate();
  const { user } = useAuth();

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

      <Footer />
    </div>
  );
}
