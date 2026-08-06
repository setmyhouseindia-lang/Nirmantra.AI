import { useEffect, useState, useMemo } from "react";
import PublicNav from "@/components/PublicNav";
import Footer from "@/components/Footer";
import papi from "@/lib/partnerApi";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Loader2, Calculator, TrendingUp, Layers } from "lucide-react";

const inr = (n) => `₹${Math.round(n || 0).toLocaleString("en-IN")}`;
const AUTHORITIES = ["DDA", "MCD", "Noida Authority", "Greater Noida Authority", "YEIDA", "Ghaziabad Development Authority", "HUDA", "Private Freehold", "Other"];
const PLOT_TYPES = ["Freehold", "Authority Plot", "Society Plot", "Government Approved"];
const CONSTR_TYPES = { Residential: ["Independent House", "Villa", "Duplex", "Farm House", "Builder Floor", "MRU", "PG", "Row House"], Commercial: ["Office", "Retail Shop", "Hall", "Showroom", "Hospital", "School", "Warehouse", "Factory", "Hotel", "Restaurant", "Guest House", "Mixed Use"], Industrial: ["Factory", "Warehouse"], Institutional: ["School", "Hospital"] };
const SCOPES = ["Structure Only", "Grey Structure", "Move In", "Basic Interior", "Premium Interior", "Luxury Interior", "Ultra Luxury"];

