import { useState } from "react";
import { Link } from "react-router-dom";
import { ShieldCheck, Menu, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { startLogin } from "@/components/Footer";

export default function PublicNav() {
  const [open, setOpen] = useState(false);
  const links = [["How it works", "/#how"], ["Why BuildGuard", "/#why"], ["Testimonials", "/#testimonials"], ["FAQ", "/#faq"]];
  return (
    <header className="backdrop-blur-xl bg-white/80 border-b border-slate-200/60 z-50 sticky top-0">
      <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2" data-testid="public-logo">
          <div className="h-9 w-9 bg-[#C25E30] rounded-xl flex items-center justify-center">
            <ShieldCheck className="h-5 w-5 text-white" strokeWidth={1.75} />
          </div>
          <span className="font-display font-extrabold text-lg tracking-tight text-slate-900">BuildGuard</span>
        </Link>
        <nav className="hidden md:flex items-center gap-8">
          {links.map(([l, h]) => (
            <a key={l} href={h} className="text-sm font-medium text-slate-600 hover:text-[#C25E30] transition-colors">{l}</a>
          ))}
        </nav>
        <div className="hidden md:flex items-center gap-3">
          <Button variant="ghost" onClick={startLogin} data-testid="nav-signin-button" className="text-slate-700 hover:text-[#C25E30] rounded-xl">Sign in</Button>
          <Button onClick={startLogin} data-testid="nav-cta-button" className="bg-[#C25E30] hover:bg-[#a94e26] text-white rounded-xl transition-colors">Get Report</Button>
        </div>
        <button className="md:hidden text-slate-700" onClick={() => setOpen(!open)} data-testid="mobile-menu-toggle">
          {open ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
        </button>
      </div>
      {open && (
        <div className="md:hidden border-t border-slate-200 bg-white px-6 py-4 space-y-3">
          {links.map(([l, h]) => (
            <a key={l} href={h} onClick={() => setOpen(false)} className="block text-sm font-medium text-slate-600">{l}</a>
          ))}
          <Button onClick={startLogin} className="w-full bg-[#C25E30] hover:bg-[#a94e26] text-white rounded-xl">Get My Report</Button>
        </div>
      )}
    </header>
  );
}
