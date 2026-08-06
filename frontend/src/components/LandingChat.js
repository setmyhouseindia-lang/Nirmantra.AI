import { useState } from "react";
import { startLogin } from "@/components/Footer";
import { Button } from "@/components/ui/button";
import {
  Plus, ArrowUp, Mic, AudioLines, Sparkles, Lock,
  Calculator, FileText, TrendingDown, ShieldAlert, Scale
} from "lucide-react";

const PILLS = [
  { label: "Estimate cost", icon: Calculator },
  { label: "Review my BOQ", icon: FileText },
  { label: "Cut my costs", icon: TrendingDown },
  { label: "Check risks", icon: ShieldAlert },
  { label: "Compare quotes", icon: Scale },
];

function greeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

export default function LandingChat() {
  const [input, setInput] = useState("");
  const [gated, setGated] = useState(false);

  const ask = (text) => {
    const q = (text ?? input).trim();
    if (!q) return;
    setInput(q);
    setGated(true);
  };

  return (
    <section className="relative overflow-hidden" data-testid="landing-chat-section">
      <div className="absolute inset-0 -z-10">
        <div className="absolute top-0 left-1/2 -translate-x-1/2 h-72 w-[42rem] max-w-full rounded-full bg-[#0E9AA7]/10 blur-[120px]" />
      </div>
      <div className="max-w-3xl mx-auto px-6 pt-20 pb-16 lg:pt-24 lg:pb-20 text-center">
        <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-4 py-1.5 mb-8 shadow-sm">
          <Sparkles className="h-3.5 w-3.5 text-[#0E9AA7]" strokeWidth={2} />
          <span className="text-xs font-semibold tracking-wide text-slate-600">Nirmantra AI · Powered by NCIS™</span>
        </div>

        <h2 className="font-display text-3xl sm:text-4xl lg:text-5xl tracking-tight font-extrabold text-slate-900 flex items-center justify-center gap-3">
          <Sparkles className="h-7 w-7 sm:h-8 sm:w-8 text-[#EBA05B]" strokeWidth={1.75} />
          <span>{greeting()}, let's build smarter.</span>
        </h2>
        <p className="mt-3 text-base text-slate-500">Ask anything about your construction budget, quotations, materials or risks.</p>

        {/* Composer */}
        <div className="mt-9 text-left">
          <div className="rounded-3xl border border-slate-200 bg-white shadow-[0_10px_40px_-24px_rgba(11,27,43,0.35)] p-4 transition-shadow focus-within:shadow-[0_16px_50px_-24px_rgba(14,154,167,0.5)] focus-within:border-[#0E9AA7]/50">
            <textarea
              data-testid="landing-chat-input"
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } }}
              placeholder="Ask Nirmantra AI about your construction project…"
              className="w-full resize-none bg-transparent px-2 pt-1 text-base text-slate-800 placeholder:text-slate-400 outline-none"
            />
            <div className="flex items-center justify-between mt-2">
              <button data-testid="landing-chat-plus" onClick={() => ask("Help me review my construction project")}
                className="h-9 w-9 rounded-full border border-slate-200 flex items-center justify-center text-slate-500 hover:border-[#0E9AA7] hover:text-[#0E9AA7] transition-colors">
                <Plus className="h-4 w-4" strokeWidth={2} />
              </button>
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-slate-600 rounded-lg bg-slate-100 px-2.5 py-1.5">NCIS™ Advisor</span>
                <button className="h-9 w-9 rounded-full flex items-center justify-center text-slate-400 hover:text-[#0E9AA7] transition-colors" aria-label="Voice" onClick={() => ask("")}>
                  <Mic className="h-4 w-4" strokeWidth={1.75} />
                </button>
                <span className="hidden sm:flex h-9 w-9 rounded-full items-center justify-center text-slate-300">
                  <AudioLines className="h-4 w-4" strokeWidth={1.75} />
                </span>
                <Button data-testid="landing-chat-send" onClick={() => ask()}
                  className="h-9 w-9 p-0 rounded-full bg-[#0E9AA7] hover:bg-[#0B7E89] text-white transition-colors">
                  <ArrowUp className="h-4 w-4" strokeWidth={2.25} />
                </Button>
              </div>
            </div>
          </div>

          {/* Quick action pills */}
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {PILLS.map((p) => (
              <button key={p.label} data-testid="landing-chat-pill" onClick={() => ask(p.label)}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-600 hover:border-[#0E9AA7] hover:text-[#0E9AA7] transition-colors">
                <p.icon className="h-4 w-4" strokeWidth={1.75} /> {p.label}
              </button>
            ))}
          </div>

          {/* Login gate */}
          {gated && (
            <div data-testid="landing-chat-gate" className="mt-5 animate-fade-up rounded-2xl border border-[#0E9AA7]/25 bg-[#0E9AA7]/5 px-5 py-4 flex flex-col sm:flex-row items-center justify-between gap-3">
              <div className="flex items-center gap-3 text-left">
                <div className="h-10 w-10 rounded-xl bg-[#0E9AA7]/15 flex items-center justify-center shrink-0">
                  <Lock className="h-5 w-5 text-[#0E9AA7]" strokeWidth={1.75} />
                </div>
                <div>
                  <p className="font-semibold text-slate-900 text-sm">Please sign in to start chatting</p>
                  <p className="text-xs text-slate-500">It's free — you'll also unlock your Construction Health Report, cost estimates & secure document analysis.</p>
                </div>
              </div>
              <Button data-testid="landing-chat-login" onClick={startLogin}
                className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-10 px-5 text-sm shrink-0 transition-colors">
                Sign in to continue
              </Button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
