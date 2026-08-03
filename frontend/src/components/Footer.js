import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";

// REMINDER: DO NOT HARDCODE THE URL, OR ADD ANY FALLBACKS OR REDIRECT URLS, THIS BREAKS THE AUTH
export const startLogin = () => {
  const redirectUrl = window.location.origin + "/dashboard";
  window.location.href = `https://auth.emergentagent.com/?redirect=${encodeURIComponent(redirectUrl)}`;
};

export default function Footer() {
  const cols = [
    { title: "Product", links: [["How it works", "/#how"], ["Why BuildGuard", "/#why"], ["FAQ", "/#faq"]] },
    { title: "Company", links: [["About Us", "/about"], ["Contact", "/contact"], ["Book Consultation", "/#cta"]] },
    { title: "Legal", links: [["Privacy Policy", "/privacy"], ["Terms & Conditions", "/terms"]] },
  ];
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="max-w-7xl mx-auto px-6 py-14 grid grid-cols-2 md:grid-cols-5 gap-10">
        <div className="col-span-2">
          <div className="flex items-center gap-2">
            <div className="h-9 w-9 bg-[#C25E30] rounded-xl flex items-center justify-center">
              <ShieldCheck className="h-5 w-5 text-white" strokeWidth={1.75} />
            </div>
            <span className="font-display font-extrabold text-lg tracking-tight text-slate-900">BuildGuard</span>
          </div>
          <p className="mt-4 text-sm text-slate-500 leading-relaxed max-w-xs">
            India's AI-Powered Construction Advisor for independent homeowners. Protect every rupee of your dream home.
          </p>
        </div>
        {cols.map((c) => (
          <div key={c.title}>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{c.title}</p>
            <ul className="mt-4 space-y-3">
              {c.links.map(([label, href]) => (
                <li key={label}>
                  {href.startsWith("/#") ? (
                    <a href={href} className="text-sm text-slate-600 hover:text-[#C25E30] transition-colors">{label}</a>
                  ) : (
                    <Link to={href} className="text-sm text-slate-600 hover:text-[#C25E30] transition-colors">{label}</Link>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-slate-100">
        <div className="max-w-7xl mx-auto px-6 py-6 flex flex-col sm:flex-row items-center justify-between gap-3">
          <p className="text-sm text-slate-400">© 2026 BuildGuard. All rights reserved.</p>
          <p className="text-xs text-slate-400">Independent advisory — not a contractor or builder.</p>
        </div>
      </div>
    </footer>
  );
}
