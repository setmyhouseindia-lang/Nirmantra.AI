import { useEffect, useState, useRef } from "react";
import { useParams, useNavigate } from "react-router-dom";
import api, { API } from "@/lib/api";
import Navbar from "@/components/Navbar";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Progress } from "@/components/ui/progress";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";
import { toast } from "sonner";
import { format } from "date-fns";
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";
import {
  Loader2, Sparkles, TrendingDown, AlertTriangle, ListChecks, Upload, FileText, Image as ImageIcon,
  Trash2, Send, CalendarIcon, ArrowLeft, IndianRupee, Bot, User as UserIcon, FileSpreadsheet
} from "lucide-react";

const COLORS = ["#C25E30", "#0F172A", "#475569", "#94A3B8", "#CBD5E1", "#E2A78C", "#7C3F22"];
const fmt = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n || 0);
const sevColor = { high: "bg-red-50 text-red-700 border-red-200", medium: "bg-amber-50 text-amber-700 border-amber-200", low: "bg-slate-50 text-slate-600 border-slate-200" };

export default function ProjectDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [project, setProject] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);

  const loadProject = async () => {
    try {
      const res = await api.get(`/projects/${id}`);
      setProject(res.data);
    } catch {
      toast.error("Project not found");
      navigate("/dashboard");
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { loadProject(); }, [id]);

  const generateReport = async () => {
    setGenerating(true);
    try {
      const res = await api.post(`/projects/${id}/generate-report`);
      setProject((p) => ({ ...p, report: res.data }));
      toast.success("Construction Health Report ready");
    } catch {
      toast.error("Failed to generate report. Try again.");
    } finally {
      setGenerating(false);
    }
  };

  if (loading) return <div className="min-h-screen bg-[#FAFAFA]"><Navbar /><div className="flex justify-center py-24"><Loader2 className="h-7 w-7 animate-spin text-[#C25E30]" /></div></div>;

  const report = project.report;

  return (
    <div className="min-h-screen bg-[#FAFAFA]">
      <Navbar />
      <main className="max-w-7xl mx-auto px-6 py-8">
        <button onClick={() => navigate("/dashboard")} data-testid="back-button"
          className="flex items-center gap-1.5 text-sm text-slate-500 hover:text-[#C25E30] transition-colors mb-5">
          <ArrowLeft className="h-4 w-4" strokeWidth={1.75} /> Back to projects
        </button>
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
          <div>
            <h1 className="font-display text-3xl lg:text-4xl tracking-tighter font-extrabold text-slate-900">{project.name}</h1>
            <p className="mt-2 text-slate-500">{project.city} · {project.plot_area} {project.plot_unit} · {project.floors} floor(s) · Budget {fmt(project.budget)}</p>
          </div>
        </div>

        <Tabs defaultValue="report">
          <TabsList className="rounded-none bg-white border border-slate-200 p-0 h-auto">
            {[["report", "Health Report"], ["documents", "Documents"], ["chat", "AI Advisor"], ["consult", "Consultation"]].map(([v, l]) => (
              <TabsTrigger key={v} value={v} data-testid={`tab-${v}`}
                className="rounded-none data-[state=active]:bg-[#C25E30] data-[state=active]:text-white px-5 py-2.5 text-sm">
                {l}
              </TabsTrigger>
            ))}
          </TabsList>

          {/* REPORT */}
          <TabsContent value="report" className="mt-6">
            {!report ? (
              <div className="border border-dashed border-slate-300 bg-white p-16 text-center" data-testid="no-report">
                <Sparkles className="h-10 w-10 text-[#C25E30] mx-auto mb-4" strokeWidth={1.25} />
                <h3 className="font-display text-xl font-bold text-slate-900">Generate your Construction Health Report</h3>
                <p className="mt-2 text-slate-500 max-w-md mx-auto">Our AI will analyze your project details and uploaded documents to score your build, estimate cost, and flag risks.</p>
                <Button data-testid="generate-report-button" onClick={generateReport} disabled={generating}
                  className="mt-6 bg-[#C25E30] hover:bg-slate-900 text-white rounded-none h-11 px-6 transition-colors">
                  {generating ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Analyzing…</> : <><Sparkles className="mr-2 h-4 w-4" /> Generate Report</>}
                </Button>
              </div>
            ) : (
              <ReportView report={report} onRegenerate={generateReport} generating={generating} />
            )}
          </TabsContent>

          <TabsContent value="documents" className="mt-6"><DocumentsTab projectId={id} /></TabsContent>
          <TabsContent value="chat" className="mt-6"><ChatTab projectId={id} /></TabsContent>
          <TabsContent value="consult" className="mt-6"><ConsultTab projectId={id} /></TabsContent>
        </Tabs>
      </main>
    </div>
  );
}

