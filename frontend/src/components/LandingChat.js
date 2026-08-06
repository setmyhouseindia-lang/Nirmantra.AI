import { useState, useRef, useEffect } from "react";
import { startLogin } from "@/components/Footer";
import { Button } from "@/components/ui/button";
import { Bot, Send, User as UserIcon, Sparkles, Lock, ArrowRight } from "lucide-react";

const SUGGESTIONS = [
  "Is my contractor's BOQ over-quoted?",
  "How much should a 2000 sqft house cost in my city?",
  "What are the biggest hidden costs in construction?",
  "How can I reduce my foundation cost?",
];

const GREETING = "Hi! I'm the Nirmantra AI Advisor. Ask me anything about your construction budget, quotations, materials or risks — I'll help you build smarter.";
const GATE = "Great question! To give you a personalised, project-specific answer, please sign in first. It's free — you'll also unlock your Construction Health Report, cost estimates and secure document analysis.";

export default function LandingChat() {
  const [messages, setMessages] = useState([{ role: "assistant", content: GREETING }]);
  const [input, setInput] = useState("");
  const [gated, setGated] = useState(false);
  const scrollRef = useRef();

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, gated]);

  const ask = (text) => {
    const q = (text ?? input).trim();
    if (!q) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", content: q }, { role: "assistant", content: "__typing__" }]);
    setTimeout(() => {
      setMessages((m) => {
        const copy = [...m];
        copy[copy.length - 1] = { role: "assistant", content: GATE };
        return copy;
      });
      setGated(true);
    }, 700);
  };

  return (
    <section className="max-w-7xl mx-auto px-6 pt-16 lg:pt-20" data-testid="landing-chat-section">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
        <div className="lg:col-span-5">
          <p className="text-sm font-semibold uppercase tracking-wider text-[#0E9AA7]">Ask the AI Advisor</p>
          <h2 className="mt-3 font-display text-3xl sm:text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">
            Your construction questions,<br /><span className="text-[#0E9AA7]">answered by AI.</span>
          </h2>
          <p className="mt-5 text-base text-slate-600 leading-relaxed max-w-md">
            Chat with Nirmantra's AI Advisor about budgets, quotations, materials and risks. Powered by NCIS™ and trained
            on real construction knowledge. Sign in to start a personalised conversation about your project.
          </p>
          <div className="mt-6 flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button key={s} data-testid="landing-chat-suggestion" onClick={() => ask(s)}
                className="text-left text-sm rounded-full border border-slate-200 bg-white px-4 py-2 text-slate-600 hover:border-[#0E9AA7] hover:text-[#0E9AA7] transition-colors">
                {s}
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-7">
          <div className="card-premium rounded-3xl overflow-hidden flex flex-col h-[520px]" data-testid="landing-chat">
            {/* header */}
            <div className="flex items-center gap-3 px-5 py-4 bg-[#0B1B2B] text-white">
              <div className="relative h-10 w-10 rounded-xl bg-[#0E9AA7] flex items-center justify-center">
                <Bot className="h-5 w-5 text-white" strokeWidth={1.75} />
                <span className="absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full bg-emerald-400 border-2 border-[#0B1B2B]" />
              </div>
              <div>
                <p className="font-display font-bold leading-tight">Nirmantra AI Advisor</p>
                <p className="text-[11px] text-[#4FD1DB] flex items-center gap-1"><Sparkles className="h-3 w-3" /> Powered by NCIS™ · Online</p>
              </div>
            </div>

            {/* messages */}
            <div ref={scrollRef} className="flex-1 overflow-y-auto p-5 space-y-4 bg-[#FBFAF9]">
              {messages.map((m, i) => (
                <div key={i} data-testid={`landing-chat-msg-${m.role}`} className={`flex gap-2.5 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
                  <div className={`h-8 w-8 shrink-0 rounded-lg flex items-center justify-center ${m.role === "user" ? "bg-slate-900" : "bg-[#0E9AA7]"}`}>
                    {m.role === "user" ? <UserIcon className="h-4 w-4 text-white" strokeWidth={1.75} /> : <Bot className="h-4 w-4 text-white" strokeWidth={1.75} />}
                  </div>
                  <div className={`max-w-[80%] px-4 py-2.5 rounded-2xl text-sm leading-relaxed ${m.role === "user" ? "bg-slate-900 text-white rounded-tr-sm" : "bg-white border border-slate-100 text-slate-700 rounded-tl-sm shadow-sm"}`}>
                    {m.content === "__typing__" ? (
                      <span className="flex gap-1 py-1">
                        <span className="h-1.5 w-1.5 rounded-full bg-slate-300 animate-bounce" style={{ animationDelay: "0ms" }} />
                        <span className="h-1.5 w-1.5 rounded-full bg-slate-300 animate-bounce" style={{ animationDelay: "120ms" }} />
                        <span className="h-1.5 w-1.5 rounded-full bg-slate-300 animate-bounce" style={{ animationDelay: "240ms" }} />
                      </span>
                    ) : m.content}
                  </div>
                </div>
              ))}
              {gated && (
                <div className="flex justify-center pt-1" data-testid="landing-chat-gate">
                  <Button onClick={startLogin} data-testid="landing-chat-login"
                    className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-10 px-5 text-sm shadow-sm transition-colors">
                    <Lock className="h-4 w-4 mr-2" strokeWidth={2} /> Sign in to continue <ArrowRight className="ml-2 h-4 w-4" strokeWidth={2} />
                  </Button>
                </div>
              )}
            </div>

            {/* input */}
            <div className="border-t border-slate-200 p-3 flex items-center gap-2 bg-white">
              <input
                data-testid="landing-chat-input"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && ask()}
                placeholder="Ask about your construction project…"
                className="flex-1 rounded-xl border border-slate-200 px-4 py-2.5 text-sm outline-none focus:border-[#0E9AA7] focus:ring-2 focus:ring-[#0E9AA7]/15 transition-colors"
              />
              <Button data-testid="landing-chat-send" onClick={() => ask()}
                className="bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-11 w-11 p-0 shrink-0 transition-colors">
                <Send className="h-4 w-4" strokeWidth={1.75} />
              </Button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
