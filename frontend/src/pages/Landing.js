import { ShieldCheck, FileSearch, TrendingDown, AlertTriangle, MessageSquare, CalendarCheck, ArrowRight, CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";

// REMINDER: DO NOT HARDCODE THE URL, OR ADD ANY FALLBACKS OR REDIRECT URLS, THIS BREAKS THE AUTH
const login = () => {
  const redirectUrl = window.location.origin + "/dashboard";
  window.location.href = `https://auth.emergentagent.com/?redirect=${encodeURIComponent(redirectUrl)}`;
};

const features = [
  { icon: FileSearch, title: "Document Intelligence", desc: "Upload floor plans, BOQs, quotations & soil reports. Our AI reads and audits every line." },
  { icon: TrendingDown, title: "Cost Optimization", desc: "Discover exactly where your budget leaks and how much you can save before you pour concrete." },
  { icon: AlertTriangle, title: "Risk Detection", desc: "Catch structural, contractual and budgetary red flags early — before they become expensive." },
  { icon: MessageSquare, title: "AI Advisor", desc: "Ask anything about your build. Get grounded, India-specific answers in plain language." },
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-[#FAFAFA]">
      {/* Nav */}
      <header className="backdrop-blur-xl bg-white/80 border-b border-slate-200/60 z-50 sticky top-0">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 bg-[#C25E30] flex items-center justify-center">
              <ShieldCheck className="h-5 w-5 text-white" strokeWidth={1.75} />
            </div>
            <span className="font-display font-extrabold text-lg tracking-tight text-slate-900">BuildGuard</span>
          </div>
          <Button onClick={login} data-testid="nav-login-button"
            className="bg-slate-900 hover:bg-[#C25E30] text-white rounded-none transition-colors">
            Sign in
          </Button>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div className="max-w-7xl mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-10 pt-16 pb-20 lg:pt-24 lg:pb-28 items-center">
          <div className="lg:col-span-6">
            <div className="inline-flex items-center gap-2 border border-slate-200 bg-white px-3 py-1.5 mb-6">
              <span className="h-2 w-2 bg-[#C25E30]" />
              <span className="text-xs font-medium tracking-wide text-slate-600 uppercase">For homeowners building in India</span>
            </div>
            <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl tracking-tighter font-extrabold text-slate-900 leading-[1.05]">
              Build your home <br />with <span className="text-[#C25E30]">total confidence.</span>
            </h1>
            <p className="mt-6 text-base sm:text-lg leading-relaxed text-slate-600 max-w-xl">
              Upload your plans, BOQ and quotations. BuildGuard's AI audits your project and delivers a
              Construction Health Report — with cost estimates, savings, risks and next steps.
            </p>
            <div className="mt-8 flex flex-col sm:flex-row gap-4">
              <Button onClick={login} data-testid="hero-get-started-button"
                className="bg-[#C25E30] hover:bg-slate-900 text-white rounded-none h-12 px-8 text-base transition-colors">
                Get your free report <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
              </Button>
            </div>
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
              {["No credit card", "Secure document storage", "India-specific rates"].map((t) => (
                <div key={t} className="flex items-center gap-2 text-sm text-slate-500">
                  <CheckCircle2 className="h-4 w-4 text-[#C25E30]" strokeWidth={1.75} /> {t}
                </div>
              ))}
            </div>
          </div>
          <div className="lg:col-span-6 relative">
            <div className="relative border border-slate-200 shadow-sm bg-white">
              <img src="https://images.unsplash.com/photo-1613490493576-7fde63acd811?crop=entropy&cs=srgb&fm=jpg&ixid=M3w4NTYxNzV8MHwxfHNlYXJjaHwyfHxtb2Rlcm4lMjBob21lJTIwY29uc3RydWN0aW9uJTIwYXJjaGl0ZWN0dXJlfGVufDB8fHx8MTc4NTczODIyNXww&ixlib=rb-4.1.0&q=85"
                alt="Modern home construction" className="w-full h-[380px] lg:h-[520px] object-cover" />
              <div className="absolute bottom-4 left-4 right-4 backdrop-blur-md bg-white/90 border border-slate-200 p-5">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs uppercase tracking-wide text-slate-500">Project Health Score</p>
                    <p className="font-display text-3xl font-extrabold text-slate-900">82<span className="text-lg text-slate-400">/100</span></p>
                  </div>
                  <div className="text-right">
                    <p className="text-xs uppercase tracking-wide text-slate-500">Est. Cost</p>
                    <p className="font-display text-2xl font-bold text-[#C25E30]">₹41.6L</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Features */}
      <section className="max-w-7xl mx-auto px-6 py-16 border-t border-slate-200">
        <h2 className="font-display text-2xl sm:text-3xl lg:text-4xl tracking-tight font-bold text-slate-900 max-w-2xl">
          Everything you need to keep your build on track.
        </h2>
        <div className="mt-10 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          {features.map((f) => (
            <div key={f.title} data-testid={`feature-${f.title}`}
              className="bg-white border border-slate-200/80 shadow-sm p-6 hover:-translate-y-1 hover:shadow-md hover:border-slate-300 transition-transform duration-200">
              <div className="h-11 w-11 bg-[#C25E30]/10 flex items-center justify-center mb-4">
                <f.icon className="h-6 w-6 text-[#C25E30]" strokeWidth={1.5} />
              </div>
              <h3 className="font-display text-lg font-bold text-slate-900">{f.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{f.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="max-w-7xl mx-auto px-6 pb-24">
        <div className="relative border border-slate-200 overflow-hidden">
          <img src="https://images.unsplash.com/photo-1721815693498-cc28507c0ba2?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwxfHxwcmVtaXVtJTIwbW9kZXJuJTIwaG91c2UlMjBleHRlcmlvcnxlbnwwfHx8fDE3ODU3MzgyMjR8MA&ixlib=rb-4.1.0&q=85"
            alt="Premium home" className="w-full h-[340px] object-cover" />
          <div className="absolute inset-0 bg-slate-900/55" />
          <div className="absolute inset-0 flex flex-col justify-center px-8 lg:px-16 max-w-2xl">
            <h2 className="font-display text-3xl lg:text-4xl tracking-tight font-extrabold text-white">
              Book a consultation with our experts.
            </h2>
            <p className="mt-4 text-white/85 leading-relaxed">
              Online or on-site. Get a human expert to walk through your report and your next moves.
            </p>
            <div className="mt-6">
              <Button onClick={login} data-testid="cta-book-button"
                className="bg-[#C25E30] hover:bg-white hover:text-slate-900 text-white rounded-none h-12 px-8 transition-colors">
                Start now <CalendarCheck className="ml-2 h-4 w-4" strokeWidth={1.75} />
              </Button>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t border-slate-200 py-8">
        <div className="max-w-7xl mx-auto px-6 text-sm text-slate-400">© 2026 BuildGuard. Build smart, build safe.</div>
      </footer>
    </div>
  );
}