function ReportView({ report, onRegenerate, generating }) {
  const scoreColor = report.overall_score >= 80 ? "#16a34a" : report.overall_score >= 60 ? "#C25E30" : "#dc2626";
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* Score - top left North Star */}
      <div className="lg:col-span-4 bg-white border border-slate-200/80 shadow-sm p-8 flex flex-col" data-testid="report-score">
        <p className="text-xs uppercase tracking-wide text-slate-500">Overall Health Score</p>
        <div className="flex items-end gap-2 mt-3">
          <span className="font-display text-6xl font-extrabold tracking-tighter" style={{ color: scoreColor }}>{report.overall_score}</span>
          <span className="text-2xl text-slate-300 font-display font-bold mb-1">/100</span>
        </div>
        <span className="mt-2 inline-block w-fit text-sm font-semibold px-3 py-1 border" style={{ color: scoreColor, borderColor: scoreColor + "55" }}>{report.score_label}</span>
        <Progress value={report.overall_score} className="mt-4 h-2" />
        <p className="mt-5 text-sm leading-relaxed text-slate-600">{report.summary}</p>
        <Button data-testid="regenerate-report-button" onClick={onRegenerate} disabled={generating} variant="outline"
          className="mt-auto rounded-none border-slate-300 hover:border-[#C25E30] hover:text-[#C25E30]">
          {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <><Sparkles className="mr-2 h-4 w-4" /> Regenerate</>}
        </Button>
      </div>

      {/* Cost */}
      <div className="lg:col-span-4 bg-white border border-slate-200/80 shadow-sm p-8">
        <p className="text-xs uppercase tracking-wide text-slate-500 flex items-center gap-1.5"><IndianRupee className="h-3.5 w-3.5" /> Estimated Construction Cost</p>
        <p className="font-display text-4xl font-extrabold tracking-tighter text-slate-900 mt-3">{fmt(report.estimated_cost?.total_inr)}</p>
        <p className="text-sm text-slate-500 mt-1">≈ {fmt(report.estimated_cost?.per_sqft_inr)} / sq ft</p>
        <p className="text-xs text-slate-400 mt-3 leading-relaxed">{report.estimated_cost?.basis}</p>
      </div>

      {/* Breakdown pie */}
      <div className="lg:col-span-4 bg-white border border-slate-200/80 shadow-sm p-8">
        <p className="text-xs uppercase tracking-wide text-slate-500 mb-2">Cost Breakdown</p>
        <div className="h-[180px]">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie data={report.cost_breakdown || []} dataKey="amount_inr" nameKey="category" innerRadius={45} outerRadius={75} paddingAngle={2}>
                {(report.cost_breakdown || []).map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Pie>
              <Tooltip formatter={(v) => fmt(v)} />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-2 space-y-1">
          {(report.cost_breakdown || []).map((c, i) => (
            <div key={i} className="flex items-center justify-between text-xs">
              <span className="flex items-center gap-1.5 text-slate-600"><span className="h-2 w-2" style={{ background: COLORS[i % COLORS.length] }} />{c.category}</span>
              <span className="text-slate-400">{c.percent}%</span>
            </div>
          ))}
        </div>
      </div>

      {/* Optimizations */}
      <div className="lg:col-span-6 bg-white border border-slate-200/80 shadow-sm p-8" data-testid="report-optimizations">
        <h3 className="font-display text-lg font-bold text-slate-900 flex items-center gap-2"><TrendingDown className="h-5 w-5 text-[#C25E30]" strokeWidth={1.75} /> Optimization Opportunities</h3>
        <div className="mt-4 space-y-4">
          {(report.optimizations || []).map((o, i) => (
            <div key={i} className="border-l-2 border-[#C25E30] pl-4">
              <div className="flex items-center justify-between gap-3">
                <p className="font-semibold text-slate-800 text-sm">{o.title}</p>
                {o.potential_saving_inr > 0 && <span className="text-xs font-bold text-[#C25E30] whitespace-nowrap">Save {fmt(o.potential_saving_inr)}</span>}
              </div>
              <p className="text-sm text-slate-600 mt-1 leading-relaxed">{o.detail}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Risks */}
      <div className="lg:col-span-6 bg-white border border-slate-200/80 shadow-sm p-8" data-testid="report-risks">
        <h3 className="font-display text-lg font-bold text-slate-900 flex items-center gap-2"><AlertTriangle className="h-5 w-5 text-amber-600" strokeWidth={1.75} /> Identified Risks</h3>
        <div className="mt-4 space-y-3">
          {(report.risks || []).map((r, i) => (
            <div key={i} className="flex items-start gap-3">
              <span className={`text-[10px] uppercase font-bold px-2 py-0.5 border ${sevColor[r.severity] || sevColor.low}`}>{r.severity}</span>
              <div>
                <p className="font-semibold text-slate-800 text-sm">{r.title}</p>
                <p className="text-sm text-slate-600 leading-relaxed">{r.detail}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Next steps */}
      <div className="lg:col-span-12 bg-slate-900 text-white p-8" data-testid="report-next-steps">
        <h3 className="font-display text-lg font-bold flex items-center gap-2"><ListChecks className="h-5 w-5 text-[#E2A78C]" strokeWidth={1.75} /> Recommended Next Steps</h3>
        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-3">
          {(report.next_steps || []).map((s, i) => (
            <div key={i} className="flex items-start gap-3">
              <span className="font-display font-bold text-[#E2A78C] shrink-0">{String(i + 1).padStart(2, "0")}</span>
              <p className="text-sm text-white/85 leading-relaxed">{s}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function DocumentsTab({ projectId }) {
  const [docs, setDocs] = useState([]);
  const [category, setCategory] = useState("floor_plan");
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef();

  const load = async () => {
    const res = await api.get(`/projects/${projectId}/documents`);
    setDocs(res.data);
  };
  useEffect(() => { load(); }, [projectId]);

  const onUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("category", category);
      await api.post(`/projects/${projectId}/documents`, fd, { headers: { "Content-Type": "multipart/form-data" } });
      toast.success("Document uploaded");
      load();
    } catch {
      toast.error("Upload failed");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const del = async (docId) => {
    await api.delete(`/documents/${docId}`);
    toast.success("Document removed");
    load();
  };

  const iconFor = (ct) => ct?.includes("image") ? ImageIcon : ct?.includes("sheet") || ct?.includes("csv") || ct?.includes("excel") ? FileSpreadsheet : FileText;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="lg:col-span-1 bg-white border border-slate-200/80 shadow-sm p-6 h-fit">
        <h3 className="font-display text-lg font-bold text-slate-900">Upload Document</h3>
        <p className="text-sm text-slate-500 mt-1">PDF, images, Excel or CSV.</p>
        <Label className="mt-4 block">Category</Label>
        <Select value={category} onValueChange={setCategory}>
          <SelectTrigger data-testid="doc-category-select" className="rounded-none mt-1.5"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="floor_plan">Floor Plan</SelectItem>
            <SelectItem value="boq">BOQ</SelectItem>
            <SelectItem value="quotation">Quotation</SelectItem>
            <SelectItem value="soil_report">Soil Report</SelectItem>
            <SelectItem value="image">Site Image</SelectItem>
            <SelectItem value="other">Other</SelectItem>
          </SelectContent>
        </Select>
        <input ref={fileRef} type="file" data-testid="file-input" onChange={onUpload}
          accept=".pdf,.png,.jpg,.jpeg,.webp,.csv,.xlsx,.xls,.txt" className="hidden" />
        <Button data-testid="upload-button" onClick={() => fileRef.current?.click()} disabled={uploading}
          className="mt-4 w-full bg-[#C25E30] hover:bg-slate-900 text-white rounded-none transition-colors">
          {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <><Upload className="mr-2 h-4 w-4" /> Choose file</>}
        </Button>
      </div>

      <div className="lg:col-span-2">
        {docs.length === 0 ? (
          <div className="border border-dashed border-slate-300 bg-white p-16 text-center h-full flex flex-col items-center justify-center" data-testid="docs-empty">
            <FileText className="h-10 w-10 text-slate-300 mb-3" strokeWidth={1.25} />
            <p className="text-slate-500">No documents uploaded yet.</p>
          </div>
        ) : (
          <div className="bg-white border border-slate-200/80 shadow-sm divide-y divide-slate-100">
            {docs.map((d) => {
              const Icon = iconFor(d.content_type);
              return (
                <div key={d.id} data-testid={`doc-row-${d.id}`} className="flex items-center justify-between gap-4 p-4 hover:bg-slate-50 transition-colors">
                  <div className="flex items-center gap-3 min-w-0">
                    <Icon className="h-5 w-5 text-[#C25E30] shrink-0" strokeWidth={1.5} />
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-slate-800 truncate">{d.original_filename}</p>
                      <p className="text-xs text-slate-400 uppercase tracking-wide">{d.category.replace("_", " ")}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <a href={`${API}/documents/${d.id}/download`} target="_blank" rel="noreferrer"
                      className="text-xs text-slate-500 hover:text-[#C25E30] px-3 transition-colors">View</a>
                    <Button variant="ghost" size="sm" data-testid={`delete-doc-${d.id}`} onClick={() => del(d.id)} className="text-slate-400 hover:text-red-600">
                      <Trash2 className="h-4 w-4" strokeWidth={1.5} />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function ChatTab({ projectId }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const scrollRef = useRef();

  useEffect(() => {
    api.get(`/projects/${projectId}/chat`).then((res) => setMessages(res.data));
  }, [projectId]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  const send = async () => {
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "" }]);
    setStreaming(true);
    try {
      const resp = await fetch(`${API}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ project_id: projectId, message: text }),
      });
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop();
        for (const part of parts) {
          if (!part.startsWith("data:")) continue;
          const data = JSON.parse(part.slice(5).trim());
          if (data.delta) {
            setMessages((m) => {
              const copy = [...m];
              copy[copy.length - 1] = { ...copy[copy.length - 1], content: copy[copy.length - 1].content + data.delta };
              return copy;
            });
          }
        }
      }
    } catch {
      toast.error("Chat failed");
    } finally {
      setStreaming(false);
    }
  };

  return (
    <div className="bg-white border border-slate-200/80 shadow-sm flex flex-col h-[560px]">
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-6 space-y-5">
        {messages.length === 0 && (
          <div className="text-center py-16">
            <Bot className="h-10 w-10 text-[#C25E30] mx-auto mb-3" strokeWidth={1.25} />
            <p className="font-display font-bold text-slate-900">Ask BuildGuard's AI Advisor</p>
            <p className="text-sm text-slate-500 mt-1">e.g. "How can I reduce my foundation cost?"</p>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} data-testid={`chat-msg-${m.role}`} className={`flex gap-3 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
            <div className={`h-8 w-8 shrink-0 flex items-center justify-center ${m.role === "user" ? "bg-slate-900" : "bg-[#C25E30]"}`}>
              {m.role === "user" ? <UserIcon className="h-4 w-4 text-white" strokeWidth={1.75} /> : <Bot className="h-4 w-4 text-white" strokeWidth={1.75} />}
            </div>
            <div className={`max-w-[75%] px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${m.role === "user" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-800"}`}>
              {m.content || <Loader2 className="h-4 w-4 animate-spin" />}
            </div>
          </div>
        ))}
      </div>
      <div className="border-t border-slate-200 p-4 flex gap-3">
        <Input data-testid="chat-input" value={input} onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()} placeholder="Type your question…" className="rounded-none" />
        <Button data-testid="chat-send-button" onClick={send} disabled={streaming}
          className="bg-[#C25E30] hover:bg-slate-900 text-white rounded-none transition-colors">
          <Send className="h-4 w-4" strokeWidth={1.75} />
        </Button>
      </div>
    </div>
  );
}

function ConsultTab({ projectId }) {
  const [mode, setMode] = useState("online");
  const [date, setDate] = useState();
  const [phone, setPhone] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async () => {
    if (!date || !phone) { toast.error("Please select a date and enter your phone"); return; }
    setSaving(true);
    try {
      await api.post("/consultations", {
        project_id: projectId, mode, preferred_date: format(date, "yyyy-MM-dd"), phone, message,
      });
      setDone(true);
      toast.success("Consultation requested! We'll reach out soon.");
    } catch {
      toast.error("Failed to book. Try again.");
    } finally {
      setSaving(false);
    }
  };

  if (done) return (
    <div className="border border-slate-200 bg-white p-16 text-center" data-testid="consult-success">
      <CalendarIcon className="h-10 w-10 text-[#C25E30] mx-auto mb-4" strokeWidth={1.25} />
      <h3 className="font-display text-xl font-bold text-slate-900">Request received</h3>
      <p className="mt-2 text-slate-500">Our expert will contact you on {phone} to confirm your {mode} consultation.</p>
      <Button variant="outline" className="mt-6 rounded-none" onClick={() => setDone(false)} data-testid="book-another-button">Book another</Button>
    </div>
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="relative border border-slate-200 overflow-hidden min-h-[300px] hidden lg:block">
        <img src="https://images.unsplash.com/photo-1721815693498-cc28507c0ba2?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwxfHxwcmVtaXVtJTIwbW9kZXJuJTIwaG91c2UlMjBleHRlcmlvcnxlbnwwfHx8fDE3ODU3MzgyMjR8MA&ixlib=rb-4.1.0&q=85"
          alt="Consultation" className="w-full h-full object-cover" />
        <div className="absolute inset-0 bg-slate-900/45" />
        <div className="absolute bottom-0 p-8">
          <h3 className="font-display text-2xl font-extrabold text-white tracking-tight">Talk to a real expert.</h3>
          <p className="text-white/85 mt-2 text-sm leading-relaxed max-w-sm">Book an online call or an on-site visit to review your report and construction plan.</p>
        </div>
      </div>
      <div className="bg-white border border-slate-200/80 shadow-sm p-8">
        <h3 className="font-display text-xl font-bold text-slate-900">Book a Consultation</h3>
        <div className="mt-6 space-y-5">
          <div>
            <Label>Consultation mode</Label>
            <Select value={mode} onValueChange={setMode}>
              <SelectTrigger data-testid="consult-mode-select" className="rounded-none mt-1.5"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="online">Online (Video call)</SelectItem>
                <SelectItem value="site">On-site visit</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label>Preferred date</Label>
            <Popover>
              <PopoverTrigger asChild>
                <Button data-testid="consult-date-button" variant="outline" className="w-full justify-start rounded-none mt-1.5 font-normal">
                  <CalendarIcon className="mr-2 h-4 w-4" strokeWidth={1.5} />
                  {date ? format(date, "PPP") : <span className="text-slate-400">Pick a date</span>}
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-auto p-0 rounded-none" align="start">
                <Calendar mode="single" selected={date} onSelect={setDate} disabled={(d) => d < new Date(new Date().setHours(0, 0, 0, 0))} />
              </PopoverContent>
            </Popover>
          </div>
          <div>
            <Label>Phone number</Label>
            <Input data-testid="consult-phone" className="rounded-none mt-1.5" placeholder="+91 98765 43210" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </div>
          <div>
            <Label>Message (optional)</Label>
            <Textarea data-testid="consult-message" className="rounded-none mt-1.5" placeholder="What would you like to discuss?" value={message} onChange={(e) => setMessage(e.target.value)} />
          </div>
          <Button data-testid="consult-submit-button" onClick={submit} disabled={saving}
            className="w-full bg-[#C25E30] hover:bg-slate-900 text-white rounded-none h-11 transition-colors">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Request Consultation"}
          </Button>
        </div>
      </div>
    </div>
  );
}
