import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import PublicNav from "@/components/PublicNav";
import Footer, { startLogin } from "@/components/Footer";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import papi, { formatErr } from "@/lib/partnerApi";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { ShieldCheck, Star, MapPin, Briefcase, Lock, Search, Loader2, Phone, Mail, Globe } from "lucide-react";

export default function Partners() {
  const navigate = useNavigate();
  const { user, loading: authLoading } = useAuth();
  const [partners, setPartners] = useState([]);
  const [cats, setCats] = useState([]);
  const [active, setActive] = useState("all");
  const [loading, setLoading] = useState(true);
  const [hasProject, setHasProject] = useState(false);
  const [gate, setGate] = useState(null);     // {mode:'login'|'project'}
  const [detail, setDetail] = useState(null);
  const [fetching, setFetching] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const [d, c] = await Promise.all([papi.get("/partner/public/directory"), papi.get("/partner/categories")]);
        setPartners(d.data); setCats(c.data);
      } catch {} finally { setLoading(false); }
    })();
  }, []);

  useEffect(() => {
    if (user) api.get("/projects").then((r) => setHasProject(r.data.length > 0)).catch(() => {});
  }, [user]);

  const filtered = active === "all" ? partners : partners.filter((p) => p.categories.includes(active));

  const viewDetails = async (p) => {
    if (!user) { setGate({ mode: "login" }); return; }
    if (!hasProject) { setGate({ mode: "project" }); return; }
    setFetching(true);
    try {
      const { data } = await papi.get(`/partner/public/vendor/${p.id}`);
      setDetail(data);
    } catch (e) {
      if (e.response?.status === 403) setGate({ mode: "project" });
      else toast.error(formatErr(e.response?.data?.detail));
    } finally { setFetching(false); }
  };

  return (
    <div className="min-h-screen bg-white">
      <PublicNav />
      <section className="hero-wash">
        <div className="max-w-6xl mx-auto px-6 pt-16 pb-10 lg:pt-20 text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white/70 px-4 py-1.5 mb-6 shadow-sm">
            <ShieldCheck className="h-4 w-4 text-[#0E9AA7]" strokeWidth={2} />
            <span className="text-xs font-semibold tracking-wide text-slate-600">{partners.length}+ verified professionals across India</span>
          </div>
          <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl tracking-tighter font-extrabold text-slate-900 leading-[1.05]">
            Verified Construction <span className="text-[#0E9AA7]">Partners.</span>
          </h1>
          <p className="mt-6 text-base sm:text-lg text-slate-600 max-w-2xl mx-auto">
            Contractors, architects, engineers and suppliers — background-checked and quality-scored.
            Create your project to unlock partner contact details.
          </p>
        </div>
      </section>

      <section className="max-w-6xl mx-auto px-6 py-10">
        <div className="flex gap-2 overflow-x-auto pb-3 mb-6">
          <button onClick={() => setActive("all")} data-testid="cat-filter-all" className={`shrink-0 rounded-full px-4 py-1.5 text-sm font-medium ${active === "all" ? "bg-[#0E9AA7] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>All</button>
          {cats.map((c) => (
            <button key={c.id} onClick={() => setActive(c.name)} className={`shrink-0 rounded-full px-4 py-1.5 text-sm font-medium whitespace-nowrap ${active === c.name ? "bg-[#0E9AA7] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>{c.name}</button>
          ))}
        </div>

        {loading ? <div className="flex justify-center py-20"><Loader2 className="h-7 w-7 animate-spin text-[#0E9AA7]" /></div> : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {filtered.map((p) => (
              <div key={p.id} data-testid={`partner-card-${p.id}`} className="card-premium rounded-2xl p-6 flex flex-col">
                <div className="flex items-start justify-between">
                  <div className="h-11 w-11 rounded-xl bg-[#0E9AA7]/10 flex items-center justify-center"><Briefcase className="h-5 w-5 text-[#0E9AA7]" /></div>
                  <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-600"><Star className="h-3.5 w-3.5 fill-amber-500 text-amber-500" /> {p.rating}</span>
                </div>
                <h3 className="mt-4 font-display text-lg font-bold text-slate-900">{p.company_name}</h3>
                <p className="mt-1 text-xs text-slate-500">{p.categories.join(", ")}</p>
                <div className="mt-3 space-y-1.5 text-sm text-slate-600">
                  <p className="flex items-center gap-2"><MapPin className="h-4 w-4 text-slate-400" /> {p.service_cities || "India"}</p>
                  <p className="flex items-center gap-2"><Briefcase className="h-4 w-4 text-slate-400" /> {p.experience_years || "—"} yrs · Team {p.team_size || "—"}</p>
                </div>
                <span className="mt-3 inline-flex w-fit items-center gap-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 px-2 py-0.5 text-[11px] font-semibold"><ShieldCheck className="h-3 w-3" /> Verified Partner</span>
                <Button data-testid={`view-partner-${p.id}`} onClick={() => viewDetails(p)} disabled={fetching}
                  className="mt-5 w-full bg-slate-900 hover:bg-[#0E9AA7] text-white rounded-xl transition-colors">
                  <Lock className="h-4 w-4 mr-2" /> View partner details
                </Button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Gate dialog */}
      <Dialog open={!!gate} onOpenChange={(o) => !o && setGate(null)}>
        <DialogContent className="rounded-2xl max-w-md text-center" data-testid="gate-dialog">
          <DialogHeader><DialogTitle className="font-display text-2xl text-center">Unlock partner details</DialogTitle></DialogHeader>
          <div className="py-2">
            <div className="h-14 w-14 rounded-2xl bg-[#0E9AA7]/10 flex items-center justify-center mx-auto mb-4"><Lock className="h-7 w-7 text-[#0E9AA7]" /></div>
            {gate?.mode === "login" ? (
              <>
                <p className="text-slate-600">Create your project to view verified partner contact details, portfolios and connect directly.</p>
                <Button data-testid="gate-signin" onClick={startLogin} className="mt-6 w-full bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-11">Sign in & Create Project</Button>
              </>
            ) : (
              <>
                <p className="text-slate-600">You're signed in! Create your first project to unlock partner contact details.</p>
                <Button data-testid="gate-createproject" onClick={() => navigate("/dashboard")} className="mt-6 w-full bg-[#0E9AA7] hover:bg-[#0B7E89] text-white rounded-xl h-11">Create My Project</Button>
              </>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* Detail dialog */}
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="rounded-2xl max-w-lg" data-testid="partner-detail">
          {detail && (<>
            <DialogHeader><DialogTitle className="font-display text-2xl">{detail.company_name}</DialogTitle></DialogHeader>
            <div className="space-y-3">
              <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-600"><Star className="h-3.5 w-3.5 fill-amber-500 text-amber-500" /> {detail.rating}</span>
              <p className="text-sm text-slate-600">{detail.about}</p>
              <div className="grid grid-cols-1 gap-2 text-sm">
                <p className="flex items-center gap-2 text-slate-700"><Phone className="h-4 w-4 text-[#0E9AA7]" /> {detail.mobile}</p>
                <p className="flex items-center gap-2 text-slate-700"><Mail className="h-4 w-4 text-[#0E9AA7]" /> {detail.email}</p>
                <p className="flex items-center gap-2 text-slate-700"><MapPin className="h-4 w-4 text-[#0E9AA7]" /> {detail.service_cities} · {detail.business_address}</p>
                <p className="flex items-center gap-2 text-slate-700"><Briefcase className="h-4 w-4 text-[#0E9AA7]" /> {detail.experience_years} yrs · Team {detail.team_size}</p>
                {detail.social?.website && <a href={detail.social.website} target="_blank" rel="noreferrer" className="flex items-center gap-2 text-[#0E9AA7]"><Globe className="h-4 w-4" /> Website</a>}
              </div>
              <p className="text-xs text-slate-400">{detail.categories.join(", ")}</p>
            </div>
          </>)}
        </DialogContent>
      </Dialog>

      <Footer />
    </div>
  );
}