export default function EstimateStudio() {
  const [config, setConfig] = useState(null);
  const [f, setF] = useState({
    project_name: "", location: "", state: "", city: "", authority: "DDA", plot_type: "Freehold",
    plot_area: 1800, ground_coverage: 60, floors: 2, area_per_floor: 1080, mumty_area: 100,
    basement: "NO", basement_area: 0, constr_type: "Residential", sub_type: "Independent House",
    scope: "Move In", base_rate_id: "standard", foundation_depth: 6, plinth_ft: 1.5,
  });
  const [sel, setSel] = useState({}); // packageId -> upgrade index
  const [ai, setAi] = useState({ text: "", loading: false });

  useEffect(() => {
    papi.get("/estimate/config").then((r) => {
      setConfig(r.data);
      setF((s) => ({ ...s, base_rate_id: r.data.base_rates[0]?.id || "" }));
      const init = {}; r.data.packages.forEach((p) => { init[p.id] = 0; }); setSel(init);
    });
  }, []);

  const calc = useMemo(() => {
    if (!config) return null;
    const rate = config.base_rates.find((r) => r.id === f.base_rate_id) || config.base_rates[0];
    const bua = Number(f.area_per_floor) * Number(f.floors) + Number(f.mumty_area || 0);
    const gca = Number(f.plot_area) * Number(f.ground_coverage) / 100;
    const baseTotal = (rate?.rate || 0) * bua;
    const pkgs = config.packages.map((p) => {
      const idx = sel[p.id] ?? 0;
      const up = p.upgrades[idx] || p.upgrades[0];
      const baseCost = baseTotal * p.pct / 100;
      const current = baseCost * (up?.multiplier || 1);
      return { id: p.id, name: p.name, baseCost, current, additional: current - baseCost, upgrade: up?.label };
    });
    const upgradeTotal = pkgs.reduce((a, p) => a + p.additional, 0);
    const fd = config.foundation, pl = config.plinth;
    const foundationAdj = Math.max(0, Number(f.foundation_depth) - fd.default_depth_ft) * fd.extra_rate_per_ft_per_sqft * gca;
    const plinthAdj = Math.max(0, Number(f.plinth_ft) - pl.default_ft) * pl.extra_rate_per_ft_per_sqft * gca;
    const basementCost = f.basement === "YES" ? Number(f.basement_area || 0) * config.basement.rate_per_sqft : 0;
    const total = baseTotal + upgradeTotal + foundationAdj + plinthAdj + basementCost;
    return { rate, bua, gca, baseTotal, pkgs, upgradeTotal, foundationAdj, plinthAdj, basementCost, total, fd, pl };
  }, [config, f, sel]);

  const options = useMemo(() => {
    if (!config || !calc) return null;
    const adj = calc.foundationAdj + calc.plinthAdj + calc.basementCost;
    const build = (pick) => calc.baseTotal + config.packages.reduce((a, p) => {
      const base = calc.baseTotal * p.pct / 100;
      const mults = p.upgrades.map((u) => u.multiplier);
      const idx = sel[p.id] ?? 0;
      const m = pick === "smart" ? Math.min(...mults) : pick === "premium" ? Math.max(...mults) : (p.upgrades[idx]?.multiplier ?? 1);
      return a + base * (m - 1);
    }, 0) + adj;
    return { smart: build("smart"), recommended: build("rec"), premium: build("premium") };
  }, [config, calc, sel]);

  useEffect(() => {
    if (!calc) return;
    const selections = calc.pkgs.map((p) => ({ package: p.name, brand: p.upgrade, base: p.baseCost, current: p.current }));
    const t = setTimeout(async () => {
      setAi((s) => ({ ...s, loading: true }));
      try { const { data } = await papi.post("/estimate/explain", { selections, total: calc.total, base_total: calc.baseTotal }); setAi({ text: data.text, loading: false }); }
      catch { setAi({ text: "", loading: false }); }
    }, 800);
    return () => clearTimeout(t);
  }, [calc]);

  if (!config || !calc) return <div className="min-h-screen bg-[#FBFAF9] flex items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-[#0E9AA7]" /></div>;

  return (
    <div className="min-h-screen bg-[#FBFAF9]">
      <PublicNav />
      <div className="max-w-7xl mx-auto px-6 py-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="h-11 w-11 rounded-xl bg-[#0E9AA7] flex items-center justify-center"><Calculator className="h-6 w-6 text-white" /></div>
          <div><h1 className="font-display text-3xl font-extrabold text-slate-900">NCIS Estimate Studio</h1>
            <p className="text-slate-500 text-sm">Professional work-package cost engine — every package updates independently.</p></div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* LEFT: inputs */}
          <div className="lg:col-span-2 space-y-6">
            <Card title="Project Information">
              <Grid>
                <FF label="Project Name"><Input data-testid="es-name" className="rounded-xl" value={f.project_name} onChange={(e) => setF({ ...f, project_name: e.target.value })} /></FF>
                <FF label="City"><Input className="rounded-xl" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} /></FF>
                <FF label="State"><Input className="rounded-xl" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} /></FF>
                <FF label="Authority"><Sel v={f.authority} set={(v) => setF({ ...f, authority: v })} opts={AUTHORITIES} /></FF>
                <FF label="Plot Type"><Sel v={f.plot_type} set={(v) => setF({ ...f, plot_type: v })} opts={PLOT_TYPES} /></FF>
                <FF label="Construction Type"><Sel v={f.constr_type} set={(v) => setF({ ...f, constr_type: v, sub_type: (CONSTR_TYPES[v] || [])[0] })} opts={Object.keys(CONSTR_TYPES)} /></FF>
                <FF label="Sub Type"><Sel v={f.sub_type} set={(v) => setF({ ...f, sub_type: v })} opts={CONSTR_TYPES[f.constr_type] || []} /></FF>
                <FF label="Construction Scope"><Sel v={f.scope} set={(v) => setF({ ...f, scope: v })} opts={SCOPES} /></FF>
              </Grid>
              <Grid>
                <FF label="Plot Area (sqft)"><Num v={f.plot_area} set={(v) => setF({ ...f, plot_area: v })} tid="es-plot" /></FF>
                <FF label="Ground Coverage %"><Num v={f.ground_coverage} set={(v) => setF({ ...f, ground_coverage: v })} /></FF>
                <FF label="No. of Floors"><Num v={f.floors} set={(v) => setF({ ...f, floors: v })} tid="es-floors" /></FF>
                <FF label="Area per Floor (sqft)"><Num v={f.area_per_floor} set={(v) => setF({ ...f, area_per_floor: v })} /></FF>
                <FF label="Mumty Area (sqft)"><Num v={f.mumty_area} set={(v) => setF({ ...f, mumty_area: v })} /></FF>
                <FF label="Basement"><Sel v={f.basement} set={(v) => setF({ ...f, basement: v })} opts={["NO", "YES"]} /></FF>
                {f.basement === "YES" && <FF label="Basement Area (sqft)"><Num v={f.basement_area} set={(v) => setF({ ...f, basement_area: v })} tid="es-basement-area" /></FF>}
              </Grid>
              <div className="text-sm text-slate-600 bg-slate-50 rounded-xl p-3 mt-1">
                Built-up Area: <b>{Math.round(calc.bua).toLocaleString("en-IN")} sqft</b> · Ground Coverage Area: <b>{Math.round(calc.gca).toLocaleString("en-IN")} sqft</b>
              </div>
            </Card>

            <Card title="Base Construction Rate">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                {config.base_rates.map((r) => (
                  <button key={r.id} data-testid={`es-rate-${r.id}`} onClick={() => setF({ ...f, base_rate_id: r.id })}
                    className={`rounded-xl border p-4 text-left transition-colors ${f.base_rate_id === r.id ? "border-[#0E9AA7] bg-[#0E9AA7]/5" : "border-slate-200 hover:border-[#0E9AA7]"}`}>
                    <p className="font-semibold text-slate-800">{r.name}</p><p className="text-sm text-[#0E9AA7] font-bold">{inr(r.rate)}/sqft</p>
                  </button>
                ))}
              </div>
            </Card>

            <Card title="Foundation, Plinth & Basement">
              <p className="text-xs text-slate-500 mb-3">Assumptions — Foundation depth {calc.fd.default_depth_ft} ft, Plinth {calc.pl.default_ft} ft. Every extra foot adds ₹{calc.fd.extra_rate_per_ft_per_sqft}/sqft of ground coverage.</p>
              <Grid>
                <FF label="Foundation Depth (ft)"><Num v={f.foundation_depth} set={(v) => setF({ ...f, foundation_depth: v })} tid="es-foundation" /></FF>
                <FF label="Plinth Height (ft)"><Num v={f.plinth_ft} set={(v) => setF({ ...f, plinth_ft: v })} /></FF>
              </Grid>
              {calc.foundationAdj > 0 && <p className="text-xs text-slate-600 mt-2">Foundation: {Math.round(calc.gca)} × {calc.fd.extra_rate_per_ft_per_sqft} × {Number(f.foundation_depth) - calc.fd.default_depth_ft} ft = <b>{inr(calc.foundationAdj)}</b></p>}
              {calc.plinthAdj > 0 && <p className="text-xs text-slate-600">Plinth: {Math.round(calc.gca)} × {calc.pl.extra_rate_per_ft_per_sqft} × {(Number(f.plinth_ft) - calc.pl.default_ft).toFixed(1)} ft = <b>{inr(calc.plinthAdj)}</b></p>}
            </Card>

            <Card title="Work Packages">
              <p className="text-xs text-slate-500 mb-3">Upgrade any package independently — only that package recalculates.</p>
              <div className="divide-y divide-slate-100">
                {calc.pkgs.map((p, i) => (
                  <div key={p.id} data-testid={`es-pkg-${i}`} className="flex items-center justify-between gap-3 py-3">
                    <div className="min-w-0"><p className="font-medium text-slate-800 text-sm">{p.name}</p>
                      <p className="text-xs text-slate-400">{inr(p.current)}{p.additional > 0 && <span className="text-[#EBA05B]"> (+{inr(p.additional)})</span>}</p></div>
                    <select data-testid={`es-pkg-sel-${i}`} value={sel[p.id] ?? 0} onChange={(e) => setSel({ ...sel, [p.id]: Number(e.target.value) })}
                      className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm shrink-0">
                      {config.packages[i].upgrades.map((u, ui) => <option key={ui} value={ui}>{u.label}</option>)}
                    </select>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          {/* RIGHT: live panel */}
          <div className="lg:col-span-1">
            <div className="sticky top-20 space-y-4">
              <div className="rounded-2xl bg-slate-900 text-white p-6" data-testid="es-live-panel">
                <p className="text-xs uppercase tracking-wide text-white/60">Total Project Cost</p>
                <p className="font-display text-4xl font-extrabold mt-1" data-testid="es-total">{inr(calc.total)}</p>
                <p className="text-sm text-white/70 mt-1">Current rate: {inr(calc.rate?.rate)}/sqft · {calc.rate?.name}</p>
                <div className="mt-5 space-y-2 text-sm">
                  <Row k="Base Construction" v={inr(calc.baseTotal)} />
                  <Row k="Upgrade Cost" v={`+${inr(calc.upgradeTotal)}`} accent />
                  <Row k="Foundation Adjustment" v={`+${inr(calc.foundationAdj)}`} />
                  <Row k="Plinth Adjustment" v={`+${inr(calc.plinthAdj)}`} />
                  <Row k="Basement Cost" v={`+${inr(calc.basementCost)}`} />
                </div>
              </div>
              <div className="card-premium rounded-2xl p-5">
                <p className="font-display font-bold text-slate-900 flex items-center gap-2 mb-3"><Layers className="h-4 w-4 text-[#0E9AA7]" /> Package-wise Cost</p>
                <div className="space-y-1.5 max-h-[320px] overflow-y-auto">
                  {calc.pkgs.map((p) => (
                    <div key={p.id} className="flex items-center justify-between text-sm">
                      <span className="text-slate-600">{p.name}</span>
                      <span className="font-semibold text-slate-800">{inr(p.current)}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
}

const Card = ({ title, children }) => (<div className="card-premium rounded-2xl p-6"><h3 className="font-display text-lg font-bold text-slate-900 mb-4">{title}</h3><div className="space-y-4">{children}</div></div>);
const Grid = ({ children }) => <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">{children}</div>;
const FF = ({ label, children }) => <div><Label className="text-xs text-slate-500">{label}</Label><div className="mt-1.5">{children}</div></div>;
const Num = ({ v, set, tid }) => <Input data-testid={tid} type="number" className="rounded-xl" value={v} onChange={(e) => set(e.target.value)} />;
const Sel = ({ v, set, opts }) => (<Select value={v} onValueChange={set}><SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger><SelectContent>{opts.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}</SelectContent></Select>);
const Row = ({ k, v, accent }) => (<div className="flex items-center justify-between"><span className="text-white/70">{k}</span><span className={accent ? "text-[#EBA05B] font-semibold" : "font-medium"}>{v}</span></div>);
