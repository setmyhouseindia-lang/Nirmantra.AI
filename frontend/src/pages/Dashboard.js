import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "@/lib/api";
import Navbar from "@/components/Navbar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { Plus, FileStack, MapPin, Layers, IndianRupee, Loader2, Building2, ArrowRight } from "lucide-react";

const emptyForm = { name: "", city: "", plot_area: "", plot_unit: "sqft", floors: "1", budget: "", construction_type: "residential", notes: "" };

export default function Dashboard() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(emptyForm);

  const load = async () => {
    try {
      const res = await api.get("/projects");
      setProjects(res.data);
    } catch {
      toast.error("Failed to load projects");
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, []);

  const submit = async () => {
    if (!form.name || !form.city || !form.plot_area || !form.budget) {
      toast.error("Please fill all required fields");
      return;
    }
    setSaving(true);
    try {
      const payload = { ...form, plot_area: parseFloat(form.plot_area), floors: parseInt(form.floors), budget: parseFloat(form.budget) };
      const res = await api.post("/projects", payload);
      toast.success("Project created");
      setOpen(false);
      setForm(emptyForm);
      navigate(`/project/${res.data.id}`);
    } catch {
      toast.error("Failed to create project");
    } finally {
      setSaving(false);
    }
  };

  const fmt = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);

  return (
    <div className="min-h-screen bg-[#FAFAFA]">
      <Navbar />
      <main className="max-w-7xl mx-auto px-6 py-10">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-10">
          <div>
            <h1 className="font-display text-3xl lg:text-4xl tracking-tighter font-extrabold text-slate-900">Your Projects</h1>
            <p className="mt-2 text-slate-500">Manage your home construction projects and health reports.</p>
          </div>
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>
              <Button data-testid="new-project-button" className="bg-[#C25E30] hover:bg-slate-900 text-white rounded-none h-11 px-6 transition-colors">
                <Plus className="mr-2 h-4 w-4" strokeWidth={2} /> New Project
              </Button>
            </DialogTrigger>
            <DialogContent className="rounded-none max-w-lg">
              <DialogHeader>
                <DialogTitle className="font-display text-2xl tracking-tight">New Construction Project</DialogTitle>
              </DialogHeader>
              <div className="space-y-4 py-2">
                <div>
                  <Label>Project name *</Label>
                  <Input data-testid="input-name" className="rounded-none mt-1.5" placeholder="e.g. My Villa in Whitefield"
                    value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Label>City *</Label>
                    <Input data-testid="input-city" className="rounded-none mt-1.5" placeholder="Bengaluru"
                      value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} />
                  </div>
                  <div>
                    <Label>Construction type</Label>
                    <Select value={form.construction_type} onValueChange={(v) => setForm({ ...form, construction_type: v })}>
                      <SelectTrigger data-testid="select-type" className="rounded-none mt-1.5"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="residential">Residential</SelectItem>
                        <SelectItem value="villa">Villa</SelectItem>
                        <SelectItem value="duplex">Duplex</SelectItem>
                        <SelectItem value="apartment">Apartment</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <Label>Plot area *</Label>
                    <Input data-testid="input-area" type="number" className="rounded-none mt-1.5" placeholder="1200"
                      value={form.plot_area} onChange={(e) => setForm({ ...form, plot_area: e.target.value })} />
                  </div>
                  <div>
                    <Label>Unit</Label>
                    <Select value={form.plot_unit} onValueChange={(v) => setForm({ ...form, plot_unit: v })}>
                      <SelectTrigger data-testid="select-unit" className="rounded-none mt-1.5"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="sqft">sq ft</SelectItem>
                        <SelectItem value="sqyd">sq yd</SelectItem>
                        <SelectItem value="sqm">sq m</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div>
                    <Label>Floors</Label>
                    <Input data-testid="input-floors" type="number" className="rounded-none mt-1.5"
                      value={form.floors} onChange={(e) => setForm({ ...form, floors: e.target.value })} />
                  </div>
                </div>
                <div>
                  <Label>Budget (₹) *</Label>
                  <Input data-testid="input-budget" type="number" className="rounded-none mt-1.5" placeholder="4000000"
                    value={form.budget} onChange={(e) => setForm({ ...form, budget: e.target.value })} />
                </div>
                <div>
                  <Label>Notes</Label>
                  <Textarea data-testid="input-notes" className="rounded-none mt-1.5" placeholder="Any specific requirements or concerns…"
                    value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
                </div>
              </div>
              <DialogFooter>
                <Button data-testid="submit-project-button" onClick={submit} disabled={saving}
                  className="bg-[#C25E30] hover:bg-slate-900 text-white rounded-none transition-colors">
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Create Project"}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>

        {loading ? (
          <div className="flex justify-center py-24"><Loader2 className="h-7 w-7 animate-spin text-[#C25E30]" /></div>
        ) : projects.length === 0 ? (
          <div className="border border-dashed border-slate-300 bg-white p-16 text-center" data-testid="empty-state">
            <Building2 className="h-10 w-10 text-slate-300 mx-auto mb-4" strokeWidth={1.25} />
            <h3 className="font-display text-xl font-bold text-slate-900">No projects yet</h3>
            <p className="mt-2 text-slate-500">Create your first project to get your Construction Health Report.</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {projects.map((p) => (
              <button key={p.id} data-testid={`project-card-${p.id}`} onClick={() => navigate(`/project/${p.id}`)}
                className="text-left bg-white border border-slate-200/80 shadow-sm p-6 hover:-translate-y-1 hover:shadow-md hover:border-slate-300 transition-transform duration-200 group">
                <div className="flex items-start justify-between">
                  <h3 className="font-display text-xl font-bold text-slate-900 pr-4">{p.name}</h3>
                  {p.report ? (
                    <span className="shrink-0 text-xs font-bold px-2 py-1 bg-[#C25E30]/10 text-[#C25E30]">{p.report.overall_score}/100</span>
                  ) : (
                    <span className="shrink-0 text-xs px-2 py-1 bg-slate-100 text-slate-500">No report</span>
                  )}
                </div>
                <div className="mt-4 space-y-2 text-sm text-slate-600">
                  <div className="flex items-center gap-2"><MapPin className="h-4 w-4 text-slate-400" strokeWidth={1.5} /> {p.city}</div>
                  <div className="flex items-center gap-2"><Layers className="h-4 w-4 text-slate-400" strokeWidth={1.5} /> {p.plot_area} {p.plot_unit} · {p.floors} floor(s)</div>
                  <div className="flex items-center gap-2"><IndianRupee className="h-4 w-4 text-slate-400" strokeWidth={1.5} /> {fmt(p.budget)}</div>
                  <div className="flex items-center gap-2"><FileStack className="h-4 w-4 text-slate-400" strokeWidth={1.5} /> {p.doc_count} document(s)</div>
                </div>
                <div className="mt-5 flex items-center text-sm font-medium text-[#C25E30] group-hover:gap-2 transition-all">
                  Open project <ArrowRight className="ml-1 h-4 w-4" strokeWidth={2} />
                </div>
              </button>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
